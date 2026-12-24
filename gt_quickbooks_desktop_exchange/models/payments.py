from collections import Counter

from odoo import api, fields, models
from odoo.exceptions import ValidationError

from . import invoices, preflight, receipts
from .foundation import require, PREFIX
from .discovery import now
from ..invoice_xml import decimal, money

DEVICE_VERIFIED = False
ERRORS = (ValueError, ArithmeticError, ValidationError)


def reason(exc):
    return str(exc) if isinstance(exc, ValidationError) else 'payment_amount_difference - Check USD precision.'


class Connection(models.Model):
    _inherit = 'gt.qbd.connection'

    receipt_manager_id = fields.Many2one('res.users', readonly=True)
    receipt_approval = fields.Datetime(readonly=True)
    payment_ready = fields.Boolean(compute='_payment_ready')

    def _authorized_payment(self):
        manager = self.sudo().receipt_manager_id
        return (self._authorized_invoice() and self.receipt_approval and self.receipt_approval >= self.approved_at
                and manager.active and self.company_id in manager.company_ids and manager.has_group(PREFIX+'manager'))

    def _payment_ready(self):
        for c in self:
            c.payment_ready = bool(DEVICE_VERIFIED and invoices.DEVICE_VERIFIED and c._authorized_payment())

    def action_approve_receipts(self):
        self._authorize()
        self._lock()
        require(self._authorized_invoice(), 'Refresh invoice authorization first.')
        self._update(dict(receipt_manager_id=self.env.uid, receipt_approval=now()))
        self._event('Approved posted receipts and cutover ' + str(self.exchange_start_date))

    def action_suspend_receipts(self):
        self._authorize()
        self._lock()
        self._update(dict(receipt_manager_id=False, receipt_approval=False))
        self._event('Suspended receipts')


class Payment(models.Model):
    _inherit = 'account.payment'

    qbd_jobs = fields.One2many('gt.qbd.job', 'payment_id', groups=PREFIX+'viewer')

    def action_qbd_history(self):
        self.check_access('read')
        return dict(type='ir.actions.act_window', name='Receipt history', res_model='gt.qbd.job',
                    view_mode='list,form', domain=[('payment_id','in',self.ids)])

    def action_qbd_preflight(self):
        self.check_access('read')
        require(self and len(self.company_id) == 1, 'Select receipts from one company.')
        c = self.env['gt.qbd.connection'].search([('company_id','=',self.company_id.id), ('enabled','=',True)])
        require(c, 'Enable the verified company connection.')
        c._authorize('operator')
        return self.env['gt.qbd.receipt'].create(dict(connection_id=c.id,
            payment_ids=[fields.Command.set(self.ids)])).action_validate()


