"""Opt-in because committed fixtures must be visible to independent transactions."""
import os
from contextlib import ExitStack
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import SkipTest

from odoo import api, Command, fields, SUPERUSER_ID
from odoo.exceptions import LockError
from odoo.tests import tagged, TransactionCase

from ..models.foundation import digest, uid


@tagged('post_install', '-at_install')
class TestConcurrency(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if not (cls.cr.dbname.startswith('gtqbd_p1_') and os.getenv('QBD_DISPOSABLE') == cls.cr.dbname):
            raise SkipTest('Requires explicit QBD_DISPOSABLE database for committed fixtures')
        with cls.registry.cursor() as cr:
            env = api.Environment(cr, SUPERUSER_ID, {})
            company = env['res.company'].create({'name': 'Race ' + uid(), 'country_id': env.ref('base.us').id})
            env['account.chart.template'].try_loading('generic_coa', company)
            cls.company = company.id
            env = env(context={'allowed_company_ids': [company.id]})
            conn = env['gt.qbd.connection'].create({'name': 'Synthetic race fixture'})
            conn._update({'state': 'awaiting_verification'})
            conn._verify_identity(digest(uid()), 'US', 'USD', 'Enterprise', '24.0')
            conn._activate()
            conn._update(dict(closing_date_source='remote', closing_date_verified_at=fields.Datetime.now()))
            cls.connection = conn.id
            invoices = env['account.move'].create([dict(
                move_type='out_invoice', partner_id=company.partner_id.id, invoice_date=fields.Date.today(),
                invoice_line_ids=[Command.create(dict(name='Synthetic', price_unit=10,
                    account_id=env['account.account'].search([('company_ids', 'in', company.ids),
                                                            ('account_type', '=', 'income')], limit=1).id))])
                for _ in range(2)])
            invoices.action_post()
            cls.invoice = invoices[0].id
            cls.job = env['gt.qbd.job']._enqueue(conn, invoices[1]).id

    def race(self, claim):
        gate = Barrier(2, timeout=15)

        def compete(env):
            cr = env.cr
            cr.execute('SELECT pg_backend_pid()')
            pid, = cr.fetchone()
            gate.wait()
            try:
                if callable(claim):
                    result = claim(env)
                elif claim:
                    result = env['gt.qbd.job'].browse(self.job)._claim()
                else:
                    result = env['gt.qbd.job']._enqueue(env['gt.qbd.connection'].browse(self.connection),
                                                      env['account.move'].browse(self.invoice))
                outcome = bool(result)
            except LockError:
                outcome = False
            gate.wait()
            return pid, outcome

        # The module loader holds Registry._lock on the test runner thread.
        # Initialize both transactions there before transferring each to one worker.
        with ExitStack() as stack:
            workers = [api.Environment(stack.enter_context(self.registry.cursor()), SUPERUSER_ID,
                                       {'allowed_company_ids': [self.company]}) for _ in range(2)]
            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(compete, workers))
        self.assertNotEqual(results[0][0], results[1][0])
        self.assertCountEqual([ok for _, ok in results], [True, False])
        with self.registry.cursor() as cr:
            env = api.Environment(cr, SUPERUSER_ID, {'allowed_company_ids': [self.company]})
            if callable(claim):
                return
            if claim:
                job = env['gt.qbd.job'].browse(self.job)
                self.assertEqual(job.state, 'in_flight')
                self.assertEqual(len(job.attempt_ids), 1)
            else:
                self.assertEqual(env['gt.qbd.job'].search_count([('move_id', '=', self.invoice)]), 1)

    def test_19_enqueue(self):
        self.race(False)

    def test_20_claim(self):
        self.race(True)

    def test_invoice_send_race(self):
        from unittest.mock import patch
        from odoo.tests.common import new_test_user
        from ..models.foundation import PREFIX
        from ..models import invoices
        from .test_protocol import CAPS, HOST, PREFS, company, response, row

        self.startPatcher(patch.object(invoices, 'DEVICE_VERIFIED', True))

        def send(env):
            return env['gt.qbd.connection']._callback('sendRequestXML',dict(ticket=ticket,**CAPS),'race')

        def step(body, **attrs):
            query=send(env)
            data=response(query,body,code='0' if body else '1',**attrs)
            self.assertGreater(c._callback('receiveResponseXML',dict(ticket=ticket,response=data,
                hresult='',message=''),'race'),0)

        with self.registry.cursor() as cr:
            env=api.Environment(cr,SUPERUSER_ID,{})
            co=env['res.company'].create(dict(name='Invoice race '+uid(),country_id=env.ref('base.us').id))
            env['account.chart.template'].try_loading('generic_coa',co)
            env=env(context={'allowed_company_ids':[co.id]})
            owner=new_test_user(env(context=dict(env.context,no_reset_password=True)),
                                login='invoice_race_'+uid(),groups=PREFIX+'manager',
                                company_id=co.id,company_ids=[Command.set(co.ids)])
            customer=env['res.partner'].create(dict(name='Distributor'))
            product=env['product.product'].create(dict(name='Sales service',type='service'))
            move=env['account.move'].create(dict(move_type='out_invoice',partner_id=customer.id,
                invoice_date=fields.Date.today(),invoice_payment_term_id=False,invoice_line_ids=[
                    Command.create(dict(name='Unit',product_id=product.id,price_unit=1000,
                                        tax_ids=[Command.clear()]))]))
            move.action_post()
            c=env['gt.qbd.connection'].create(dict(name='Invoice dispatch',expected_name='Synthetic',
                responsible_user_id=owner.id,exchange_start_date=move.date))
            auth=dict(strUserName=c.qbwc_username,strPassword=c.action_rotate()['params']['message'])
            for start in (c.action_verify,c.action_refresh):
                start()
                ticket=c._callback('authenticate',auth,'race')[0]
                for body in (HOST,company(c),PREFS):
                    step(body)
                if c.pending_review:
                    c.action_confirm()
            step(row('Account','Sales','<AccountType>Income</AccountType>')+
                 row('Account','AR','<AccountType>AccountsReceivable</AccountType>'))
            code='<SalesTaxCodeRef><ListID>NON</ListID></SalesTaxCodeRef>'
            step(row('Customer','Buyer',code),iteratorRemainingCount='0')
            step(row('ItemService','Work',code+
                '<SalesOrPurchase><AccountRef><ListID>Sales</ListID></AccountRef></SalesOrPurchase>'),
                iteratorRemainingCount='0')
            step(row('SalesTaxCode','NON','<IsTaxable>false</IsTaxable>'))
            step('')
            step('')
            ar=move.line_ids.filtered(lambda l:l.display_type=='payment_term').account_id
            for kind,field,local,key in [('customer','partner_id',customer,'Buyer'),
                    ('item','product_id',product,'Work'),('receivable_account','account_id',ar,'AR'),
                    ('revenue_account','account_id',move.invoice_line_ids.account_id,'Sales')]:
                ref=env['gt.qbd.remote.record'].search([('connection_id','=',c.id),('remote_list_id','=',key)])
                env['gt.qbd.mapping'].create(dict(connection_id=c.id,mapping_type=kind,
                    remote_record_id=ref.id,**{field:local.id})).action_approve()
            c.with_user(owner).action_approve_invoices()
            wizard=env['gt.qbd.preflight'].browse(move.action_qbd_preflight()['res_id'])
            self.assertEqual(wizard.eligible,1,wizard.report)
            wizard.action_queue()
            ticket=c._callback('authenticate',auth,'race')[0]
            for body in (HOST,company(c),PREFS,'',''):
                step(body)
            job_id=move.qbd_jobs.id
            self.assertEqual(c.run_id.current_query,'Add')
        self.race(send)
        with self.registry.cursor() as cr:
            env=api.Environment(cr,SUPERUSER_ID,{'allowed_company_ids':[co.id]})
            job=env['gt.qbd.job'].browse(job_id)
            self.assertEqual(job.state,'in_flight')
            self.assertEqual(len(job.attempt_ids),1)
            self.assertIn('InvoiceAddRq',job.exact_request)
            self.assertEqual(job.attempt_ids.request_hash,digest(job.exact_request))
            job.connection_id._callback('closeConnection',dict(ticket=ticket),'race')
            self.assertEqual(job.state,'uncertain')


    def test_protocol_race(self):
        from .test_protocol import CAPS, HOST, PREFS, company, response, row

        def send(env):
            return env['gt.qbd.connection']._callback('sendRequestXML', dict(ticket=ticket, **CAPS), 'race')

        def receive(env):
            return env['gt.qbd.connection']._callback('receiveResponseXML',
                dict(ticket=ticket, response=data, hresult='', message=''), 'race')

        # Use a separate, committed company so queue cases remain independent.
        with self.registry.cursor() as cr:
            env = api.Environment(cr, SUPERUSER_ID, {})
            co = env['res.company'].create(dict(name='Discovery '+uid(),currency_id=env.ref('base.USD').id))
            c = env['gt.qbd.connection'].with_company(co).create(dict(name='Parallel', expected_name='Synthetic'))
            pw = c.action_rotate()['params']['message']
            auth = dict(strUserName=c.qbwc_username,strPassword=pw)
            c.action_verify()
            ticket = c._callback('authenticate',auth,'race')[0]
            for body in [HOST, company(c), PREFS]:
                data = response(send(env),body)
                self.assertGreater(receive(env),0)
            c.action_confirm()
            c.action_refresh()
            connection = c.id

        def authenticate(env):
            return env['gt.qbd.connection']._callback('authenticate',auth,uid())[0]

        self.race(authenticate)
        with self.registry.cursor() as cr:
            env = api.Environment(cr, SUPERUSER_ID, {})
            c = env['gt.qbd.connection'].browse(connection).with_company(co.id)
            self.assertEqual(env['gt.qbd.session'].search_count([('run_id','=',c.run_id.id)]),1)
            c.action_suspend()
            c.action_verify()
            for scope in ('verification','masters'):
                ticket = c._callback('authenticate',auth,'race')[0]
                for body in [HOST, company(c), PREFS]:
                    data = response(send(env),body)
                    self.assertGreater(receive(env),0)
                if scope == 'verification':
                    c.action_confirm()
                    c.action_refresh()
            data = response(send(env),row('Account','one','<AccountType>Income</AccountType>'))

        self.race(receive)
        with self.registry.cursor() as cr:
            env = api.Environment(cr, SUPERUSER_ID, {})
            self.assertGreater(receive(env),0)
            self.assertEqual(env['gt.qbd.remote.record'].search_count([('connection_id','=',connection)]),1)
