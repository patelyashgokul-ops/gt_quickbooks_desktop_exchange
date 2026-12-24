from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import HttpCase, tagged

from .. import codec
from ..models import invoices, preflight
from ..models.discovery import now
from ..models.foundation import digest
from ..models.references import TYPES
from .common import ExchangeCase
from .test_protocol import HOST, PREFS, CAPS, company, envelope, response


class InvoiceSetup:
    def setUp(self):
        super().setUp()
        if isinstance(self,HttpCase):
            self.env['ir.config_parameter'].set_str('gt_qbd.origin',self.base_url())
        c = self.conn
        c._update(dict(expected_name='Synthetic', remote_company_name='Synthetic',
            verified_company_identity=digest(codec.guid(c.app_file_id)), last_refresh=now(),
            detected_closing_date=fields.Date.to_date('2020-01-01'), negotiated_qbxml_version='13.0',
            exchange_start_date=fields.Date.today(), responsible_user_id=self.manager.id, sales_tax=True))
        run = self.env['gt.qbd.run']._insert(dict(company_id=c.company_id.id,connection_id=c.id,
            scope='masters',state='completed'))
        c._update(dict(run_id=run.id))
        self.tax = self.tax_sale_a.copy(dict(name='Sales 8', amount=8))
        self.product = self.env['product.product'].create(dict(name='Fixture',type='service'))
        self.doc = self.make()
        self.maps = {}

        def approve(kind, local, key, tag, **details):
            field, category = TYPES[kind]
            ref = self.env['gt.qbd.remote.record']._insert(dict(company_id=c.company_id.id,
                connection_id=c.id, seen_run_id=run.id, record_type=category, remote_list_id=key,
                remote_full_name=key, remote_edit_sequence='1', last_verified_at=now(),
                details=dict(kind=tag+'Ret',projection=3,**details)))
            m = self.env['gt.qbd.mapping'].create(dict(company_id=c.company_id.id,connection_id=c.id,
                mapping_type=kind,remote_record_id=ref.id,**{field:local.id}))
            m.action_approve()
            self.maps[kind] = m

        self.approve = approve
        approve('revenue_account',self.doc.invoice_line_ids.account_id,'Sales','Account',AccountType='Income')
        approve('receivable_account',self.doc.line_ids.filtered(lambda l:l.display_type=='payment_term').account_id,
                'AR','Account',AccountType='AccountsReceivable')
        approve('customer',self.partner_a,'Buyer','Customer',SalesTaxCodeRef='T',ItemSalesTaxRef='State')
        approve('tax_item',self.tax,'State','ItemSalesTax',TaxRate='8')
        approve('tax_code',self.tax,'T','SalesTaxCode',IsTaxable='true')
        approve('item',self.product,'Work','ItemService',income='Sales',SalesTaxCodeRef='T')
        self.as_user(c,self.manager).action_approve_invoices()

    def make(self, post=True, lines=((10,60,0),(4,100,0))):
        return self._create_invoice(partner_id=self.partner_a, post=post, invoice_payment_term_id=False,
            invoice_line_ids=[self._prepare_invoice_line(name='Part & service',product_id=self.product,
                price_unit=p,quantity=q,discount=d,tax_ids=self.tax) for q,p,d in lines])

    def inspect(self, move=None):
        return preflight.inspect(self.conn,move or self.doc,preflight.catalogue(self.conn))

    def wizard(self, selection=None):
        result = (selection or self.doc).action_qbd_preflight()
        return self.env['gt.qbd.preflight'].browse(result['res_id'])


