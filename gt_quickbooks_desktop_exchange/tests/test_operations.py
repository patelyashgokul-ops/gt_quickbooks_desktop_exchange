"""Real Odoo accounting and HTTP sessions with synthetic US qbXML."""
import logging
import time
from datetime import timedelta

from odoo import Command
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import HttpCase, tagged

from .common import ExchangeCase
from .test_payments import ReceiptSetup
from .test_protocol import response
from ..models.discovery import now
from ..models.reconciliation import balance
from ..models.recovery import classify

_logger = logging.getLogger(__name__)


@tagged('post_install','-at_install')
class TestOperations(ReceiptSetup, ExchangeCase, HttpCase):
    def accountant(self, user):
        user.write({'group_ids':[Command.link(self.env.ref('account.group_account_manager').id)]})

    def request(self, jobs):
        return self.env['gt.qbd.reconciliation.run'].browse(jobs.action_reconcile()['res_id'])

    def observe(self, body):
        self.connect()
        query = self.send()
        self.assertIn('QueryRq',query)
        self.assertIn('<TxnID>',query)
        self.assertNotIn('AddRq',query)
        self.assertEqual(self.receive(response(query,body,code='0' if body else '1')),100)
        self.call('closeConnection')
        self.env.invalidate_all()

    def test_balance_policy(self):
        self.assertEqual(balance(10000,6000,2000,2000,4000),('synchronization_delay',4000,0,2000))
        self.assertEqual(balance(10000,6000,2000,2000,3500),('balance_difference',4000,-500,2000))
        self.assertEqual(balance(10000,6000,0,2000,4000)[0],'insufficient_evidence')
        self.assertEqual(balance(10000,10000,0,0,0),('verified',0,0,0))

    def test_status_policy(self):
        self.assertEqual([classify(x) for x in ('0','600','9001','9002','9004','9005','777')],
            ['set_ok','unknown','checksum_conflict','response_missing','invalid_identifier','storage_failure','unknown'])
        self.assertEqual(classify('600',True),'cleanup_missing')
        self.export()
        job, query = self.dispatch(self.pay(),self.remote(1080))
        self.assertEqual(self.receive(f'<QBXML><QBXMLMsgsRs newMessageSetID="{job.recovery}" messageSetStatusCode="9005"/></QBXML>'),-1)
        self.env.invalidate_all()
        self.assertEqual(job.state,'uncertain')
        self.assertEqual(job.case_ids.status_class,'storage_failure')
        self.assertEqual(job.case_ids.interruption,'SDK storage_failure')
        self.assertEqual(self.conn.hold_reason,'storage_failure')
        self.assertFalse(self.conn._authorized_invoice())
        self.assertEqual(job.exact_request,query)
        self.assertFalse(job.binding_id)
        self.conn.action_rotate()
        self.assertEqual(job._open_case(),job.case_ids)
        self.assertEqual(len(job.case_ids),1)
        self.assertEqual(job.case_ids.recovery,job.recovery)
        self.assertEqual(job.case_ids.request_hash,job.attempt_ids.request_hash)
        self.assertEqual(job.issue_ids.urgency,'critical')
        with self.assertRaises(ValidationError):
            job.action_retry()
        for user in (self.other,self.operator,self.viewer):
            with self.assertRaises(AccessError):
                self.as_user(job.case_ids,user).action_search()
        self.accountant(self.manager)
        case = self.as_user(job.case_ids,self.manager)
        case.action_note('Independent review pending')
        self.assertIn('review pending',case.notes)
        with self.assertRaises(AccessError):
            case.with_context(default_state='resolved').write({'state':'resolved'})
        with self.assertRaises(AccessError):
            case.unlink()
        job.issue_ids.write(dict(resolution_reason='Review',evidence_reference='1'))
        with self.assertRaises(ValidationError):
            job.issue_ids.action_resolve()
        d = self.conn.dashboard(start='2099-01-01')
        self.assertEqual(d['cards'][3]['count'],1)

    def test_reconciliation_changes(self):
        self.export()
        j = self.doc.qbd_jobs
        count = self.env['account.move'].search_count([])
        run = self.request(j)
        self.assertEqual(run.state,'waiting')
        self.assertIn('withheld',run.controls)
        self.observe(self.remote(1080).replace('>1</EditSequence>','>2</EditSequence>'))
        self.assertEqual(run.state,'completed')
        self.assertEqual(run.line_ids.status,'verified')
        bad = self.request(j)
        self.observe(self.remote(980))
        self.assertEqual(bad.state,'completed_with_exceptions')
        self.assertEqual(bad.line_ids.status,'balance_difference')
        self.assertEqual(bad.line_ids.balance_delta,-100)
        self.assertEqual(bad.line_ids.gross,100)
        self.assertEqual(run.line_ids.observed_balance,1080)
        self.assertEqual(j.remote_txn,run.line_ids.remote_txn)
        issue = bad.line_ids.exception_id
        issue.write(dict(resolution_reason='Reviewed',evidence_reference='Ledger 43'))
        with self.assertRaises(ValidationError):
            issue.action_resolve()
        self.assertFalse(j._payment_identity())
        self.request(j)
        self.observe(self.remote(1080))
        issue.action_resolve()
        self.assertTrue(j._payment_identity())
        missing = self.request(j)
        self.observe('')
        self.assertEqual(missing.line_ids.status,'remote_missing')
        self.assertFalse(missing.line_ids.amount_known)
        self.assertEqual(j.state,'acknowledged')
        self.assertEqual(j.attempt_count,1)
        self.assertEqual(self.env['account.move'].search_count([]),count)

    def test_opposite_and_permissions(self):
        second = self.make()
        for doc in (self.doc,second):
            self.export(doc)
        jobs = (self.doc|second).qbd_jobs
        run = self.request(jobs)
        self.observe(self.remote(1180))
        self.assertFalse(run.completed_at)
        self.observe(self.remote(980,second))
        self.assertIn('net 0.00 · gross 200.00',run.controls)
        for record in (run,run.line_ids, jobs):
            with self.assertRaises(AccessError):
                self.as_user(record,self.other).read(['company_id'])
            with self.assertRaises(AccessError):
                self.as_user(record,self.viewer).read(['company_id'])
        self.accountant(self.viewer)
        self.assertIn('200.00',self.as_user(run,self.viewer).controls)
        with self.assertRaises(AccessError):
            self.as_user(jobs,self.viewer).action_reconcile()
        with self.assertRaises(AccessError):
            self.as_user(run.line_ids,self.manager).write(dict(status='verified'))
        d = self.as_user(self.conn,self.viewer).dashboard()
        self.assertEqual(d['cards'][-1]['count'],2)
        self.assertIn(('Gross','200.00'),d['totals'][2]['values'])

    def test_retry(self):
        self.export()
        job = self.doc.qbd_jobs
        run = self.request(job)
        for n in range(3):
            self.connect()
            self.assertIn('InvoiceQueryRq',self.send())
            self.call('closeConnection')
            self.env.invalidate_all()
            line = run.line_ids
            self.assertEqual(line.attempts,n+1)
            self.assertGreater(line.retry_at,now())
            self.conn._expire_financial()
            self.conn._expire_financial()
            self.assertEqual(job.attempt_count,1)
            self.assertFalse(run.completed_at)
            line._update(dict(retry_at=now()-timedelta(seconds=1)))
        self.assertEqual(run.state,'incomplete')
        self.assertEqual(job.state,'verified')

    def test_period_activity(self):
        self.accountant(self.manager)
        self.conn.write(dict(configured_closing_date=self.doc.date))
        for _ in range(2):
            self.assertFalse(self.wizard().eligible)
        domain = [('source_move_id','=',self.doc.id)]
        issue = self.env['gt.qbd.exception'].search(domain)
        self.assertEqual(len(issue),1)
        self.assertEqual(issue.occurrences,2)
        self.assertEqual(issue.exception_type,'closed_period')
        self.assertTrue(self.as_user(issue,self.manager).has_access('read'))
        self.assertTrue(self.as_user(self.doc,self.manager).has_access('read'))
        self.assertTrue(issue.activity_id)
        self.assertEqual(len(self.doc.activity_ids),1)
        with self.assertRaises(AccessError):
            self.as_user(issue,self.operator).action_resolve()
        with self.assertRaises(ValidationError):
            issue.action_resolve()
        issue.write(dict(resolution_reason='Checked cutoff',evidence_reference='Review 10'))
        with self.assertRaises(ValidationError):
            issue.action_resolve()
        self.conn.write(dict(configured_closing_date=False))
        issue.action_resolve()
        self.assertFalse(issue.activity_id)
        self.conn.write(dict(configured_closing_date=self.doc.date))
        self.wizard()
        self.assertEqual(self.env['gt.qbd.exception'].search_count(domain),2)

    def test_restore_and_diagnostics(self):
        self.export()
        job = self.doc.qbd_jobs
        binding = job.binding_id
        self.conn.action_restore()
        self.assertFalse(self.conn.enabled)
        self.assertFalse(self.conn._authorized_payment())
        self.assertEqual(job.binding_id,binding)
        with self.assertRaises(AccessError):
            self.as_user(self.conn,self.operator).action_diagnostics()
        summary = self.as_user(self.conn,self.manager).action_diagnostics()['params']['message']
        for secret in (self.conn.credential_digest,self.password,self.ticket,job.exact_request,self.conn.qbwc_username):
            self.assertNotIn(secret,summary)
        self.assertIn('restore',summary)
        self.conn.action_verify()
        self.connect()
        self.call('closeConnection')
        self.env.invalidate_all()
        self.conn.action_confirm()
        self.assertEqual(job.binding_id,binding)
        self.assertTrue(self.conn.enabled)
        self.assertFalse(self.conn._authorized_invoice())
        with self.assertRaises(ValidationError):
            self.conn.action_approve_invoices()
        issue = self.env['gt.qbd.exception'].search([('connection_id','=',self.conn.id),
                                                     ('exception_type','=','restore')])
        issue.write(dict(resolution_reason='Review',evidence_reference='Backup 1'))
        with self.assertRaises(ValidationError):
            issue.action_resolve()

    def test_dashboard(self):
        with self.assertRaises(AccessError):
            self.as_user(self.conn,self.outsider).dashboard()
        with self.assertRaises(ValidationError):
            self.as_user(self.conn,self.viewer).dashboard(self.b.id)
        self.assertFalse(self.as_user(self.conn,self.both).dashboard(self.b.id)['connection'])
        self.assertIn(('Expected','—'),self.conn.dashboard()['totals'][0]['values'])
        self.export()
        self.accountant(self.viewer)
        service = self.as_user(self.conn,self.viewer)
        d = service.dashboard(self.a.id,self.conn.id)
        self.assertEqual(d['cards'][0]['count'],1)
        for card in d['cards']:
            self.assertEqual(service.env[card['model']].search_count(card['domain']),card['count'])
        self.assertFalse(service.dashboard(start='2099-01-01')['cards'][0]['count'])
        self.assertFalse(self.as_user(self.conn,self.operator).dashboard()['cards'][0]['count'])

    def test_exception_currency(self):
        draft = self.make(post=False)
        draft.currency_id = self.env.ref('base.EUR')
        self.env['gt.qbd.exception']._raise_issue(self.conn, 'unsupported_currency', source=draft)
        issue = self.conn.dashboard(self.a.id, self.conn.id)['issues'][0]
        self.assertEqual(issue['currency'], 'EUR')
        self.assertEqual(issue['amount'], f'{draft.amount_total:,.2f}')

    def test_dashboard_browser(self):
        self.accountant(self.operator)
        draft = self.make(post=False)
        draft.name = 'LONGREF' + 'X' * 140
        self.env['gt.qbd.exception']._raise_issue(self.conn, 'unsupported_document', source=draft)
        action = self.env.ref('gt_quickbooks_desktop_exchange.dashboard')
        self.browser_js('/odoo/action-%s' % action.id, """
            (async () => {
                const wait = async selector => {
                    for (let i=0; i<200; i++) {
                        const el = document.querySelector(selector);
                        if (el) return el;
                        await new Promise(resolve => setTimeout(resolve,100));
                    }
                    throw Error(selector + ' ' + document.body.innerText.slice(0,600));
                };
                const page = await wait('.o_qbd_dashboard');
                if (page.querySelectorAll('.qbd_cards button').length !== 6) throw Error('KPI count');
                if (!page.textContent.includes('LONGREF'+'X'.repeat(140))) throw Error('reference');
                page.style.width = '360px';
                if (page.scrollWidth > page.clientWidth + 2) throw Error('overflow');
                page.querySelector('.qbd_cards button').click();
                await wait('.o_list_view');
                console.log('test successful');
            })().catch(error => console.error(error.message));
        """,login=self.operator.login,timeout=90)

    def test_distributor(self):
        self.a.name='Sample US Distributor'
        a = self.make(lines=[(1,10000,0)])
        b = self.make(lines=[(1,3888.89,0)])
        self.assertEqual((a.amount_tax,a.amount_total,b.amount_total),(800,10800,4200))
        self.export(a)
        self.export(b)
        payments = []
        for amount, docs, before, after in [
                (6000,[a],self.remote(10800,a),self.remote(4800,a)),
                (5000,[a,b],self.remote(4800,a)+self.remote(4200,b),self.remote(0,a)+self.remote(4000,b))]:
            p = self.pay(amount,docs)
            job, query = self.dispatch(p,before)
            body = self.acknowledge(job,query)
            self.assertEqual(self.receive(response(self.send(),body)),85)
            self.assertEqual(self.receive(response(self.send(),after)),90)
            self.cleanup(job)
            self.assertEqual(self.local(p).results[0]['status'],'already_exported')
            payments.append(job)
        self.assertEqual(sorted(payments[1].allocation_ids.mapped('amount')),[200,4800])
        self.assertEqual((a.amount_residual,b.amount_residual),(0,4000))
        self.assertEqual(self.wizard(a|b).eligible,0)
        jobs = (a|b).qbd_jobs | payments[0] | payments[1]
        run = self.request(jobs)
        for body in [self.remote(0,a),self.remote(4000,b),*map(self.receipt,payments)]:
            self.observe(body)
        self.assertEqual(run.state,'completed',run.controls)
        for value in ('15,000.00','11,000.00','4,000.00'):
            self.assertIn(value,run.controls)
        self.assertEqual(len(jobs.binding_id),4)
        self.assertEqual(len(jobs.attempt_ids),4)
        self.assertEqual([c['count'] for c in self.conn.dashboard()['cards']],[2,2,0,0,0,0])

    def test_volume(self):
        # Bulk-create actual posted moves. Time only the report and dashboard reads.
        moves = self.env['account.move'].create([dict(move_type='out_invoice',
            partner_id=self.partner_a.id,invoice_date=self.doc.date,invoice_payment_term_id=False,
            invoice_line_ids=[self._prepare_invoice_line(name='Fixture',product_id=self.product,
                              quantity=1,price_unit=100,tax_ids=self.tax)]) for _ in range(100)])
        moves.action_post()
        batch = self.env['gt.qbd.batch'].browse(self.wizard(moves).action_queue()['res_id'])
        self.env.invalidate_all()
        before = self.cr.sql_log_count
        start = time.monotonic()
        result = self.conn.dashboard()
        self.assertEqual(result['cards'][2]['count'],100)
        self.assertEqual(batch.expected_total,10800)
        self.assertEqual(batch.remaining_total,10800)
        queries = self.cr.sql_log_count-before
        _logger.info('P5 100 queued invoices, dashboard and batch %.3fs %d SQL', time.monotonic()-start,queries)
        self.assertLess(queries,150)

    def test_stale_and_mapping(self):
        self.export()
        j = self.doc.qbd_jobs
        run = self.request(j)
        self.pay()
        self.observe(self.remote(1080))
        self.assertEqual(run.line_ids.status,'stale')
        self.assertFalse(j._payment_identity())
        self.maps['item'].action_archive()
        doc = self.make()
        self.assertEqual(self.wizard(doc).eligible,0)
        issue = self.env['gt.qbd.exception'].search([('source_move_id','=',doc.id)])
        self.assertEqual(issue.exception_type,'missing_mapping')
        with self.assertRaises(ValidationError):
            issue.write(dict(responsible_user_id=self.other.id))

    def test_changed_receipt(self):
        self.export()
        p = self.pay()
        j,query = self.dispatch(p,self.remote(1080))
        body = self.acknowledge(j,query)
        self.receive(response(self.send(),body))
        self.receive(response(self.send(),self.remote(680)))
        self.cleanup(j)
        run = self.request(j)
        self.observe(body.replace('<TxnID>TX','<TxnID>OTHER'))
        line = run.line_ids
        self.assertEqual(line.status,'payment_allocation_difference')
        self.assertEqual(line.amount_delta,0)
        self.assertEqual(line.allocation_gross,800)
        self.assertEqual(j.verification,'mismatch')
        self.assertEqual(j.batch_id.verified_allocated,0)
        self.assertEqual(j.remote_txn,'P'+str(j.id))
        self.assertEqual(len(j.attempt_ids),1)


    def test_workbench_browser(self):
        self.a.name = 'Sample US Distributor'
        self.conn.name = 'US sales'
        self.accountant(self.manager)
        self.export()
        self.request(self.doc.qbd_jobs)
        self.observe(self.remote(1080))
        job, _query = self.dispatch(self.pay(),self.remote(1080))
        self.call('closeConnection')
        self.env.invalidate_all()
        self.assertEqual(job.state,'uncertain')
        # Re-establish current remote preferences after the interrupted dispatch.
        self.request(self.doc.qbd_jobs | job)
        self.observe(self.remote(680))
        self.assertEqual(job.state,'uncertain')
        self.conn.write(dict(configured_closing_date=self.doc.date))
        blocked = self.make()
        self.wizard(blocked)
        issue = self.env['gt.qbd.exception'].search([('source_move_id','=',blocked.id)])
        issue.write(dict(resolution_reason='Checked cutoff', evidence_reference='Review 11'))
        self.conn.write(dict(configured_closing_date=False))
        self.env.flush_all()
        self.conn._check_date(blocked.date)
        action = self.env.ref('gt_quickbooks_desktop_exchange.dashboard')
        self.browser_js('/odoo/action-%s' % action.id, """
            (async () => {
                const wait = async selector => {
                    for (let i=0; i<150; i++) {
                        const el = [...document.querySelectorAll(selector)].find(n => n.getClientRects().length);
                        if (el) return el;
                        await new Promise(resolve => setTimeout(resolve,100));
                    }
                    throw Error(selector + ' ' + document.body.innerText.slice(0,500));
                };
                const click = async s => (await wait(s)).click();
                const menu = async (section, item) => {
                    for (const name of [section,item]) {
                        await click('[data-menu-xmlid="gt_quickbooks_desktop_exchange.' + name + '"]');
                    }
                };
                await wait('.o_qbd_dashboard');
                await menu('issues','menu_action_33');
                await wait('td[name="exception_type"]');
                await menu('issues','recovery_cases_menu');
                await click('tr.o_data_row td[name="dispatched_at"]');
                await wait('button[name="action_open_note"]');
                await menu('issues','menu_period');
                await click('tr.o_data_row td[name="source_date"]');
                await click('button[name="action_resolve"]');
                await wait('.o_field_widget[name="resolution_reason"].o_readonly_modifier');
                await menu('reports','reconciliation_runs_menu');
                await click('tr.o_data_row td[name="started_at"]');
                await wait('.o_field_widget[name="controls"]');
                await wait('.o_field_widget[name="line_ids"] tr.o_data_row');
                await menu('reports','reconciliation_results_menu');
                await wait('td[name="balance_known"]');
                await menu('reports','exchange_summary_menu');
                await wait('td[name="payment_id"]');
                await menu('exchange','menu_action_31');
                await wait('td[name="remaining_total"]');
                await menu('reports','batch_report_menu');
                await wait('td[name="remaining_total"]');
                await menu('exchange','menu_action_29');
                await click('tr.o_data_row td[name="payment_id"]');
                await wait('.o_field_widget[name="allocation_ids"] td[name="amount"]');
                console.log('test successful');
            })().catch(error => console.error(error.message));
        """,login=self.manager.login,timeout=120)
        self.env.invalidate_all()
        self.assertEqual(issue.state,"resolved")


    def test_dashboard_filters_browser(self):
        self.a.name = 'Sample US Distributor'
        self.conn.name = 'US sales'
        self.accountant(self.manager)
        self.export()
        self.request(self.doc.qbd_jobs)
        self.observe(self.remote(1080))
        self.conn.action_disable_invoices()
        self.env['gt.qbd.connection'].create({'name':'ZZZ spare connection'})
        action = self.env.ref('gt_quickbooks_desktop_exchange.dashboard')
        self.browser_js('/odoo/action-%s' % action.id, """
            (async () => {
                async function count(value) {
                    for(let n=0;n<100;n++) {
                        const el=document.querySelector('.qbd_cards button strong');
                        if(el && el.textContent.trim() === value) return;
                        await new Promise(resolve=>setTimeout(resolve,100));
                    }
                    throw Error('Missing count '+value);
                }
                await count('1');
                const page=document.querySelector('.o_qbd_dashboard');
                if (!page.textContent.includes('Invoice writes locked') ||
                    !page.textContent.includes('Receipt writes locked')) throw Error('Write status');
                if(page.querySelectorAll('select').length!==2) throw Error('Missing selectors');
                const selector=page.querySelectorAll('select')[1];
                if(selector.options.length!==2) throw Error('Connection count');
                for(const [index,expected] of [[1,'0'],[0,'1']]) {
                    selector.selectedIndex=index;
                    selector.dispatchEvent(new Event('change',{bubbles:true}));
                    await count(expected);
                }
                const start=page.querySelector('input[type=date]');
                for(const [date,expected] of [['2099-01-01','0'],['','1']]) {
                    start.value=date;
                    start.dispatchEvent(new Event('change',{bubbles:true}));
                    page.querySelector('fieldset button').click();
                    await count(expected);
                }
                console.log('test successful');
            })().catch(error => console.error(error.message));
        """,login=self.manager.login,timeout=90)


    def test_setup_browser(self):
        self.a.name = 'Sample US Distributor'
        self.conn.name = 'US sales'
        self.accountant(self.manager)
        self.conn.action_disable_invoices()
        action = self.env.ref('gt_quickbooks_desktop_exchange.dashboard')
        self.browser_js('/odoo/action-%s' % action.id, """
            (async () => {
                async function wait(selector, text='') {
                    for (let i=0; i<150; i++) {
                        const el = [...document.querySelectorAll(selector)].find(n =>
                            n.getClientRects().length && n.textContent.includes(text));
                        if (el) return el;
                        await new Promise(resolve => setTimeout(resolve,100));
                    }
                    throw Error('Missing ' + selector + ' ' + text);
                }
                async function menu(section, item) {
                    for (const id of [section, item]) {
                        (await wait('[data-menu-xmlid="gt_quickbooks_desktop_exchange.'+id+'"]')).click();
                    }
                }
                await wait('.o_qbd_dashboard');
                await menu('config','menu_action_35');
                (await wait('td[name="health"]')).click();
                (await wait('button[name="action_setup"]')).click();
                await wait('.modal button[name="action_download"]');
                await wait('.modal [name="period_status"]');
                const r = await fetch('/gt_quickbooks_desktop_exchange/qbwc/%d/configuration.qwc');
                if (!r.ok || !r.headers.get('Content-Disposition')?.includes('attachment') ||
                    !(await r.text()).includes('<QBWCXML>')) throw Error('QWC download');
                (await wait('.modal footer button','Close')).click();
                (await wait('button[name="action_diagnostics"]')).click();
                const notice = await wait('.o_qbd_diagnostics .o_notification_content','Review before sharing');
                if (getComputedStyle(notice).display !== 'block' || !notice.textContent.includes('recent_codes'))
                    throw Error('Incomplete support diagnostics');
                (await wait('.o_qbd_diagnostics .o_notification_close')).click();
                await menu('reports','audit_history_menu');
                await wait('td[name="correlation"]');
                await menu('config','references_menu');
                await wait('td[name="remote_full_name"]');
                for (const [id, ref] of [[37,'Buyer'],[39,'Work'],[43,'State'],[45,'Check'],[41,'Sales']]) {
                    await menu('config','menu_action_'+id);
                    await wait('td[name="remote_record_id"]',ref);
                }
                console.log('test successful');
            })().catch(error => console.error(error.message));
        """ % self.conn.id, login=self.manager.login,timeout=120)

    def test_receipt_browser(self):
        self.a.name = 'Sample US Distributor'
        self.conn.name = 'US sales'
        self.partner_a.name = 'Sample customer'
        from unittest.mock import patch
        from ..models import payments
        self.accountant(self.operator)
        self.export()
        payment = self.pay()
        with patch.object(payments, 'DEVICE_VERIFIED', False):
            self.browser_js('/odoo/account.payment/%s' % payment.id, """
                (async () => {
                    async function wait(selector) {
                        for (let i=0; i<160; i++) {
                            const node = document.querySelector(selector);
                            if (node?.getClientRects().length) return node;
                            await new Promise(resolve => setTimeout(resolve,100));
                        }
                        throw Error(selector);
                    }
                    await wait('button[name="action_qbd_history"]');
                    (await wait('button[name="action_qbd_preflight"]')).click();
                    const text = (await wait('.modal [name="report"]')).innerText;
                    if (!text.includes('apply 400.00') || !text.includes('local open 680.00') ||
                        document.querySelector('.modal button[name="action_queue"]')?.getClientRects().length)
                        throw Error('Receipt preview or dispatch lock');
                    console.log('test successful');
                })().catch(error => console.error(error.message));
            """,login=self.operator.login,timeout=90)

    def test_queued_receipt_timing(self):
        self.export()
        p = self.pay(400)
        self.local(p).action_queue()
        # Rotate before authentication. No Add was sent. Prioritize a read.
        self.password = self.conn.action_rotate()['params']['message']
        self.assertEqual(p.qbd_jobs.state,'queued')
        self.assertFalse(p.qbd_jobs.attempt_ids)
        run = self.request(self.doc.qbd_jobs)
        with self.assertRaises(ValidationError):
            self.request(self.doc.qbd_jobs)
        self.observe(self.remote(1080))
        line = run.line_ids
        self.assertEqual(line.status,'synchronization_delay')
        self.assertEqual((line.local_residual,line.expected_balance,line.confirmed,line.pending,
                          line.explained,line.balance_delta),(680,1080,0,400,400,0))
        self.assertEqual(p.qbd_jobs.batch_id.verified_total,0)
        self.assertFalse(p.qbd_jobs.attempt_ids)

    def test_invoice_recovery_review(self):
        self.wizard().action_queue()
        self.connect()
        for _ in range(2):
            self.receive(response(self.send(),code='1'))
        request = self.send()
        body = self.remote(1080)
        j = self.doc.qbd_jobs
        ticket = self.ticket
        self.call('closeConnection')
        self.env.invalidate_all()
        case = j.case_ids
        self.assertEqual(case.state,'open')
        case.action_search()
        self.connect()
        with self.assertRaises(ValueError):
            self.conn._callback('receiveResponseXML',dict(ticket=ticket,hresult='',message='',
                response=response(request,body)),'fixture')
        result = response(self.send(),body)
        self.assertEqual(self.receive(result),100)
        self.assertEqual(self.receive(result),100)
        self.env.invalidate_all()
        self.assertEqual(case.state,'candidate_review')
        self.assertEqual(len(case.evidence_ids),1)
        case.evidence_ids.action_check()
        self.connect()
        self.assertEqual(self.receive(response(self.send(),body)),100)
        self.env.invalidate_all()
        candidate = j.evidence_ids.filtered(lambda r:r.stage=='Candidate')
        candidate._decide('External ID and register 42',link=True)
        self.assertEqual(j.state,'acknowledged')
        for issue in j.issue_ids:
            issue.write(dict(resolution_reason='Compared register',evidence_reference='42'))
            issue.action_resolve()
        self.assertEqual(case.state,'confirmed_executed')
        j.action_readback()
        self.connect()
        self.assertEqual(self.receive(response(self.send(),body)),90)
        self.cleanup(j)
        self.assertEqual(case.state,'resolved')
        self.assertEqual(j.exact_request,request)
        self.assertEqual(j.attempt_count,1)
        self.assertEqual(self.env['gt.qbd.binding'].search_count([('move_id','=',self.doc.id)]),1)


    def test_native_export_and_request(self):
        self.export()
        self.accountant(self.operator)
        for user in (self.other,self.operator,self.viewer):
            user.write(dict(group_ids=[Command.link(self.env.ref('base.group_allow_export').id)]))
        request = self.as_user(self.env['gt.qbd.reconcile'],self.operator).create(dict(
            connection_id=self.conn.id,date_from=self.doc.date,date_to=self.doc.date))
        run = self.env['gt.qbd.reconciliation.run'].browse(request.action_start()['res_id'])
        self.observe(self.remote(1080))
        self.assertEqual(run.state,'completed')
        for records, columns in [(run.line_ids,['observed','expected']), (run,['state']),
                                 (self.doc.qbd_jobs,['expected']), (self.doc.qbd_jobs.batch_id,['verified_total'])]:
            self.assertTrue(self.as_user(records,self.operator).export_data(columns)['datas'])
            for user in (self.other,self.viewer):
                with self.assertRaises(AccessError):
                    self.as_user(records,user).export_data(columns)
        with self.assertRaises(AccessError):
            self.as_user(self.doc.qbd_jobs,self.operator).export_data(['exact_request'])

    def test_uncertain_payment_baseline(self):
        self.export()
        j, _query = self.dispatch(self.pay(),self.remote(1080))
        self.call('closeConnection')
        self.env.invalidate_all()
        run = self.request(self.doc.qbd_jobs | j)
        self.observe(self.remote(680))
        invoice = run.line_ids.filtered('move_id')
        receipt = run.line_ids.filtered('payment_id')
        self.assertEqual(invoice.status,'insufficient_evidence')
        self.assertFalse(invoice.balance_known)
        self.assertEqual(invoice.confirmed,0)
        self.assertEqual(receipt.status,'uncertain_financial_outcome')
        self.assertFalse(receipt.amount_known)
        self.assertEqual(j.state,'uncertain')
        self.assertEqual(len(j.attempt_ids),1)
        self.assertEqual(run.state,'completed_with_exceptions')

    def test_cutover_read(self):
        self.wizard().action_queue()
        self.connect()
        body = self.remote(700)
        self.receive(response(self.send(),body))
        self.env.invalidate_all()
        j = self.doc.qbd_jobs
        j.evidence_ids.action_check()
        self.connect()
        self.receive(response(self.send(),body))
        self.env.invalidate_all()
        j.evidence_ids.filtered(lambda r:r.stage=='Candidate')._decide('Confirmed in legacy register',link=True)
        self.assertFalse(j.dispatched_at)
        run = self.request(j)
        self.observe(body)
        self.assertEqual(run.line_ids.status,'insufficient_evidence')
        self.assertEqual(run.line_ids.observed_balance,700)
        self.assertFalse(run.line_ids.balance_known)
        self.assertEqual(run.line_ids.confirmed,0)
        self.assertFalse(j.attempt_ids)


    def test_company_navigation_browser(self):
        self.accountant(self.manager)
        self.manager.write({'company_ids': [Command.link(self.b.id)]})
        self.export()
        self.pay()
        self.conn.action_disable_invoices()
        action = self.env.ref('gt_quickbooks_desktop_exchange.dashboard')
        self.browser_js('/odoo/action-%s' % action.id, """
            (async () => {
                async function wait(selector, text='') {
                    for (let i=0; i<150; i++) {
                        const el = [...document.querySelectorAll(selector)].find(e =>
                            e.getClientRects().length && e.textContent.includes(text));
                        if (el) return el;
                        await new Promise(resolve => setTimeout(resolve,100));
                    }
                    throw Error('Missing ' + selector + ' ' + text);
                }
                const select = await wait('.o_qbd_dashboard select','Isolated B');
                const original = select.value;
                const change = value => {
                    select.value = value;
                    select.dispatchEvent(new Event('change',{bubbles:true}));
                };
                change([...select.options].find(o => o.textContent.includes('Isolated B')).value);
                await wait('.o_qbd_dashboard .alert','No connection');
                if (document.querySelector('.qbd_cards')) throw Error('Unexpected foreign totals');
                change(original);
                await wait('.qbd_cards strong','1');
                for (const [name,title] of [['invoice_menu','Invoice exchange history'],['payment_menu','Receipt history']]) {
                    for (const item of ['exchange',name]) {
                        (await wait('[data-menu-xmlid="gt_quickbooks_desktop_exchange.'+item+'"]')).click();
                    }
                    await wait('.o_breadcrumb', name==='invoice_menu' ? 'Customer Invoices' : 'Customer Payments');
                    (await wait('tr.o_data_row td.o_data_cell')).click();
                    (await wait('button[name="action_qbd_history"]')).click();
                    await wait('.o_breadcrumb',title);
                }
                console.log('test successful');
            })().catch(error => console.error(error.message));
        """,login=self.manager.login, cookies={'cids': f'{self.a.id}-{self.b.id}'}, timeout=120)
