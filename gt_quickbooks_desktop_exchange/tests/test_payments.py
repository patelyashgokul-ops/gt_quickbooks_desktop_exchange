from unittest.mock import patch

from odoo.tests import HttpCase, tagged
from odoo.exceptions import AccessError, ValidationError

from . import test_invoices as fixture
from .common import ExchangeCase
from .test_protocol import HOST, PREFS, company, response
from .. import codec, payment_xml, invoice_xml
from ..models import payments, invoices, receipts


class ReceiptSetup(fixture.InvoiceSetup):
    call = fixture.TestInvoices.call
    send = fixture.TestInvoices.send
    receive = fixture.TestInvoices.receive
    returned = fixture.TestInvoices.returned

    def setUp(self):
        super().setUp()
        self.startPatcher(patch.object(invoices, 'DEVICE_VERIFIED', True))
        self.startPatcher(patch.object(payments, 'DEVICE_VERIFIED', True))
        method = self.inbound_payment_method_line
        self.clearing = method.payment_account_id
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


@tagged('post_install','-at_install')
class TestPayments(ReceiptSetup, ExchangeCase, HttpCase):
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
        p.move_id.line_ids.remove_move_reconcile()
        self.assertEqual(self.local(p).results[0]['status'], 'uncertain')
        self.assertTrue(j.divergent)
        self.assertEqual(j.exact_request, query)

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


    def test_demonstration(self):
        self.partner_a.name = 'Industrial Supplies Customer'
        docs = [self.make(lines=[(1, price, 0)]) for price in (4629.63,3703.70,2777.78)]
        self.assertEqual([d.amount_total for d in docs], [5000,4000,3000])
        for doc in docs:
            self.export(doc)
        p = self.pay(10000, docs)
        originals = [d.qbd_jobs.snapshot_hash for d in docs]
        moves = self.env['account.move'].search_count([])
        j, query = self.dispatch(p,''.join(self.remote(d.amount_total,d) for d in docs))
        self.assertEqual(sorted(j.allocation_ids.mapped('amount')), [1000,4000,5000])
        self.assertEqual(query.count('<ReceivePaymentAdd>'),1)
        self.assertFalse(any(s in query for s in ('SetCredit','Discount','DepositAdd','CreditCard','IsAutoApply')))
        body = self.acknowledge(j,query)
        read = self.send()
        self.assertIn(f'<TxnID>P{j.id}</TxnID>',read)
        self.assertEqual(self.receive(response(read,body)),85)
        self.assertEqual(self.receive(response(self.send(),''.join(
            self.remote(b,d) for b,d in zip((0,0,2000),docs)))),90)
        self.cleanup(j)
        self.assertEqual([d.qbd_jobs.snapshot_hash for d in docs],originals)
        self.assertEqual(self.env['account.move'].search_count([]),moves)
        self.assertEqual(j.batch_id.verified_total,10000)
        self.assertEqual(j.batch_id.expected_allocated,10000)
        self.assertEqual(j.batch_id.verified_allocated,10000)
        self.assertEqual(sum(j.allocation_ids.mapped('applied')),10000)
        self.assertEqual(self.local(p).results[0]['status'],'already_exported')
        self.assertEqual(docs[-1].amount_residual,2000)
        self.assertEqual(self.local(self.pay(docs=[])).results[0]['code'],'unallocated_payment')
        self.conn._update(dict(configured_closing_date=p.date))
        self.assertEqual(self.local(self.pay(20,[docs[-1]])).results[0]['code'],'closed_payment_period')

    def test_comparison_matrix(self):
        self.export()
        second = self.make()
        self.export(second)
        p = self.pay(1200,[self.doc,second])
        self.local(p).action_queue()
        job = p.qbd_jobs
        body = self.receipt(job)
        data = job.snapshot_payload
        def compare(text):
            return payment_xml.compare(fixture.codec.parse('<QBXML>'+text+'</QBXML>')[0],data)
        self.assertFalse(compare(body)['differences'])
        for marker in ('>Buyer<','>AR<','>Bank<','>Check<','>'+data['TxnDate']+'<','>'+data['RefNumber']+'<',
                       '>1200.00<','>1080.00<','>'+data['allocations'][0]['txn']+'<'):
            with self.subTest(marker=marker):
                self.assertIn(marker,body)
                self.assertTrue(compare(body.replace(marker,'>1.00<'))['differences'])
        for extra in ('<UnusedPayment>0.01</UnusedPayment>','<UnusedCredits>1</UnusedCredits>'):
            self.assertTrue(compare(body.replace('</ReceivePaymentRet>',extra+'</ReceivePaymentRet>'))['differences'])
        for extra in ('<LinkedTxn/>','<DiscountAmount>1</DiscountAmount>'):
            self.assertTrue(compare(body.replace('</AppliedToTxnRet>',extra+'</AppliedToTxnRet>'))['differences'])
        self.assertTrue(compare(body.replace('1080.00','1079.99').replace('120.00','120.01'))['differences'])
        for amount in ('0.00','-1.00','1080.01','1080.001'):
            bad = dict(data, allocations=[dict(data['allocations'][0],amount=amount),data['allocations'][1]])
            with self.assertRaises(ValueError):
                invoice_xml.request('Add','1',bad,job.job_uuid,job.recovery)

    def test_mixed(self):
        self.export()
        p = self.pay(1080)
        w = self.local(p | self.pay(docs=[]) | self.pay(post=False))
        self.assertEqual([r['status'] for r in w.results],['eligible','blocked','blocked'])
        w.action_queue()
        b = p.qbd_jobs.batch_id
        self.assertEqual((b.selected_count,b.excluded_count,b.expected_total),(3,2,1080))
        self.assertEqual(len(p.qbd_jobs),1)
        w.action_queue()
        self.assertEqual(len(p.qbd_jobs),1)

    def test_mapping_and_authority(self):
        self.export()
        p = self.pay()
        self.assertEqual(receipts.extract(p),receipts.extract(p))
        for kind in ('deposit_account','customer','payment_method','receivable_account'):
            with self.env.cr.savepoint() as sp:
                self.maps[kind]._update(dict(state='invalid'))
                self.assertEqual(self.local(p).results[0]['status'],'blocked')
                sp.rollback()
        self.conn.action_suspend_receipts()
        self.assertEqual(self.local(p).results[0]['status'],'blocked')
        self.as_user(self.conn,self.manager).action_approve_receipts()
        self.conn._update(dict(exchange_start_date=p.date+fixture.timedelta(days=1)))
        self.assertEqual(self.local(p).results[0]['code'],'closed_payment_period')

    def test_missing_readback(self):
        self.export()
        j, query = self.dispatch(self.pay(),self.remote(1080))
        self.acknowledge(j,query)
        self.assertEqual(self.receive(response(self.send(),code='1')),100)
        self.env.invalidate_all()
        self.assertTrue(j.binding_id)
        self.assertEqual(j.verification,'remote_missing')
        self.assertEqual(j.issue_ids.exception_type,'remote_payment_missing')

    def test_cutoff_changed(self):
        self.export()
        p = self.pay()
        j = self.start(p)
        self.assertEqual(self.receive(response(self.send(),self.remote(1080))),65)
        self.conn._update(dict(configured_closing_date=p.date))
        self.assertFalse(self.send())
        self.env.invalidate_all()
        self.assertEqual(j.issue_ids.exception_type,'closed_payment_period')
        self.assertFalse(j.dispatched_at)


    def test_operator_scope(self):
        from odoo import Command
        self.export()
        self.operator.write({'group_ids':[Command.link(self.env.ref('account.group_account_manager').id)]})
        p = self.pay()
        wizard = self.as_user(self.local(self.as_user(p,self.operator)),self.operator)
        wizard.action_queue()
        job = p.qbd_jobs
        self.assertEqual(self.as_user(job.allocation_ids,self.operator).read(['amount'])[0]['amount'],400)
        for row in (job,job.allocation_ids,job.batch_id):
            with self.assertRaises(AccessError):
                self.as_user(row,self.viewer).read(['company_id'])

    def test_lost_investigation(self):
        self.export()
        j, query = self.dispatch(self.pay(),self.remote(1080))
        body = self.receipt(j)
        self.call('closeConnection')
        self.env.invalidate_all()
        j.action_scan()
        self.connect()
        self.assertEqual(self.receive(response(self.send(),body)),100)
        self.env.invalidate_all()
        j.evidence_ids[0].action_check()
        self.connect()
        self.assertEqual(self.receive(response(self.send(),body)),100)
        self.env.invalidate_all()
        row = j.evidence_ids[0]
        self.assertEqual(row.stage,'Candidate')
        row._decide('Independent receipt and bank evidence ID 42',link=True)
        self.assertEqual(j.state,'acknowledged')
        for issue in j.issue_ids:
            issue.write(dict(resolution_reason='External ID confirmed',evidence_reference='42'))
            issue.action_resolve()
        j.action_readback()
        self.connect()
        self.assertEqual(self.receive(response(self.send(),body)),85)
        self.assertEqual(self.receive(response(self.send(),self.remote(680))),90)
        self.cleanup(j)
        self.assertEqual(j.state,'verified')
        self.assertEqual(j.exact_request,query)
        self.assertEqual(len(j.attempt_ids),1)

    def test_wrong_file(self):
        self.export()
        p = self.pay()
        self.local(p).action_queue()
        self.ticket = self.call('authenticate',strUserName=self.conn.qbwc_username,strPassword=self.password)[0].text
        self.receive(response(self.send(),HOST))
        self.assertEqual(self.receive(response(self.send(),company(self.conn).replace('Synthetic','Another'))),-1)
        self.env.invalidate_all()
        self.assertFalse(p.qbd_jobs.attempt_ids)

    def test_conflicting_ack(self):
        self.export()
        j, query = self.dispatch(self.pay(),self.remote(1080))
        body = self.acknowledge(j,query)
        ack = response(query,body.replace('<TxnID>P','<TxnID>Wrong')).replace('<QBXMLMsgsRs>',
            f'<QBXMLMsgsRs messageSetStatusCode="0" newMessageSetID="{j.recovery}">')
        self.assertEqual(self.receive(ack),-1)
        self.env.invalidate_all()
        self.assertEqual(j.remote_txn,'P'+str(j.id))
        self.assertIn('duplicate_conflict',j.issue_ids.mapped('exception_type'))

    def test_expired(self):
        self.export()
        j, query = self.dispatch(self.pay(),self.remote(1080))
        recovery = j.recovery
        j.dispatch_session_id._update(dict(expires_at=fixture.now()-fixture.timedelta(minutes=10)))
        self.env['gt.qbd.connection']._expire_financial()
        self.assertEqual(j.state,'uncertain')
        self.assertEqual(j.recovery,recovery)
        self.assertEqual(j.exact_request,query)
        self.assertEqual(j.batch_id.uncertain_count,1)
        with self.assertRaises(ValidationError):
            j.action_revalidate()


    def test_bank_settlement(self):
        method = self.inbound_payment_method_line
        clearing = self.clearing or self.env['account.account'].create(dict(
            code='117990', name='Outstanding fixture', account_type='asset_current', reconcile=True))
        method.payment_account_id = clearing
        self.approve('deposit_account', clearing, 'Undeposited', 'Account',
                     AccountType='OtherCurrentAsset', SpecialAccountType='UndepositedFunds')
        self.export()
        p = self.pay(1080)
        j, query = self.dispatch(p,self.remote(1080))
        self.assertIn('<DepositToAccountRef><ListID>Undeposited',query)
        body = self.acknowledge(j,query)
        self.assertEqual(self.receive(response(self.send(),body)),85)
        self.assertEqual(self.receive(response(self.send(),self.remote(0))),90)
        self.cleanup(j)
        st = self.env['account.bank.statement.line'].create(dict(journal_id=p.journal_id.id,
            date=p.date, amount=p.amount, payment_ref='Deposit', counterpart_account_id=clearing.id))
        (p.move_id.line_ids | st.move_id.line_ids).filtered(lambda l: l.account_id == clearing).reconcile()
        self.assertTrue(p.is_matched)
        self.assertFalse(j._diverged())
        self.assertEqual(self.local(p).results[0]['status'],'already_exported')
        self.assertEqual(len(j.attempt_ids),1)

    def test_lifecycle(self):
        p = self.pay(docs=[])
        p.action_cancel()
        with self.assertRaises(ValidationError):
            receipts.extract(p)
        for values in (dict(partner_type='supplier'),dict(payment_type='outbound'),
                       dict(partner_id=self.a.partner_id.id),dict(amount=0)):
            draft = self.pay(post=False)
            draft.write(values)
            with self.assertRaises(ValidationError):
                receipts.extract(draft)
        self.inbound_payment_method_line.payment_account_id = False
        p = self.pay(docs=[])
        # Community supplies its own fallback account during create. A fallback
        # has no explicit receipt policy, even though there is a posted entry.
        self.assertEqual(p.move_id.state,'posted')
        with self.assertRaisesRegex(ValidationError,'unsupported_receipt_recognition'):
            receipts.extract(p)
        p = self.pay(post=False)
        p.outstanding_account_id = False
        p.action_post()
        self.assertFalse(p.move_id)
        with self.assertRaisesRegex(ValidationError,'missing_posted_payment_entry'):
            receipts.extract(p)

    def test_no_replacement(self):
        self.export()
        p = self.pay()
        j, query = self.dispatch(p,self.remote(1080))
        body = self.acknowledge(j,query)
        self.receive(response(self.send(),body))
        self.receive(response(self.send(),self.remote(680)))
        self.cleanup(j)
        p.move_id.line_ids.remove_move_reconcile()
        p.action_cancel()
        self.env['gt.qbd.connection']._expire_financial()
        self.assertTrue(j.divergent)
        self.assertEqual(j.issue_ids.exception_type,'payment_reversed')
        self.assertEqual(j.exact_request,query)
        self.assertEqual(self.local(p).results[0]['status'],'requires_review')

    def test_dependency_matrix(self):
        self.export()
        p = self.pay()
        inv = self.doc.qbd_jobs
        for change in (dict(state='uncertain'),dict(verification='mismatch'),dict(divergent=True),
                       dict(verification='pending'),dict(source_fingerprint='changed')):
            with self.env.cr.savepoint() as sp:
                inv._update(change)
                self.assertEqual(self.local(p).results[0]['code'],'invoice_verification_failed')
                sp.rollback()
        extra = self.make()
        other = self.pay(800,[self.doc,extra])
        self.assertEqual(self.local(other).results[0]['status'],'waiting_for_invoice')
        self.export(extra)
        self.assertEqual(self.local(other).results[0]['status'],'eligible')

    def test_external_balance(self):
        self.export()
        j = self.start(self.pay())
        self.assertEqual(self.receive(response(self.send(),self.remote(1079))),100)
        self.env.invalidate_all()
        self.assertEqual(j.issue_ids.exception_type,'payment_allocation_difference')
        self.assertFalse(j.attempt_ids)

    def test_rejection(self):
        self.export()
        j, query = self.dispatch(self.pay(),self.remote(1080))
        rejection = response(query,code='3140',severity='Error').replace('<QBXMLMsgsRs>',
            f'<QBXMLMsgsRs messageSetStatusCode="0" newMessageSetID="{j.recovery}">')
        self.assertEqual(self.receive(rejection),100)
        self.env.invalidate_all()
        self.assertEqual(j.state,'failed')
        other = self.start(self.pay())
        self.assertEqual(self.receive(response(self.send(),self.remote(1080))),65)
        self.assertIn('ReceivePaymentAddRq',self.send())
        self.assertNotEqual(other.recovery,j.recovery)


    def test_direct_matches(self):
        p = self.pay(docs=[])
        credit = p._seek_for_lines()[1]
        debit = self.doc.line_ids.filtered(lambda l: l.account_id == credit.account_id)
        parts = self.env['account.partial.reconcile'].create([dict(debit_move_id=debit.id,
            credit_move_id=credit.id, amount=value, debit_amount_currency=value, credit_amount_currency=value)
            for value in (150,250)])
        rows = receipts.extract(p)['allocations']
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['amount'],'400.00')
        self.assertEqual([m[0] for m in rows[0]['matches']],parts.ids)
        for changes, reason in [
                (dict(amount=151,debit_amount_currency=151,credit_amount_currency=151),'payment_overallocation'),
                (dict(amount=-1),'unsupported_payment_adjustment'),
                (dict(credit_amount_currency=149),'unsupported_payment_adjustment'),
                (dict(draft_caba_move_vals={'pending':True}),'unsupported_payment_adjustment')]:
            with self.env.cr.savepoint() as sp:
                parts[0].write(changes)
                with self.assertRaisesRegex(ValidationError,reason):
                    receipts.extract(p)
                sp.rollback()

    def test_disallowed_destinations(self):
        self.export()
        p = self.pay()
        for kind, change in (
            ('payment_method',dict(PaymentMethodType='Cash')),
            ('payment_method',dict(PaymentMethodType='GiftCard')),
            ('deposit_account',dict(AccountType='OtherCurrentAsset')),
            ('deposit_account',dict(CurrencyRef='EUR')),
            ('receivable_account',dict(AccountType='Income'))):
            with self.env.cr.savepoint() as sp:
                ref = self.maps[kind].remote_record_id
                ref._update(dict(details=dict(ref.details,**change)))
                self.assertEqual(self.local(p).results[0]['status'],'blocked')
                sp.rollback()

    def test_recovery_conflict(self):
        self.export()
        j, query = self.dispatch(self.pay(),self.remote(1080))
        ack = response(query,self.receipt(j)).replace('<QBXMLMsgsRs>',
            '<QBXMLMsgsRs messageSetStatusCode="0" newMessageSetID="wrong">')
        self.assertEqual(self.receive(ack),-1)
        self.env.invalidate_all()
        self.assertEqual(j.state,'uncertain')
        self.assertFalse(j.binding_id)
        self.assertEqual(j.recovery,j.attempt_ids.recovery_identifier)
        j.action_scan()
        self.connect()
        self.receive(response(self.send(),code='1'))
        self.assertEqual(self.receive(response(self.send(),code='1')),100)
        self.env.invalidate_all()
        self.assertEqual(j.state,'uncertain')
        self.assertEqual(len(j.attempt_ids),1)


    def test_adjustment_and_currency(self):
        method = self.inbound_payment_method_line
        common = dict(payment_type='inbound',partner_type='customer',partner_id=self.partner_a.id,
                      date=self.doc.date,journal_id=method.journal_id.id,payment_method_line_id=method.id)
        fee = self.env['account.payment'].create(dict(common,amount=980,write_off_line_vals=[
            dict(name='Fee',account_id=self.company_data['default_account_expense'].id,
                 balance=20,amount_currency=20,currency_id=self.a.currency_id.id,partner_id=self.partner_a.id)]))
        fee.action_post()
        self.assertEqual(len(fee.move_id.line_ids),3)
        with self.assertRaisesRegex(ValidationError,'unsupported_payment_adjustment'):
            receipts.extract(fee)
        euro = self.env.ref('base.EUR')
        euro.active = True
        foreign = self.env['account.payment'].create(dict(common,amount=50,currency_id=euro.id))
        foreign.action_post()
        with self.assertRaisesRegex(ValidationError,'unsupported_currency'):
            receipts.extract(foreign)

    def test_company_scope(self):
        from odoo import Command
        self.env['account.chart.template'].try_loading('generic_coa',self.b)
        bank = self.env['account.journal'].with_company(self.b).search([
            ('company_id','=',self.b.id),('type','=','bank')],limit=1)
        foreign = self.env['account.payment'].with_company(self.b).create(dict(
            partner_id=self.partner_a.id, company_id=self.b.id, payment_type='inbound',partner_type='customer',
            journal_id=bank.id,amount=100,date=self.doc.date))
        local = self.pay()
        with self.assertRaises(ValidationError):
            (local | foreign).action_qbd_preflight()
        w = self.env['gt.qbd.receipt'].create(dict(connection_id=self.conn.id,
            payment_ids=[Command.set([local.id,foreign.id])]))
        with self.assertRaises(ValidationError):
            w.action_queue()
        self.assertFalse(local.qbd_jobs)


    def test_date_policy(self):
        self.export()
        p = self.pay()
        tomorrow = p.date + fixture.timedelta(days=1)
        yesterday = p.date - fixture.timedelta(days=1)
        for vals in (dict(configured_closing_date=p.date),dict(configured_closing_date=tomorrow),
                     dict(closing_date_verified_at=fixture.now()-fixture.timedelta(hours=2)),
                     dict(exchange_start_date=tomorrow),dict(receipt_approval=False)):
            with self.env.cr.savepoint() as sp:
                self.conn._update(vals)
                self.assertEqual(self.local(p).results[0]['status'],'blocked')
                sp.rollback()
        self.conn._update(dict(configured_closing_date=yesterday))
        self.assertEqual(self.local(p).results[0]['status'],'eligible')
        self.assertEqual(receipts.extract(p)['TxnDate'],str(p.date))
        method = p.payment_method_line_id
        later = self.env['account.payment'].create(dict(payment_type='inbound',partner_type='customer',
            partner_id=self.partner_a.id, amount=200, date=tomorrow, journal_id=p.journal_id.id,
            payment_method_line_id=method.id))
        later.action_post()
        (self.doc.line_ids | later.move_id.line_ids).filtered(
            lambda l: l.account_id.account_type == 'asset_receivable').reconcile()
        self.conn._update(dict(configured_closing_date=p.date))
        self.assertEqual(self.local(later).results[0]['code'],'closed_payment_period')

    def test_remote_original_preserved(self):
        self.export()
        p = self.pay()
        j = self.start(p)
        altered = self.remote(1080).replace('>Buyer<','>Unrelated<').replace('>AR<','>OtherAR<')
        self.assertEqual(self.receive(response(self.send(),altered)),100)
        self.env.invalidate_all()
        self.assertEqual(j.issue_ids.exception_type,'invoice_verification_failed')
        self.assertFalse(j.attempt_ids)
        self.assertEqual(set(j.evidence_ids[0].details['differences']),{'CustomerRef','ARAccountRef'})