class Receipt(models.TransientModel):
    _name = 'gt.qbd.receipt'
    _description = 'Customer receipt preflight'

    connection_id = fields.Many2one('gt.qbd.connection', required=True)
    payment_ids = fields.Many2many('account.payment', required=True)
    summary = fields.Text(readonly=True)
    report = fields.Text(readonly=True)
    results = fields.Json(readonly=True)
    ready = fields.Boolean(related='connection_id.payment_ready')

    def action_validate(self):
        return self._evaluate(False)

    def action_queue(self):
        return self._evaluate(True)

    def _evaluate(self, queue):
        self.ensure_one()
        self.check_access('write')
        c = self.connection_id
        c._authorize('operator')
        c._lock()
        payments = self.payment_ids.exists().sorted('id')
        payments.check_access('read')
        require(payments and payments.company_id == c.company_id, 'Select one authorized company.')
        require(len(payments) <= 500, 'Select up to 500 receipts per batch.')
        if queue:
            require(DEVICE_VERIFIED and invoices.DEVICE_VERIFIED and c._authorized_payment(),
                    'Live receipt export disabled pending Desktop qualification and approval.')
            payments.lock_for_update()
            payments.invalidate_recordset()
        maps = preflight.catalogue(c, payments)
        targets = payments.move_id.line_ids.matched_debit_ids.debit_move_id.move_id
        pending = Counter()
        balances = {}
        if targets:
            deps = targets.qbd_jobs.filtered(lambda j: j.connection_id == c)
            for app in self.env['gt.qbd.allocation'].sudo().search([
                    ('invoice_job_id','in',deps.ids), ('job_id.state','not in',['cancelled','failed','verified'])]):
                pending[app.invoice_job_id.id] += decimal(app.amount)
            for e in deps.sudo().evidence_ids.sorted('id'):
                if e.result == 'verified' and e.stage in ('Readback','Candidate'):
                    balances[e.job_id.id] = (e.details or {}).get('BalanceRemaining','?')
        unapplied = decimal(0)
        results, ready, report = [], [], []
        bound = self.env['gt.qbd.binding'].search([('connection_id','=',c.id),
            ('payment_id','in',payments.ids)]).payment_id
        for p in payments:
            job = p.qbd_jobs.filtered(lambda j: j.connection_id == c)
            if job or p in bound:
                status = 'already_exported' if p in bound else (
                    'uncertain' if job.state in ('in_flight','uncertain') else 'requires_review')
                if job and job.sudo()._diverged() and status != 'uncertain':
                    status = 'requires_review'
                detail = job.state if job else 'bound'
                code = status
            else:
                try:
                    data = receipts.inspect(c, p, maps)

                    code = status = 'eligible'
                    detail = ('Posted entry {move} · {TxnDate} · customer {CustomerRef} · AR {ARAccountRef} · '
                              '{PaymentMethodRef} → {DepositToAccountRef} · USD {TotalAmount} · '
                              'duplicate and balance checks pending').format(**data)
                    for row in data['allocations']:
                        inv = self.env['account.move'].browse(row['invoice'])
                        detail += ('\n    %s · %s · original %s · apply %s · local open %s' %
                                   (inv.name, row['txn'], row['original'], row['amount'], money(inv.amount_residual)))
                        detail += (' · last invoice query %s · pending %s' %
                                   (balances.get(row['dependency'],'?'), money(pending[row['dependency']])))
                    ready.append((p, data))
                except ERRORS as exc:
                    detail = reason(exc)
                    code = detail.split(' - ')[0] if ' - ' in detail else 'closed_payment_period'
                    if code == 'unallocated_payment':
                        unapplied += decimal(p.amount) - sum(decimal(a.amount) for a in
                            p._seek_for_lines()[1].matched_debit_ids)
                    status = 'waiting_for_invoice' if code in ('missing_invoice_binding','invoice_verification_failed') else 'blocked'
                    self.env['gt.qbd.exception']._preflight_issue(c,p,code)
            results.append(dict(payment=p.id, code=code, status=status, detail=detail))
            report.append(f'{p.display_name} · {status} · {detail}')
            c._event('Receipt preflight '+code, str(p.id))
        counts = Counter(r['status'] for r in results)
        total = money(sum(decimal(d['TotalAmount']) for _,d in ready))
        summary = (f'{len(payments)} selected · {len(ready)} eligible · USD {total} fully allocated · unsupported unapplied {money(unapplied)}\n' +
                   ' · '.join(f'{counts[s]} {s.replace("_"," ")}' for s in
                               ('waiting_for_invoice','blocked','already_exported','uncertain','requires_review')))
        self.write(dict(summary=summary, report='\n'.join(report), results=results))
        if not queue or not ready:
            return dict(type='ir.actions.act_window', res_model=self._name, res_id=self.id,
                        target='new', view_mode='form', name='QuickBooks receipt preflight')
        scope = dict(company_id=c.company_id.id, connection_id=c.id)
        batch = self.env['gt.qbd.batch'].sudo()._insert(dict(scope, selected_count=len(payments),
            excluded_count=len(payments)-len(ready), requested_by=self.env.uid, document_type='customer_payment',
            waiting_count=counts['waiting_for_invoice'], selection_summary=summary)).with_env(self.env)
        for p, data in ready:
            job = self.env['gt.qbd.job']._enqueue(c, p, batch,
                mappings=self.env['gt.qbd.mapping'].browse(list(map(int, data['mappings']))))
            job.sudo()._update(dict(snapshot_payload=data, snapshot_hash=preflight.checksum(data),
                source_fingerprint=data['source'], financial=True, expected=float(data['TotalAmount']),
                recovery=job.job_uuid.replace('-', '')[:23]))
            self.env['gt.qbd.allocation'].sudo()._insert([dict(scope, job_id=job.id,
                invoice_job_id=r['dependency'], amount=float(r['amount']), txn=r['txn'],
                original=float(r['original']), matches=r['matches']) for r in data['allocations']])
            c._event('Payment queued', job.job_uuid, job.snapshot_hash)
        batch.job_ids.sorted('id')[0]._schedule('Reference')
        return dict(type='ir.actions.act_window', res_model=batch._name, res_id=batch.id, view_mode='form')


