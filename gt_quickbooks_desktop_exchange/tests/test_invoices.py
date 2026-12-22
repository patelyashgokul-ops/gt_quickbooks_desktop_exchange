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


@tagged('post_install','-at_install')
class TestInvoices(ExchangeCase, HttpCase):
    def setUp(self):
        super().setUp()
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
        query=self.dispatch()
        self.assertIn('Part &amp; service',query)
        self.assertEqual(self.job.exact_request,query)
        self.assertEqual(self.job.attempt_ids.request_hash,digest(query))
        ack=self.ack(query)
        self.assertEqual(self.receive(ack),80)
        self.assertEqual(self.receive(ack),80)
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

    def test_lost(self):
        query=self.dispatch()
        self.call('closeConnection')
        self.env.invalidate_all()
        self.assertEqual(self.job.state,'uncertain')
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
        self.assertFalse(self.job.binding_id)

    def test_candidate(self):
        self.begin()
        self.assertEqual(self.receive(response(self.send(),self.returned())),100)
        self.env.invalidate_all()
        self.assertEqual(self.job.state,'blocked')
        self.assertFalse(self.job.exact_request)
        self.assertEqual(self.job.evidence_ids.txn,'TX')

    def test_difference(self):
        self.assertEqual(self.receive(self.ack(self.dispatch())),80)
        self.assertEqual(self.receive(response(self.send(),self.returned('995'))),100)
        self.env.invalidate_all()
        self.assertEqual(self.job.binding_id.remote_txn_id,'TX')
        self.assertEqual(self.job.difference,-5)
        self.assertEqual(self.job.verification,'mismatch')
        self.assertFalse(self.job._payment_identity())