@tagged('post_install','-at_install')
class TestInvoiceEdges(InvoiceSetup, ExchangeCase):
    def test_dense_preflight(self):
        # Multiple copies of the same approved six references across a large selection.
        moves = self.env['account.move'].create([dict(
            move_type='out_invoice', partner_id=self.partner_a.id,
            invoice_date=self.doc.date, invoice_payment_term_id=False,
            invoice_line_ids=[self._prepare_invoice_line(name='Service', product_id=self.product,
                quantity=2,price_unit=50,tax_ids=self.tax) for _ in range(5)])
            for _ in range(50)])
        moves.action_post()
        self.env.flush_all()
        self.env.invalidate_all()
        before = self.cr.sql_log_count
        wizard = self.wizard(moves)
        queries = self.cr.sql_log_count - before
        self.assertEqual(wizard.eligible,50,wizard.report[:250])
        self.assertEqual(len(wizard.results),50)
        self.assertEqual({r['code'] for r in wizard.results},{'ELIGIBLE'})
        self.assertIn('27000.00',wizard.summary)
        self.assertLess(queries,500)

    def test_cross_company_selection(self):
        from odoo import Command
        self.env['account.chart.template'].try_loading('generic_coa',self.b)
        foreign=self.env['account.move'].with_company(self.b).create(dict(
            move_type='out_invoice',partner_id=self.b.partner_id.id,invoice_date=self.doc.date))
        with self.assertRaises(ValidationError):
            (self.doc | foreign).action_qbd_preflight()
        wizard=self.env['gt.qbd.preflight'].create(dict(connection_id=self.conn.id,
            move_ids=[Command.set([self.doc.id,foreign.id])]))
        with self.assertRaises(ValidationError):
            wizard.action_queue()
        self.assertFalse(self.doc.qbd_jobs)

    def test_restricted_snapshot(self):
        with patch.object(invoices,'DEVICE_VERIFIED',True):
            self.wizard().action_queue()
        job=self.doc.qbd_jobs
        with self.assertRaises(AccessError):
            self.as_user(job,self.other).read(['expected','snapshot_hash'])
        with self.assertRaises(AccessError):
            self.as_user(job,self.viewer).write({'snapshot_payload':{}})
        with self.assertRaises(AccessError):
            self.as_user(self.env['gt.qbd.preflight'],self.viewer).create(
                dict(connection_id=self.conn.id,move_ids=[fields.Command.set(self.doc.ids)]))
        self.assertEqual(job.snapshot_payload['mappings'][str(self.maps['item'].id)][2],'Work')
        self.assertEqual(job.snapshot_hash,preflight.checksum(job.snapshot_payload))

    def test_posted_receivable(self):
        ar=self.doc.line_ids.filtered(lambda l:l.display_type=='payment_term')
        # Mutate the test fixture only, under a rolled back savepoint. The normal
        # ORM won't let a user manufacture an unbalanced posted invoice.
        with self.env.cr.savepoint() as sp:
            self.cr.execute('UPDATE account_move_line SET balance=balance-0.01 WHERE id=%s',[ar.id])
            ar.invalidate_recordset(['balance'])
            with self.assertRaisesRegex(ValidationError,'AR -'):
                self.inspect()
            sp.rollback()

    def test_edge_documents(self):
        from odoo import Command
        term=self.env['account.payment.term'].create(dict(name='Two installments',line_ids=[
            Command.create(dict(value='percent',value_amount=50,nb_days=days)) for days in (10,20)]))
        euro=self.env.ref('base.EUR')
        euro.active=True
        for reason, header, line in [
                ('USD', dict(currency_id=euro), {}),
                ('AR', dict(invoice_payment_term_id=term), {}),
                ('DESCRIPTION', {}, dict(name='X'*4096)),
                ('UNIT', {}, dict(product_uom_id=self.env.ref('uom.product_uom_dozen')))]:
            with self.subTest(reason=reason):
                header.setdefault('invoice_payment_term_id',False)
                values=dict(name='Test line',product_id=self.product,price_unit=100,tax_ids=self.tax)
                values.update(line)
                move=self._create_invoice(post=True,partner_id=self.partner_a,
                    invoice_line_ids=[self._prepare_invoice_line(**values)],**header)
                with self.assertRaisesRegex(ValidationError,reason):
                    self.inspect(move)
        self.assertEqual(self.doc.line_ids.filtered(lambda l:l.display_type=='payment_term').balance,1080)
        other=self.env['gt.qbd.connection'].create(dict(name='Other company',company_id=self.b.id))
        with self.assertRaises(ValidationError):
            preflight.inspect(other,self.doc,{})
        move=self._create_invoice(post=True,partner_id=self.partner_a,
            invoice_date=self.doc.date-timedelta(days=1),date=self.doc.date,
            invoice_line_ids=[self._prepare_invoice_line(name='Mismatch',product_id=self.product,
                price_unit=100,tax_ids=self.tax)])
        self.assertNotEqual(move.invoice_date,move.date)
        with self.assertRaisesRegex(ValidationError,'DATES'):
            self.inspect(move)

    def test_replay_prohibited(self):
        with patch.object(invoices,'DEVICE_VERIFIED',True):
            self.wizard().action_queue()
        job=self.doc.qbd_jobs
        self.conn._update(dict(configured_closing_date=self.doc.date))
        self.assertFalse(job._gate())
        self.doc.button_draft()
        self.assertFalse(job._gate())
        self.assertFalse(job.attempt_ids)
        self.assertFalse(job.exact_request)