class Batch(models.Model):
    _inherit = 'gt.qbd.batch'

    selection_summary = fields.Text(readonly=True)
    expected_allocated = fields.Monetary(compute='_applied_totals')
    verified_allocated = fields.Monetary(compute='_applied_totals')
    waiting_count = fields.Integer(readonly=True)

    @api.depends('job_ids.allocation_ids.amount', 'job_ids.state', 'job_ids.divergent',
                 'job_ids.issue_ids.state', 'job_ids.verification')
    def _applied_totals(self):
        for batch in self:
            rows = batch.job_ids.allocation_ids
            batch.expected_allocated = float(sum(decimal(r.amount) for r in rows))
            batch.verified_allocated = float(sum(decimal(r.amount) for r in rows
                if r.job_id.state == r.job_id.verification == 'verified' and not r.job_id.divergent
                and not any(i.state != 'resolved' for i in r.job_id.issue_ids)))


class Allocation(models.Model):
    _name = 'gt.qbd.allocation'
    _description = 'Frozen invoice application'
    _inherit = 'gt.qbd.scoped'

    job_id = fields.Many2one('gt.qbd.job', required=True, check_company=True, ondelete='restrict', index=True)
    invoice_job_id = fields.Many2one('gt.qbd.job', required=True, check_company=True, ondelete='restrict', index=True)
    invoice_id = fields.Many2one(related='invoice_job_id.move_id')
    txn = fields.Char(required=True)
    matches = fields.Json(groups=PREFIX+'manager')
    currency_id = fields.Many2one(related='company_id.currency_id')
    original = fields.Monetary()
    amount = fields.Monetary(required=True)
    residual = fields.Monetary(related='invoice_id.amount_residual', compute_sudo=False)
    applied = fields.Monetary(compute='_comparison')
    delta = fields.Monetary(compute='_comparison')
    balance = fields.Char(compute='_comparison')
    _unique = models.Constraint('UNIQUE(job_id, txn)')
    _target = models.Constraint('UNIQUE(job_id, invoice_job_id)')
    _positive = models.Constraint('CHECK(amount > 0)')

    @api.constrains('job_id','invoice_job_id','txn','connection_id','amount','matches')
    def _check_application(self):
        for row in self:
            payment, invoice = row.job_id, row.invoice_job_id
            require(payment.connection_id == invoice.connection_id == row.connection_id
                    and payment.payment_id and invoice.move_id and invoice.binding_id
                    and invoice.binding_id.remote_txn_id == row.txn,
                    'Payment and invoice must belong to this file.')
            allocations = payment.sudo().snapshot_payload['allocations']
            require(any(a['dependency'] == invoice.id and a['txn'] == row.txn
                        and a['binding'] == invoice.binding_id.id and a['matches'] == row.sudo().matches
                        and a['amount'] == money(row.amount) for a in allocations),
                    'Application differs from its frozen receipt.')

    def _comparison(self):
        for row in self:
            evidence = row.job_id.sudo().evidence_ids
            latest = evidence.filtered(lambda e: e.stage in ('Readback','Candidate','Add'))[:1]
            amounts = (latest.details or {}).get('allocations', {}) if latest and row.job_id.binding_id else {}
            balance = evidence.filtered(lambda e: e.stage in ('Before','After') and e.txn == row.txn)[:1]
            row.balance = (balance.details or {}).get('BalanceRemaining','Pending')
            row.applied = float(amounts.get(row.txn, 0))
            row.delta = row.applied - row.amount if amounts else 0
