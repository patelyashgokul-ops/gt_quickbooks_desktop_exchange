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
        d = self.job.snapshot_payload
        return self.returned(d['Subtotal']).replace('>80.00<', '>'+d['SalesTaxTotal']+'<').replace('>TX<',f'>TX{self.job.id}<').replace(
            '<BalanceRemaining>0.00',f'<BalanceRemaining>{balance}')

    def export(self, doc=None):
        doc = doc or self.doc
        self.wizard(doc).action_queue()
        self.connect()
        for _ in range(2):
            self.receive(response(self.send(),code='1'))
        body = self.remote(doc.amount_total,doc)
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
        self.env.invalidate_all()
        self.assertTrue(query,(j.state,j.divergent,self.conn.run_id.error,
            self.env['gt.qbd.exception'].search([('job_id','=',j.id)]).mapped('exception_type'),
            [(e.stage,e.result,e.create_date) for e in j.evidence_ids]))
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


    def test_multi(self):
        second, third = self.make(), self.make()
        for doc in (self.doc, second, third):
            self.export(doc)
        p = self.pay(2360, [self.doc,second,third])
        j, query = self.dispatch(p, ''.join(self.remote(1080,d) for d in (self.doc,second,third)))
        self.assertEqual(sorted(j.allocation_ids.mapped('amount')), [200,1080,1080])
        body = self.acknowledge(j,query)
        self.assertEqual(self.receive(response(self.send(),body)),85)
        after = self.remote(0) + self.remote(0,second) + self.remote(880,third)
        self.assertEqual(self.receive(response(self.send(),after)),90)
        self.cleanup(j)
        self.assertEqual(j.batch_id.verified_total,2360)
        self.assertEqual(third.amount_residual,880)

    def test_sequential(self):
        self.export()
        previous = ''
        balance = 1080
        for amount in (300,500,280):
            p = self.pay(amount)
            self.local(p).action_queue()
            self.connect()
            self.receive(response(self.send(),code='1'))
            self.assertEqual(self.receive(response(self.send(),previous)),60)
            self.assertEqual(self.receive(response(self.send(),self.remote(balance))),65)
            job = p.qbd_jobs
            body = self.acknowledge(job,self.send())
            previous += body
            self.assertEqual(self.receive(response(self.send(),body)),85)
            balance -= amount
            self.assertEqual(self.receive(response(self.send(),self.remote(balance))),90)
            self.cleanup(job)
            self.assertEqual(job.state,'verified')
        self.assertEqual(self.doc.amount_residual,0)

    def test_mismatch(self):
        self.export()
        j, query = self.dispatch(self.pay(),self.remote(1080))
        body = self.acknowledge(j,query)
        self.assertEqual(self.receive(response(self.send(),body.replace('<TxnID>TX','<TxnID>WRONG'))),100)
        self.env.invalidate_all()
        self.assertEqual(j.verification,'mismatch')
        self.assertTrue(j.binding_id)
        self.assertEqual(j.batch_id.verified_total,0)
        self.assertEqual(j.allocation_ids.delta,-400)

    def test_lost_overlap(self):
        self.export()
        p, other = self.pay(), self.pay(300)
        j, query = self.dispatch(p,self.remote(1080))
        self.call('closeConnection')
        self.env.invalidate_all()
        self.assertEqual(j.state,'uncertain')
        self.assertEqual(j.exact_request,query)
        self.assertEqual(self.local(p).results[0]['status'],'uncertain')
        with self.assertRaises(ValidationError):
            j.action_retry()
        self.conn._update(dict(closing_date_verified_at=fixture.now()))
        second = self.start(other)
        self.assertEqual(self.receive(response(self.send(),self.remote(1080))),100)
        self.env.invalidate_all()
        self.assertEqual(second.state,'blocked')
        self.assertFalse(second.attempt_ids)

    def test_balance_and_cutover(self):
        self.export()
        p = self.pay()
        j = self.start(p)
        self.assertEqual(self.receive(response(self.send(),self.remote(399))),100)
        self.env.invalidate_all()
        self.assertEqual(j.state,'blocked')
        self.assertFalse(j.attempt_ids)
        self.assertEqual(j.evidence_ids[0].details['expected'],'1080.00')

    def test_gate_change(self):
        self.export()
        p = self.pay()
        j = self.start(p)
        self.assertEqual(self.receive(response(self.send(),self.remote(1080))),65)
        p.move_id.line_ids.remove_move_reconcile()
        self.assertFalse(self.send())
        self.env.invalidate_all()
        self.assertTrue(j.divergent)
        self.assertFalse(j.attempt_ids)

    def test_candidate(self):
        self.export()
        p = self.pay()
        self.local(p).action_queue()
        self.connect()
        j = p.qbd_jobs
        self.assertEqual(self.receive(response(self.send(),self.receipt(j))),100)
        self.env.invalidate_all()
        self.assertEqual(j.state,'blocked')
        self.assertFalse(j.binding_id)
        with self.assertRaises(ValidationError):
            j.evidence_ids._decide('Equal amount is insufficient',link=True)

    def test_security(self):
        self.export()
        p = self.pay()
        w = self.local(p)
        with patch.object(payments,'DEVICE_VERIFIED',False), self.assertRaises(ValidationError):
            w.action_queue()
        w.action_queue()
        job = p.qbd_jobs
        for record in (job, job.allocation_ids, job.batch_id):
            with self.assertRaises(AccessError):
                self.as_user(record,self.other).read(['company_id'])
            with self.assertRaises(AccessError):
                self.as_user(record,self.manager).unlink()
        with self.assertRaises(AccessError):
            self.as_user(job.allocation_ids,self.manager).write(dict(amount=1))
        with self.assertRaises(AccessError):
            self.as_user(job,self.manager).read(['exact_request','snapshot_payload'])
        with self.assertRaises(AccessError):
            self.as_user(p,self.viewer).action_qbd_preflight()