@tagged('post_install','-at_install')
class TestInvoices(InvoiceSetup,ExchangeCase,HttpCase):
    def test_posted(self):
        data = self.inspect()
        self.assertEqual((data['Subtotal'],data['SalesTaxTotal'],data['original']),('1000.00','80.00','1080.00'))
        self.assertEqual(len(data['mappings']),6)
        self.assertEqual(data['source'],preflight.source(self.doc))
        self.assertEqual(self.inspect(self.make(lines=[(2.5,100,10)]))['lines'][0]['Rate'],'90.00')
        self.assertEqual(self.wizard(self.doc | self.make(False)).eligible,1)
        with self.assertRaises(ValidationError):
            self.wizard().action_queue()
        self.assertFalse(self.conn.invoice_ready)

    def test_eligibility(self):
        for move in [self.make(False),self.make(lines=[(1,0,0)]),self.make(lines=[(1,13,3.5)]),
                     self.make(lines=[(1,100,0),(1,-5,0)])]:
            with self.assertRaises(ValidationError):
                self.inspect(move)
        for m in self.maps.values():
            m._update(dict(state='invalid'))
            with self.assertRaises(ValidationError):
                self.inspect()
            m._update(dict(state='approved'))
        self.maps['item'].remote_record_id._update(dict(details=dict(kind='ItemInventoryRet')))
        with self.assertRaises(ValidationError):
            self.inspect()

    def test_authority(self):
        with self.assertRaises(AccessError):
            self.as_user(self.conn,self.operator).action_approve_invoices()
        for user in (self.viewer,self.operator,self.other):
            with self.assertRaises(AccessError):
                self.as_user(self.doc,user).action_qbd_preflight()
        self.conn.action_disable_invoices()
        self.assertEqual(self.wizard().eligible,0)

    def test_dates(self):
        today = self.doc.date
        for vals in (dict(detected_closing_date=today),dict(detected_closing_date=today+timedelta(days=1)),
                     dict(exchange_start_date=today+timedelta(days=1)),dict(closing_date_verified_at=now()-timedelta(hours=2))):
            with self.env.cr.savepoint() as sp:
                self.conn._update(vals)
                with self.assertRaises(ValidationError):
                    self.inspect()
                sp.rollback()
        self.assertEqual(self.inspect()['TxnDate'],str(today))

    def call(self, name, **args):
        if name!='authenticate':
            args=dict(ticket=self.ticket,**args)
        reply=self.url_open(codec.PATH,data=envelope(name,args),
            headers={'Content-Type':'text/xml; charset=utf-8','SOAPAction':'"'+codec.NS+name+'"'})
        self.assertEqual(reply.status_code,200)
        return codec.parse(reply.content)[0][0][0]

    def send(self):
        return self.call('sendRequestXML',**CAPS).text

    def receive(self, data):
        return int(self.call('receiveResponseXML',response=data,hresult='',message='').text)

    def begin(self):
        self.startPatcher(patch.object(invoices,'DEVICE_VERIFIED',True))
        wizard=self.wizard()
        self.assertEqual(wizard.eligible,1,wizard.report)
        wizard.action_queue()
        self.job=self.doc.qbd_jobs
        self.ticket=self.call('authenticate',strUserName=self.conn.qbwc_username,strPassword=self.password)[0].text
        for body in (HOST,company(self.conn),PREFS):
            self.assertGreater(self.receive(response(self.send(),body)),0)

    def dispatch(self):
        self.begin()
        for _ in range(2):
            query=self.send()
            self.assertIn('InvoiceQueryRq',query)
            self.assertGreater(self.receive(response(query,code='1')),0)
        return self.send()

    def returned(self, subtotal='1000.00'):
        d=self.job.snapshot_payload
        return f"""<InvoiceRet><TxnID>TX</TxnID><EditSequence>1</EditSequence>
        <CustomerRef><ListID>Buyer</ListID></CustomerRef><ARAccountRef><ListID>AR</ListID></ARAccountRef>
        <TxnDate>{d['TxnDate']}</TxnDate><RefNumber>{d['RefNumber']}</RefNumber><IsPending>false</IsPending>
        <DueDate>{d['DueDate']}</DueDate><Subtotal>{subtotal}</Subtotal>
        <ItemSalesTaxRef><ListID>State</ListID></ItemSalesTaxRef><SalesTaxTotal>80.00</SalesTaxTotal>
        <BalanceRemaining>0.00</BalanceRemaining><CustomerSalesTaxCodeRef><ListID>T</ListID></CustomerSalesTaxCodeRef>
        <ExternalGUID>{codec.guid(self.job.job_uuid)}</ExternalGUID>""" + ''.join(
            f"""<InvoiceLineRet><TxnLineID>{i}</TxnLineID><ItemRef><ListID>Work</ListID></ItemRef>
            <Quantity>{l['Quantity']}</Quantity><Rate>{l['Rate']}</Rate><Amount>{l['Amount']}</Amount>
            <SalesTaxCodeRef><ListID>T</ListID></SalesTaxCodeRef></InvoiceLineRet>"""
            for i,l in enumerate(d['lines'],1))+'</InvoiceRet>'

    def ack(self, query, **kw):
        return response(query,'' if kw else self.returned(),**kw).replace('<QBXMLMsgsRs>',
            f'<QBXMLMsgsRs messageSetStatusCode="0" newMessageSetID="{self.job.recovery}">')

    def test_http_invoice(self):
        entries = self.env['account.move'].search_count([])
        query=self.dispatch()
        self.assertIn('Part &amp; service',query)
        self.assertEqual(self.job.exact_request,query)
        self.assertEqual(self.job.attempt_ids.request_hash,digest(query))
        ack=self.ack(query)
        self.assertEqual(self.receive(ack),80)
        self.assertEqual(self.receive(ack),80)
        self.env.invalidate_all()
        self.assertEqual(self.job.state,'acknowledged')
        self.assertEqual(self.wizard().results[0]['status'],'already_exported')
        self.assertFalse(self.job._payment_identity())
        read=self.send()
        self.assertIn('<TxnID>TX</TxnID>',read)
        self.assertEqual(self.receive(response(read,self.returned())),90)
        self.assertIn('oldMessageSetID',self.send())
        self.assertEqual(self.receive(f'<QBXML><QBXMLMsgsRs oldMessageSetID="{self.job.recovery}" messageSetStatusCode="0"/></QBXML>'),100)
        self.env.invalidate_all()
        self.assertEqual(self.job._payment_identity(),'TX')
        self.assertEqual(self.job.batch_id.completed_count,1)
        self.assertEqual(self.job.actual,1080)
        self.assertEqual(self.wizard().eligible,0)
        self.assertEqual(self.job.cleanup,'cleared')
        self.assertEqual(self.env['account.move'].search_count([]),entries)
        self.assertEqual(self.job.batch_id.verified_total,1080)
        self.assertEqual(self.job.batch_id.acknowledged_total,1080)
        self.assertEqual(self.job.binding_id.invoice_line_keys,['1','2'])
        for record in (self.job.binding_id,self.job.evidence_ids[0],self.job.batch_id):
            with self.assertRaises(AccessError):
                self.as_user(record,self.other).read(['create_date'])
            with self.assertRaises(AccessError):
                self.as_user(record,self.manager).unlink()
        with self.assertRaises(AccessError):
            self.as_user(self.job.binding_id,self.manager).write({'remote_txn_id':'REASSIGN'})
        with self.assertRaises(AccessError):
            self.as_user(self.job,self.manager).write({'snapshot_payload':{}})

    def test_lost(self):
        query=self.dispatch()
        self.call('closeConnection')
        self.env.invalidate_all()
        self.assertEqual(self.job.state,'uncertain')
        self.assertEqual(self.job.batch_id.uncertain_count,1)
        self.assertEqual(self.job.batch_id.verified_total,0)
        self.assertEqual(self.job.exact_request,query)
        self.assertEqual(self.wizard().eligible,0)
        self.assertFalse(self.job._payment_identity())
        with self.assertRaises(ValidationError):
            self.job.action_retry()
        for user in (self.manager,self.viewer):
            j=self.as_user(self.job,user)
            with self.assertRaises(AccessError):
                j.read(['exact_request'])
            with self.assertRaises(AccessError):
                j.write(dict(state='verified'))
            with self.assertRaises(AccessError):
                j.unlink()

    def test_rejection(self):
        self.assertEqual(self.receive(self.ack(self.dispatch(),code='3140',severity='Error')),100)
        self.env.invalidate_all()
        self.assertEqual(self.job.state,'failed')
        self.assertEqual(self.job.batch_id.acknowledged_total,0)
        self.assertEqual(self.job.batch_id.verified_total,0)
        self.assertFalse(self.job.binding_id)

    def test_candidate(self):
        self.begin()
        self.assertEqual(self.receive(response(self.send(),self.returned())),100)
        self.env.invalidate_all()
        self.assertEqual(self.job.state,'blocked')
        self.assertFalse(self.job.exact_request)
        self.assertEqual(self.job.evidence_ids.txn,'TX')

    def test_candidate_with_invalid_amount(self):
        self.begin()
        self.assertEqual(self.receive(response(self.send(), self.returned('1_000'))), 100)
        self.env.invalidate_all()
        row = self.job.evidence_ids
        self.assertEqual(row.result, 'unavailable')
        with self.assertRaisesRegex(ValidationError, 'cannot be dismissed'):
            row._decide('Incomplete comparison')
        self.assertFalse(row.decision)
        self.assertEqual(self.job.state, 'blocked')

    def test_difference(self):
        self.assertEqual(self.receive(self.ack(self.dispatch())),80)
        self.assertEqual(self.receive(response(self.send(),self.returned('995'))),100)
        self.env.invalidate_all()
        self.assertEqual(self.job.binding_id.remote_txn_id,'TX')
        self.assertEqual(self.job.difference,-5)
        self.assertEqual(self.job.batch_id.total_difference,-5)
        self.assertEqual(self.job.batch_id.state,'completed_with_exceptions')
        self.assertEqual(self.job.batch_id.pending_count,0)
        self.assertEqual(self.job.verification,'mismatch')
        self.assertFalse(self.job._payment_identity())


    def test_paid(self):
        initial = self.inspect()
        for amount in (80,1000):
            self.pay_with_statement_line(self.doc,self.company_data['default_journal_bank'].id,
                                         self.doc.date,amount)
            self.assertEqual(self.doc.amount_residual,1000 if amount==80 else 0)
            self.assertEqual(self.inspect(),initial)

    def test_mixed_exempt(self):
        item = self.product.copy()
        c = self.conn
        for category,key,details in [('sales_tax_code','NON',dict(kind='SalesTaxCodeRet',IsTaxable='false')),
                                     ('item','Other',dict(kind='ItemNonInventoryRet',income='Sales',SalesTaxCodeRef='NON'))]:
            ref = self.env['gt.qbd.remote.record']._insert(dict(company_id=c.company_id.id,connection_id=c.id,
                seen_run_id=c.run_id.id,record_type=category,remote_list_id=key,remote_full_name=key,
                remote_edit_sequence='1',last_verified_at=now(),details=dict(details,projection=3)))
        self.env['gt.qbd.mapping'].create(dict(company_id=c.company_id.id,connection_id=c.id,
            mapping_type='item',product_id=item.id,remote_record_id=ref.id)).action_approve()
        exempt = self._prepare_invoice_line(name='Exempt',product_id=item,price_unit=400,tax_ids=[])
        mixed = self._create_invoice(partner_id=self.partner_a, post=True, invoice_payment_term_id=False,
            invoice_line_ids=[exempt,self._prepare_invoice_line(name='Taxable',product_id=self.product,price_unit=600,tax_ids=self.tax)])
        self.assertEqual(self.inspect(mixed)['original'],'1048.00')
        self.maps['customer'].remote_record_id._update(dict(details=dict(kind='CustomerRet',projection=3,SalesTaxCodeRef='NON')))
        only = self._create_invoice(partner_id=self.partner_a, post=True, invoice_payment_term_id=False,
            invoice_line_ids=[self._prepare_invoice_line(name='Exempt',product_id=item,price_unit=1000,tax_ids=[])])
        self.assertEqual(self.inspect(only)['original'],'1000.00')

    def test_change_after_queue(self):
        self.begin()
        self.conn._update(dict(configured_closing_date=self.doc.date))
        for _ in range(2):
            self.assertGreater(self.receive(response(self.send(),code='1')),0)
        self.assertFalse(self.send())
        self.env.invalidate_all()
        self.assertFalse(self.job.exact_request)
        self.assertEqual(self.job.state,'blocked')
        self.assertEqual(self.env['gt.qbd.exception'].search([('job_id','=',self.job.id)]).exception_type,'closed_period')

    def test_recovery_conflict(self):
        query=self.dispatch()
        self.assertEqual(self.receive(self.ack(query).replace('messageSetStatusCode="0"','messageSetStatusCode="9001"')),-1)
        self.env.invalidate_all()
        self.assertFalse(self.job.binding_id)
        self.assertEqual(self.job.state,'uncertain')
        self.assertEqual(self.job.attempt_ids.recovery_identifier,self.job.recovery)

    def test_timeout(self):
        self.dispatch()
        self.env.invalidate_all()
        self.job.dispatch_session_id._update(dict(expires_at=now()-timedelta(seconds=1)))
        self.conn._expire_financial()
        self.assertEqual(self.job.state,'uncertain')
        self.assertEqual(len(self.job.attempt_ids),1)

    def test_compare(self):
        from ..invoice_xml import compare
        self.dispatch()
        for name, old, changed in [('CustomerRef','Buyer','Wrong'),('ARAccountRef','AR','Wrong'),
                ('Subtotal','1000.00','999.99'),('SalesTaxTotal','80.00','79.99'),
                ('DueDate',str(self.doc.invoice_date_due),'2022-03-14'),('TxnDate',str(self.doc.date),'2020-03-15')]:
            node=codec.parse(self.returned())
            child=node.find(name+('/ListID' if name.endswith('Ref') else ''))
            self.assertEqual(child.text,old)
            child.text=changed
            self.assertIn(name,compare(node,self.job.snapshot_payload)['differences'])

    def test_source_change(self):
        query=self.dispatch()
        self.assertEqual(self.receive(self.ack(query)),80)
        self.env.invalidate_all()
        self.doc.button_draft()
        self.conn._expire_financial()
        self.assertTrue(self.job.divergent)
        self.assertEqual(self.job.binding_id.remote_txn_id,'TX')
        preview = self.wizard()
        self.assertEqual(preview.eligible, 0)
        self.assertEqual(preview.results[0]['status'], 'requires_review')


    def test_review(self):
        self.begin()
        self.assertEqual(self.receive(response(self.send(),self.returned())),100)
        self.env.invalidate_all()
        row = self.job.evidence_ids
        with self.assertRaisesRegex(ValidationError, 'cannot be dismissed'):
            row._decide('Dismiss matching invoice')
        self.assertFalse(row.decision)
        with self.assertRaises(ValidationError):
            row._decide('Check register matched', link=True)
        row.action_check()
        self.ticket=self.call('authenticate',strUserName=self.conn.qbwc_username,strPassword=self.password)[0].text
        for body in (HOST,company(self.conn),PREFS,self.returned()):
            self.assertGreater(self.receive(response(self.send(),body)),0)
        self.env.invalidate_all()
        verified=self.job.evidence_ids.filtered(lambda r:r.stage=='Candidate')
        verified._decide('Independent register evidence 001', link=True)
        self.assertEqual(self.job.binding_id.remote_txn_id,'TX')
        self.assertFalse(self.job.exact_request)
        self.assertFalse(self.job._payment_identity())  # existing conflict still needs resolution

    def test_missing_remote(self):
        self.assertEqual(self.receive(self.ack(self.dispatch())),80)
        self.assertEqual(self.receive(response(self.send(),code='1')),100)
        self.env.invalidate_all()
        self.assertEqual(self.job.verification,'remote_missing')
        self.assertEqual(self.job.binding_id.remote_txn_id,'TX')
        self.assertFalse(self.job._payment_identity())

    def test_conflicting_ack(self):
        ack=self.ack(self.dispatch())
        self.assertEqual(self.receive(ack),80)
        self.assertEqual(self.receive(ack.replace('>TX<','>OTHER<')),-1)
        self.env.invalidate_all()
        self.assertEqual(self.job.binding_id.remote_txn_id,'TX')
        self.assertEqual(self.env['gt.qbd.exception'].search_count([
            ('job_id','=',self.job.id),('exception_type','=','duplicate_conflict')]),1)

    def test_wrong_file(self):
        self.startPatcher(patch.object(invoices,'DEVICE_VERIFIED',True))
        self.wizard().action_queue()
        self.ticket=self.call('authenticate',strUserName=self.conn.qbwc_username,strPassword=self.password)[0].text
        self.assertGreater(self.receive(response(self.send(),HOST)),0)
        self.assertEqual(self.receive(response(self.send(),company(self.conn).replace('Synthetic','Wrong'))),-1)
        self.env.invalidate_all()
        self.assertFalse(self.doc.qbd_jobs.exact_request)
        self.assertEqual(self.doc.qbd_jobs.state,'blocked')

    def test_structure(self):
        self.doc.button_draft()
        self.doc.button_cancel()
        self.assertEqual(self.wizard().eligible,0)
        for kind in ('out_refund','in_invoice'):
            doc=self._create_invoice(move_type=kind,partner_id=self.partner_a,post=True,
                invoice_line_ids=[self._prepare_invoice_line(product_id=self.product,price_unit=50)])
            self.assertEqual(self.wizard(doc).eligible,0)

    def test_master_constraints(self):
        for kind, patch_values in [
                ('customer', dict(remote_active=False)),
                ('customer', dict(details=dict(PriceLevelRef='Special'))),
                ('item', dict(details=dict(UnitOfMeasureSetRef='Boxes'))),
                ('item', dict(details=dict(income='Other'))),
                ('item', dict(details=dict(kind='ItemInventoryRet'))),
                ('receivable_account', dict(details=dict(AccountType='Bank'))),
                ('revenue_account', dict(details=dict(AccountType='Expense'))),
                ('tax_item', dict(details=dict(TaxRate='8.001'))),
                ('tax_code', dict(details=dict(IsTaxable='false'))),
                ('item', dict(last_verified_at=now()-timedelta(hours=2)))]:
            with self.subTest(kind=kind, values=patch_values), self.env.cr.savepoint() as sp:
                ref=self.maps[kind].remote_record_id
                if 'details' in patch_values:
                    patch_values['details'] = dict(ref.details, **patch_values['details'])
                ref._update(patch_values)
                with self.assertRaises(ValidationError):
                    self.inspect()
                sp.rollback()

    def test_invalid_taxes(self):
        other=self.tax.copy(dict(name='Additional 4 percent',amount=4))
        included=self.tax.copy(dict(name='Inclusive 8 percent',price_include_override='tax_included'))
        for taxes in [(included,), (self.tax | other,), (self.tax,other)]:
            invoice=self._create_invoice(partner_id=self.partner_a,post=True,invoice_payment_term_id=False,
                invoice_line_ids=[self._prepare_invoice_line(name='Tax test',product_id=self.product,
                    price_unit=100,tax_ids=t) for t in taxes])
            with self.assertRaises(ValidationError):
                self.inspect(invoice)
        with self.assertRaises(ValidationError):
            self.inspect(self.make(lines=[(1,.06,0),(1,.06,0)]))

    def test_batch_and_access(self):
        from odoo import Command
        self.operator.write({'group_ids':[Command.link(self.env.ref('account.group_account_manager').id)]})
        self.startPatcher(patch.object(invoices,'DEVICE_VERIFIED',True))
        other = self.make(lines=[(2.5,100,10)])
        selection = self.as_user(self.doc | self.make(False) | other, self.operator)
        action = selection.action_qbd_preflight()
        wizard = self.as_user(self.env['gt.qbd.preflight'].browse(action['res_id']), self.operator)
        self.assertEqual(wizard.eligible,2)
        wizard.action_queue()
        batch = self.doc.qbd_jobs.batch_id
        self.assertEqual(batch.total_count,2)
        self.assertEqual((batch.selected_count,batch.excluded_count),(3,1))
        self.assertEqual((batch.expected_untaxed,batch.expected_tax,batch.expected_total),(1225,98,1323))
        self.assertIn('1323.00', batch.control)
        wizard.action_queue()
        self.assertEqual(len(self.doc.qbd_jobs),1)
        self.assertFalse(self.as_user(self.env['gt.qbd.job'],self.other).search([('id','=',self.doc.qbd_jobs.id)]))
        with self.assertRaises(AccessError):
            self.as_user(self.doc.qbd_jobs,self.operator).read(['snapshot_payload'])

    def test_snapshot_stale(self):
        self.begin()
        snapshot = self.job.snapshot_hash
        self.maps['item'].action_archive()
        for _ in range(2):
            self.assertGreater(self.receive(response(self.send(),code='1')),0)
        self.assertFalse(self.send())
        self.env.invalidate_all()
        self.assertEqual(self.job.snapshot_hash,snapshot)
        self.assertEqual(self.job.state,'blocked')
        self.assertFalse(self.job.dispatched_at)

    def test_uncorrelated(self):
        query=self.dispatch()
        key=codec.parse(query,True)[0][0].get('requestID')
        self.assertEqual(self.receive(self.ack(query).replace(key,'unrelated')),-1)
        self.env.invalidate_all()
        self.assertEqual(self.job.state,'uncertain')
        self.assertFalse(self.job.binding_id)

    def test_unknown_status(self):
        query=self.dispatch()
        self.assertEqual(self.receive(self.ack(query,code='9999',severity='Error')),-1)
        self.env.invalidate_all()
        self.assertEqual(self.job.state,'uncertain')
        self.assertEqual(self.job.exact_request,query)

    def test_external_change(self):
        self.test_http_invoice()
        self.job.action_readback()
        self.ticket=self.call('authenticate',strUserName=self.conn.qbwc_username,strPassword=self.password)[0].text
        for body in (HOST,company(self.conn),PREFS,self.returned('999.99')):
            self.assertGreater(self.receive(response(self.send(),body)),0)
        self.env.invalidate_all()
        self.assertEqual(len(self.job.evidence_ids),3)
        self.assertEqual(self.job.state,'acknowledged')
        self.assertEqual(self.job.verification,'mismatch')
        self.assertFalse(self.job._payment_identity())

    def test_cutover(self):
        date = self.doc.date
        for values in (dict(exchange_start_date=date+timedelta(days=1)),
                       dict(exchange_start_date=False), dict(approved_at=False)):
            with self.env.cr.savepoint() as sp:
                self.conn._update(values)
                with self.assertRaises(ValidationError):
                    self.inspect()
                sp.rollback()
        self.assertEqual(self.doc.date,date)
        self.assertEqual(self.doc.invoice_date,date)
        self.assertEqual(self.inspect()['start'],str(date))

    def test_integrity_before_add(self):
        self.begin()
        self.doc.button_draft()
        for _ in range(2):
            self.assertGreater(self.receive(response(self.send(),code='1')),0)
        self.assertFalse(self.send())
        self.env.invalidate_all()
        self.assertFalse(self.job.attempt_ids)
        self.assertTrue(self.job.divergent)
        self.assertEqual(self.job.state,'blocked')

    def test_ambiguous(self):
        self.begin()
        candidates=self.returned()+self.returned().replace('>TX<','>OTHER<')
        self.assertEqual(self.receive(response(self.send(),candidates)),100)
        self.env.invalidate_all()
        self.assertEqual(len(self.job.evidence_ids),2)
        row=self.job.evidence_ids.filtered(lambda r:r.txn=='TX')
        row.action_check()
        self.ticket=self.call('authenticate',strUserName=self.conn.qbwc_username,strPassword=self.password)[0].text
        for body in (HOST,company(self.conn),PREFS,self.returned()):
            self.assertGreater(self.receive(response(self.send(),body)),0)
        self.env.invalidate_all()
        verified=self.job.evidence_ids.filtered(lambda r:r.stage=='Candidate')
        with self.assertRaisesRegex(ValidationError,'other invoice candidates'):
            verified._decide('Unresolved duplicate reference',link=True)
        self.assertFalse(self.job.binding_id)

    def test_cleanup_failure(self):
        self.assertEqual(self.receive(self.ack(self.dispatch())),80)
        self.assertEqual(self.receive(response(self.send(),self.returned())),90)
        self.assertIn('oldMessageSetID', self.send())
        self.assertEqual(self.receive('<QBXML><QBXMLMsgsRs messageSetStatusCode="600"/></QBXML>'),-1)
        self.env.invalidate_all()
        self.assertEqual(self.job.cleanup,'review')
        self.assertEqual(self.job.remote_txn,'TX')
        self.assertEqual(self.wizard().eligible,0)
        self.assertEqual(len(self.job.attempt_ids),1)

    def test_lost_search_empty(self):
        original=self.dispatch()
        self.call('closeConnection')
        self.env.invalidate_all()
        self.job.action_scan()
        self.ticket=self.call('authenticate',strUserName=self.conn.qbwc_username,strPassword=self.password)[0].text
        for body in (HOST,company(self.conn),PREFS):
            self.assertGreater(self.receive(response(self.send(),body)),0)
        for expected in (55,100):
            query=self.send()
            self.assertIn('InvoiceQueryRq',query)
            self.assertEqual(self.receive(response(query,code='1')),expected)
        self.env.invalidate_all()
        self.assertEqual(self.job.state,'uncertain')
        self.assertEqual(self.job.exact_request,original)
        self.assertFalse(self.job.binding_id)
        self.assertEqual(self.wizard().eligible,0)

    def test_truncated_search(self):
        self.begin()
        query = self.send()
        self.assertEqual(self.receive(response(query,code='1',iteratorRemainingCount='1')),-1)
        self.env.invalidate_all()
        self.assertFalse(self.job.exact_request)
        self.assertEqual(self.job.state,'blocked')

    def test_recheck_unsent(self):
        self.begin()
        self.call('closeConnection')
        self.env.invalidate_all()
        job = self.job
        original = (job.id,job.recovery,job.snapshot_hash)
        self.assertEqual(job.state,'blocked')
        with self.assertRaises(ValidationError):
            job.action_revalidate()
        issue=self.env['gt.qbd.exception'].search([('job_id','=',job.id)])
        issue.write(dict(resolution_reason='Stopped during search, no Add sent',evidence_reference='Log 123'))
        issue.action_resolve()
        self.conn._update(dict(closing_date_verified_at=now()))
        job.action_revalidate()
        self.assertEqual(job.state,'queued')
        self.assertEqual((job.id,job.recovery,job.snapshot_hash),original)
        self.assertFalse(job.attempt_ids)
        self.assertEqual(self.conn.run_id.purpose,'Reference')

    def test_line_identity(self):
        self.assertEqual(self.receive(self.ack(self.dispatch())),80)
        altered = self.returned().replace('<TxnLineID>1<','<TxnLineID>9<')
        self.assertEqual(self.receive(response(self.send(),altered)),100)
        self.env.invalidate_all()
        self.assertEqual(self.job.verification,'mismatch')
        self.assertIn('line_identity',self.job.evidence_ids[0].details['differences'])
        self.assertFalse(self.job._payment_identity())
        self.assertEqual(self.job.batch_id.verified_total,0)

    def test_wrong_recovery_id(self):
        query=self.dispatch()
        recovery=self.job.recovery
        self.assertEqual(self.receive(self.ack(query).replace(recovery,'b'*23)),-1)
        self.env.invalidate_all()
        self.assertEqual(self.job.state,'uncertain')
        self.assertFalse(self.job.binding_id)
        self.assertEqual(self.job.attempt_ids.recovery_identifier,recovery)
        self.assertEqual(self.job.exact_request,query)

    def test_readback_with_writes_suspended(self):
        self.assertEqual(self.receive(self.ack(self.dispatch())),80)
        self.conn.action_disable_invoices()
        query=self.send()
        self.assertIn('InvoiceQueryRq',query)
        self.assertEqual(self.receive(response(query,self.returned())),100)
        self.env.invalidate_all()
        self.assertEqual(self.job.cleanup,'pending')
        self.assertEqual(self.job.verification,'verified')
        self.assertEqual(len(self.job.attempt_ids),1)

    def test_changed_remote_period(self):
        self.startPatcher(patch.object(invoices,'DEVICE_VERIFIED',True))
        self.wizard().action_queue()
        self.job=self.doc.qbd_jobs
        self.ticket=self.call('authenticate',strUserName=self.conn.qbwc_username,strPassword=self.password)[0].text
        for body in (HOST,company(self.conn),PREFS.replace('2020-01-01',str(self.doc.date))):
            self.assertGreater(self.receive(response(self.send(),body)),0)
        for _ in range(2):
            self.assertGreater(self.receive(response(self.send(),code='1')),0)
        self.assertFalse(self.send())
        self.env.invalidate_all()
        self.assertEqual(self.job.state,'blocked')
        self.assertFalse(self.job.dispatched_at)
        self.assertEqual(self.job.snapshot_payload['cutoff'],'2020-01-01')
        self.assertEqual(self.conn.detected_closing_date,self.doc.date)

    def test_uncertain_after_changes(self):
        original=self.dispatch()
        self.call('closeConnection')
        self.env.invalidate_all()
        self.conn._update(dict(configured_closing_date=self.doc.date))
        self.doc.button_draft()
        with self.assertRaises(ValidationError):
            self.job.action_retry()
        with self.assertRaises(ValidationError):
            self.job.action_revalidate()
        wizard=self.wizard()
        self.assertEqual(wizard.results[0]['status'],'uncertain')
        wizard.action_queue()
        self.assertEqual(self.doc.qbd_jobs,self.job)
        self.assertEqual(self.job.exact_request,original)
        self.assertTrue(self.job.divergent)
        self.assertEqual(self.job.state,'uncertain')

    def test_permission_withdrawn(self):
        from odoo import Command
        self.begin()
        self.manager.write({'group_ids':[Command.unlink(self.env.ref(
            'gt_quickbooks_desktop_exchange.group_qbd_manager').id)]})
        for _ in range(2):
            self.assertGreater(self.receive(response(self.send(),code='1')),0)
        self.assertFalse(self.send())
        self.env.invalidate_all()
        self.assertFalse(self.job.attempt_ids)
        self.assertEqual(self.job.state,'blocked')

    def test_invoice_browser(self):
        self.a.name = 'Sample US Distributor'
        self.conn.name = 'US sales'
        self.partner_a.name = 'Sample customer'
        self.tax.tax_group_id.name = 'Sales tax'
        self.tax.invoice_label = '8%'
        from odoo import Command
        self.operator.write({'group_ids':[Command.link(self.env.ref('account.group_account_manager').id)]})
        self.browser_js('/odoo/account.move/%s' % self.doc.id, """
            (async () => {
                async function waitFor(selector) {
                    for (let i=0; i<200; i++) {
                        const element = document.querySelector(selector);
                        if (element && element.getClientRects().length) return element;
                        await new Promise(resolve => setTimeout(resolve, 100));
                    }
                    throw new Error('Missing '+selector);
                }
                (await waitFor("button[name='action_qbd_preflight']")).click();
                const report = await waitFor(".modal [name='report']");
                if (!report.innerText.includes('1080.00') || !report.innerText.includes('remote checks pending'))
                    throw new Error('Expected preflight results missing');
                if (document.querySelector(".modal button[name='action_queue']")?.getClientRects().length)
                    throw new Error('Dispatch must stay locked');
                console.log('test successful');
            })().catch(error => console.error(error.message));
        """, login=self.operator.login, timeout=90)

