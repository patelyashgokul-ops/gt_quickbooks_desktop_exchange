from unittest.mock import patch

from odoo.tests import HttpCase, tagged
from odoo.exceptions import AccessError, ValidationError

from . import test_invoices as fixture
from .common import ExchangeCase
from .test_protocol import HOST, PREFS, company, response
from .. import codec, payment_xml, invoice_xml
from ..models import payments, invoices, receipts


@tagged('post_install','-at_install')
class TestPayments(fixture.InvoiceSetup, ExchangeCase, HttpCase):
    call = fixture.TestInvoices.call
    send = fixture.TestInvoices.send
    receive = fixture.TestInvoices.receive
    returned = fixture.TestInvoices.returned

    def setUp(self):
        super().setUp()
        self.startPatcher(patch.object(invoices, 'DEVICE_VERIFIED', True))
        self.startPatcher(patch.object(payments, 'DEVICE_VERIFIED', True))
        method = self.inbound_payment_method_line
        method.payment_account_id = method.journal_id.default_account_id
        self.approve('payment_method', method, 'Check', 'PaymentMethod', PaymentMethodType='Check')
        self.approve('deposit_account', method.payment_account_id, 'Bank', 'Account', AccountType='Bank')
        self.as_user(self.conn,self.manager).action_approve_receipts()

    def pay(self, amount=400, docs=None, post=True):
        method = self.inbound_payment_method_line
        p = self.env['account.payment'].create(dict(payment_type='inbound', partner_type='customer',
            partner_id=self.partner_a.id, amount=amount, date=self.doc.date, journal_id=method.journal_id.id,
            payment_method_line_id=method.id))
        if post:
            p.action_post()
            for inv in (self.doc if docs is None else docs):
                (inv.line_ids | p.move_id.line_ids).filtered(
                    lambda l: l.account_id.account_type == 'asset_receivable').reconcile()
        return p

    def local(self, p):
        result = p.action_qbd_preflight()
        return self.env['gt.qbd.receipt'].browse(result['res_id'])

    def connect(self):
        self.ticket = self.call('authenticate',strUserName=self.conn.qbwc_username,strPassword=self.password)[0].text
        for body in (HOST,company(self.conn),PREFS):
            self.assertGreater(self.receive(response(self.send(),body)),0)

    def cleanup(self, job):
        self.assertIn('oldMessageSetID',self.send())
        self.assertEqual(self.receive(f'<QBXML><QBXMLMsgsRs oldMessageSetID="{job.recovery}" messageSetStatusCode="0"/></QBXML>'),100)
        self.call('closeConnection')
        self.env.invalidate_all()

    def remote(self, balance, doc=None):
        self.job = (doc or self.doc).qbd_jobs
        return self.returned().replace('>TX<',f'>TX{self.job.id}<').replace(
            '<BalanceRemaining>0.00',f'<BalanceRemaining>{balance}')

    def export(self, doc=None):
        doc = doc or self.doc
        self.wizard(doc).action_queue()
        self.connect()
        for _ in range(2):
            self.receive(response(self.send(),code='1'))
        body = self.remote('1080.00',doc)
        self.assertEqual(self.receive(response(self.send(),body).replace('<QBXMLMsgsRs>',
            f'<QBXMLMsgsRs messageSetStatusCode="0" newMessageSetID="{self.job.recovery}">')),80)
        self.assertEqual(self.receive(response(self.send(),body)),90)
        self.cleanup(self.job)

    def start(self, p):
        wizard = self.local(p)
        self.assertEqual(wizard.results[0]['status'],'eligible',wizard.report)
        wizard.action_queue()
        self.connect()
        for progress in (55,60):
            query = self.send()
            self.assertIn('ReceivePaymentQueryRq',query)
            self.assertEqual(self.receive(response(query,code='1')),progress)
        return p.qbd_jobs

    def receipt(self, job):
        d = job.snapshot_payload
        header = ''.join(f'<{k}><ListID>{d[k]}</ListID></{k}>' if k.endswith('Ref')
                         else f'<{k}>{d[k]}</{k}>' for k in payment_xml.HEADER)
        lines = ''.join('<AppliedToTxnRet><TxnID>{txn}</TxnID><TxnType>Invoice</TxnType>'
                        '<Amount>{amount}</Amount></AppliedToTxnRet>'.format(**a) for a in d['allocations'])
        return (f'<ReceivePaymentRet><TxnID>P{job.id}</TxnID><EditSequence>1</EditSequence>{header}'
                f'<ExternalGUID>{codec.guid(job.job_uuid)}</ExternalGUID>{lines}</ReceivePaymentRet>')

    def dispatch(self, p, before):
        j = self.start(p)
        self.assertEqual(self.receive(response(self.send(),before)),65)
        query = self.send()
        self.assertIn('ReceivePaymentAddRq',query)
        self.assertNotIn('IsAutoApply',query)
        self.assertEqual(query.count('<AppliedToTxnAdd>'),len(j.allocation_ids))
        return j, query

    def acknowledge(self, j, query):
        body = self.receipt(j)
        ack = response(query,body).replace('<QBXMLMsgsRs>',
            f'<QBXMLMsgsRs messageSetStatusCode="0" newMessageSetID="{j.recovery}">')
        self.assertEqual(self.receive(ack),80)
        self.assertEqual(self.receive(ack),80)
        self.env.invalidate_all()
        self.assertEqual(j.state,'acknowledged')
        return body

    def test_partial(self):
        self.export()
        p = self.pay()
        j, query = self.dispatch(p,self.remote(1080))
        body = self.acknowledge(j,query)
        self.assertEqual(self.receive(response(self.send(),body)),85)
        self.assertEqual(self.receive(response(self.send(),self.remote(680))),90)
        self.cleanup(j)
        self.assertEqual(j.batch_id.verified_total,400)
        self.assertEqual(j.allocation_ids.applied,400)
        self.assertEqual(self.local(p).results[0]['status'],'already_exported')
        frozen = j.allocation_ids.matches
        p.move_id.line_ids.remove_move_reconcile()
        self.assertTrue(j._diverged())
        self.assertEqual(j.allocation_ids.matches,frozen)
        self.assertTrue(j.binding_id)
        self.assertEqual(j.batch_id.verified_total,0)

    def test_source(self):
        p = self.pay()
        self.assertEqual(receipts.extract(p)['allocations'][0]['amount'],'400.00')
        self.assertEqual(self.local(p).results[0]['status'],'waiting_for_invoice')
        for pay in (self.pay(post=False),self.pay(docs=[]),self.pay(1000)):
            with self.assertRaises(ValidationError):
                receipts.extract(pay)
        with self.assertRaises(AccessError):
            self.as_user(self.conn,self.operator).action_approve_receipts()

