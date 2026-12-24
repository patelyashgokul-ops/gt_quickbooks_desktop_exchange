
from odoo import api, fields, models
from odoo.exceptions import ValidationError

from . import preflight
from .foundation import PREFIX, require, choices
from .discovery import now
from ..invoice_xml import decimal

# Release interlock. Only the test suite replaces this in memory.
DEVICE_VERIFIED = False


class Connection(models.Model):
    _inherit = 'gt.qbd.connection'

    approved_by = fields.Many2one('res.users', readonly=True)
    approved_at = fields.Datetime(readonly=True)
    invoice_ready = fields.Boolean(compute='_readiness')
    discovery_ready = fields.Boolean(compute='_readiness')

    def _readiness(self):
        for c in self:
            c.discovery_ready = bool(c.enabled and c.sudo().credential_digest)
            c.invoice_ready = bool(DEVICE_VERIFIED and c._authorized_invoice())

    def _authorized_invoice(self):
        return (not self.hold_reason and self.enabled and self.active and self.verified_company_identity and self.exchange_start_date
                and self.approved_at and self.approved_by.active and self.sudo().credential_digest
                and self.company_id in self.sudo().approved_by.company_ids
                and self.sudo().approved_by.has_group(PREFIX+'manager')
                and self.remote_home_currency == 'USD' and self.negotiated_qbxml_version == '13.0'
                and self.remote_product_version == '24.0' and self.remote_product_name == 'Enterprise'
                and self._fresh(self.last_verified_at) and self._fresh(self.last_refresh)
                and self._fresh(self.closing_date_verified_at))

    def action_approve_invoices(self):
        self._authorize()
        self._lock()
        require(not self.hold_reason and self.exchange_start_date and self.responsible_user_id and self.enabled
                and self.run_id.state == 'completed' and self._fresh(self.last_refresh)
                and self._fresh(self.closing_date_verified_at) and self._fresh(self.last_verified_at)
                and self.negotiated_qbxml_version == '13.0', 'Set start, owner and refresh US masters.')
        self._update(dict(approved_at=now(), approved_by=self.env.uid))
        self._event('Approved invoice access and cutover '+str(self.exchange_start_date))

    def action_disable_invoices(self):
        self._authorize()
        self._lock()
        self._update(dict(approved_at=False, approved_by=False, receipt_approval=False, receipt_manager_id=False))
        self._event('Suspended invoice writes')

    def _before_edit(self, vals):
        super()._before_edit(vals)
        if vals.keys() & {'exchange_start_date','responsible_user_id','expected_name','expected_company_file'}:
            self._update(dict(approved_at=False, approved_by=False, receipt_approval=False, receipt_manager_id=False))

    def _interrupt(self, reason, request_key=None):
        job = self.sudo().run_id.invoice_job_id
        if job and (self.run_id.state == 'running' or (self.run_id.state=='queued' and self.run_id.sudo().reconciliation_line_id)):
            if self.run_id.sudo().reconciliation_line_id:
                self.run_id.sudo().reconciliation_line_id._retry()
            else:
                job._interrupted()
        super()._interrupt(reason, request_key)

    @api.model
    def _expire_financial(self):
        # Indexed bounded rotation also covers line-only changes after dispatch.
        jobs = self.env['gt.qbd.job'].sudo().search([('financial','=',True), ('divergent','=',False),
            ('state','in',['in_flight','acknowledged','verified','uncertain'])],
            order='checked_at asc nulls first, id', limit=100)
        for job in jobs:
            job._diverged()
        if jobs:
            jobs._update(dict(checked_at=now()))
        for job in self.env['gt.qbd.job'].sudo().search([('financial','=',True),('state','=','in_flight')],
                                                       order='dispatched_at,id', limit=100):
            c = job.connection_id
            c._lock()
            job._lock()
            if job.state == 'in_flight' and (c.run_id.invoice_job_id != job or
                    c.run_id.state != 'running' or not c._live()):
                job._interrupted()
                c._event('Abandoned financial dispatch',job.job_uuid)
        for job in self.env['gt.qbd.job'].sudo().search([('financial','=',True),('state','=','uncertain'),
                ('case_ids','=',False)], limit=100):
            job._open_case()
        for c in self.sudo().search([('run_id.state','=','running')], order='last_callback, id', limit=100):
            c._lock()
            if c.run_id.state == 'running' and not c._live():
                c._interrupt('Session expired')


class Run(models.Model):
    _inherit = 'gt.qbd.run'

    invoice_job_id = fields.Many2one('gt.qbd.job', check_company=True, ondelete='restrict')
    purpose = fields.Char()
    candidate_txn = fields.Char()


class Move(models.Model):
    _inherit = 'account.move'

    qbd_jobs = fields.One2many('gt.qbd.job', 'move_id', groups=PREFIX+'viewer')

    def action_qbd_history(self):
        self.check_access('read')
        return dict(type='ir.actions.act_window', name='Invoice exchange history',
                    res_model='gt.qbd.job', view_mode='list,form', domain=[('move_id','in',self.ids)])

    def action_qbd_preflight(self):
        self.check_access('read')
        require(self and len(self.company_id)==1, 'Select invoices from one company.')
        c = self.env['gt.qbd.connection'].search([('company_id','=',self.company_id.id),('enabled','=',True)])
        require(c, 'Activate a verified connection first.')
        c._authorize('operator')
        wizard = self.env['gt.qbd.preflight'].create(dict(connection_id=c.id,
            move_ids=[fields.Command.set(self.ids)]))
        return wizard.action_validate()


class Preflight(models.TransientModel):
    _name = 'gt.qbd.preflight'
    _description = 'QuickBooks invoice preflight'

    connection_id = fields.Many2one('gt.qbd.connection', required=True)
    move_ids = fields.Many2many('account.move', required=True)
    report = fields.Text(readonly=True)
    summary = fields.Char(readonly=True)
    eligible = fields.Integer(readonly=True)
    results = fields.Json(readonly=True)
    can_dispatch = fields.Boolean(compute='_can_dispatch')

    def _can_dispatch(self):
        for wizard in self:
            wizard.can_dispatch = bool(DEVICE_VERIFIED and wizard.connection_id.invoice_ready)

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
        moves = self.move_ids.exists().sorted('id')
        moves.check_access('read')
        require(moves and moves.company_id == c.company_id, 'Select one authorized company.')
        if queue:
            require(DEVICE_VERIFIED, 'Live invoice dispatch disabled pending Desktop qualification.')
            moves.lock_for_update()
            moves.invalidate_recordset()
        maps = preflight.catalogue(c,moves)
        jobs = {j.move_id.id:j for j in self.env['gt.qbd.job'].search([
            ('connection_id','=',c.id), ('move_id','in',moves.ids)])}
        bound = self.env['gt.qbd.binding'].search([('connection_id','=',c.id),
            ('move_id','in',moves.ids)]).move_id
        ready, report, results = [], [], []
        counts = dict(blocked=0, already_exported=0, uncertain=0, requires_review=0)
        for move in moves:
            job = jobs.get(move.id)
            if job or move in bound:
                status = 'already_exported' if move in bound else (
                    'uncertain' if job.state in ('uncertain','in_flight') else 'requires_review')
                reason = job.state if job else 'bound'
                if job and job.sudo()._diverged() and status != 'uncertain':
                    status = 'requires_review'
                    reason = 'Source invoice changed. Review the original operation before proceeding.'
            else:
                try:
                    data = preflight.inspect(c, move, maps)
                    ready.append((move, data))
                    status = 'eligible'
                    reason = ('remote checks pending · {TxnDate} to {DueDate} · customer {CustomerRef} · '
                              'AR {ARAccountRef} · taxable {taxable} · exempt {exempt} · tax {SalesTaxTotal} · '
                              'USD {original}').format(**data)
                    reason += ''.join('\n    {ItemRef} → {income} · {Quantity} × {Rate} · {SalesTaxCodeRef}'
                                      .format(**line) for line in data['lines'])
                except (ValueError, ArithmeticError, ValidationError) as exc:
                    status = 'blocked'
                    reason = str(exc) if isinstance(exc, ValidationError) else 'PRECISION - Invalid amount.'
            if status != 'eligible':
                counts[status] += 1
            code = status.upper()
            if status == 'blocked':
                code = reason.split(' - ',1)[0] if ' - ' in reason else 'PERIOD'
                self.env['gt.qbd.exception']._preflight_issue(c,move,code)
            results.append(dict(move=move.id,status=status,code=code,detail=reason))
            report.append(f'{move.display_name} · {status} · {reason}')
            c._event('Preflight '+status+' '+code, str(move.id))
        totals = [sum(decimal(d[k]) for _,d in ready) for k in ('Subtotal','SalesTaxTotal','original')]
        self.write(dict(report='\n'.join(report), eligible=len(ready), results=results,
            summary=(f'{len(moves)} selected · {len(ready)} eligible · {counts["blocked"]} blocked · '
                     f'{counts["already_exported"]} exported · {counts["uncertain"]} uncertain · '
                     f'{counts["requires_review"]} review · USD {totals[0]} + {totals[1]} = {totals[2]}')))
        if not queue or not ready:
            return dict(type='ir.actions.act_window', res_model=self._name, res_id=self.id,
                        target='new', view_mode='form', name='QuickBooks preflight')
        batch = self.env['gt.qbd.batch'].sudo()._insert(dict(company_id=c.company_id.id, connection_id=c.id,
            selected_count=len(moves), excluded_count=len(moves)-len(ready),
            requested_by=self.env.uid, document_type='customer_invoice')).with_env(self.env)
        for move, data in ready:
            job = self.env['gt.qbd.job']._enqueue(c, move, batch,
                mappings=self.env['gt.qbd.mapping'].browse(list(map(int, data['mappings']))))
            job.sudo()._update(dict(snapshot_payload=data, snapshot_hash=preflight.checksum(data),
                source_fingerprint=data['source'], financial=True, expected=float(data['original']),
                untaxed=float(data['Subtotal']), tax=float(data['SalesTaxTotal']),
                recovery=job.job_uuid.replace('-', '')[:23]))
            c._event('Invoice queued', job.job_uuid, job.snapshot_hash)
        batch.job_ids.sorted('id')[0]._schedule('Reference')
        return dict(type='ir.actions.act_window', res_model=batch._name, res_id=batch.id, view_mode='form')


class InvoiceJob(models.Model):
    _inherit = 'gt.qbd.job'

    financial = fields.Boolean(index=True)
    recovery = fields.Char()
    _recovery_unique = models.Constraint('UNIQUE(recovery)')
    cleanup = fields.Selection(choices('pending cleared review'))
    exact_request = fields.Text(groups='.', exportable=False)
    dispatch_session_id = fields.Many2one('gt.qbd.session', groups='.', ondelete='restrict')
    currency_id = fields.Many2one(related='company_id.currency_id')
    expected = fields.Monetary()
    untaxed = fields.Monetary()
    tax = fields.Monetary()
    accepted_total = fields.Monetary()
    actual = fields.Monetary()
    difference = fields.Monetary()
    verification = fields.Selection(choices('pending verified mismatch unavailable remote_missing requires_review'))
    evidence_ids = fields.One2many('gt.qbd.readback','job_id')
    checked_at = fields.Datetime(index=True)
    divergent = fields.Boolean(default=False)
    remote_txn = fields.Char(related='binding_id.remote_txn_id')

    def _schedule(self, purpose, txn=None):
        self._authorize('operator')
        source = self.move_id or self.payment_id
        source.check_access('read')
        c = self.connection_id
        c._lock()
        self._lock()
        require(self.financial and self.company_id == c.company_id and source.company_id == c.company_id,
                'Invalid financial job.')
        if purpose in ('Search','Candidate') and self.sudo().case_ids:
            case = self.sudo().case_ids
            case._update(dict(investigation_count=case.investigation_count+1, last_investigation_at=now()))
            c._event('Investigation '+purpose, self.job_uuid)
        c._queue('invoices')
        c.run_id.sudo()._update(dict(invoice_job_id=self.id, purpose=purpose, candidate_txn=txn))

    def action_readback(self):
        self.ensure_one()
        require(self.binding_id, 'Missing invoice binding.')
        self._schedule('Readback')

    def action_scan(self):
        self.ensure_one()
        require(self.state in ('uncertain','blocked'), 'Review only blocked or uncertain invoices.')
        self._schedule('Search')

    def action_revalidate(self):
        """Resume only a proven undispatched and unchanged operation."""
        self._authorize('operator')
        self.connection_id._lock()
        self._lock()
        if self.payment_id:
            return self._resume_receipt()
        self.move_id.check_access('read')
        self.move_id.lock_for_update()
        self.move_id.invalidate_recordset()
        job = self.sudo()
        require(DEVICE_VERIFIED and job.financial and job.state == 'blocked'
                and not (job.exact_request or job.attempt_ids or job.dispatched_at or job.binding_id
                         or job.divergent or job.dispatch_session_id or job.cleanup),
                'Only unchanged, never-dispatched invoices may be reconsidered.')
        require(not job.env['gt.qbd.exception'].search_count(
                    [('job_id','=',job.id),('state','!=','resolved')])
                and not job.evidence_ids.filtered(lambda r:r.txn and r.decision!='unrelated'),
                'Resolve open issues and investigate every candidate first.')
        current = preflight.inspect(self.connection_id, self.move_id,
                                    preflight.catalogue(self.connection_id,self.move_id))
        require(current == job.snapshot_payload and preflight.checksum(current)==job.snapshot_hash,
                'The frozen invoice or mapping changed. Keep this operation blocked for investigation.')
        job._transition('draft')
        job._transition('queued')
        self._schedule('Reference')
        self.connection_id._event('Repeated preflight for unsent invoice',job.job_uuid,job.snapshot_hash)

    def _issue(self, kind):
        issues = self.env['gt.qbd.exception'].sudo()
        return issues._raise_issue(self.connection_id, kind, self)

    def _diverged(self):
        if self.financial and not self.divergent and preflight.source(self.move_id) != self.source_fingerprint:
            self._update(dict(divergent=True))
            self._issue('source_changed')
        return self.divergent

    def _payment_identity(self):
        self.ensure_one()
        self.move_id.check_access('read')
        job = self.sudo()
        c = job.connection_id
        if (job.move_id and job.financial and job.binding_id and job.state == job.verification == 'verified'
                and job.binding_id.verification_state == 'verified' and c.enabled and c._fresh(c.last_verified_at)
                and c.verified_company_identity == job.snapshot_payload['file'] and not job._diverged()
                and c._fresh(job.binding_id.last_verified_at)
                and job.binding_id.source_fingerprint == job.source_fingerprint
                and preflight.checksum(job.snapshot_payload) == job.snapshot_hash
                and job.cleanup != 'review'
                and all(m.state == 'approved' and m.connection_id == c for m in job.mapping_ids) and not job.env['gt.qbd.exception'].search_count(
                    [('job_id','=',job.id), ('state','!=','resolved')])):
            frozen = job.snapshot_payload['mappings']
            if len(frozen) != len(job.mapping_ids) or any(
                frozen.get(str(m.id), [])[2:] != [m.remote_record_id.remote_list_id,
                    m.remote_record_id.remote_edit_sequence, m.remote_record_id.details]
                or not m.remote_record_id.remote_active or not c._fresh(m.remote_record_id.last_verified_at)
                for m in job.mapping_ids):
                return False
            references = {m.mapping_type:m.remote_record_id for m in job.mapping_ids
                          if m.state=='approved' and m.connection_id==c}
            for kind,tag in [('customer','CustomerRef'),('receivable_account','ARAccountRef')]:
                ref = references.get(kind)
                if not (ref and ref.remote_active and ref.remote_list_id==job.snapshot_payload[tag]
                        and c._fresh(ref.last_verified_at)):
                    return False
            return job.binding_id.remote_txn_id
        return False


class Batch(models.Model):
    _inherit = 'gt.qbd.batch'

    remaining_total = fields.Monetary(compute='_controls')
    control = fields.Text(compute='_controls')
    selected_count = fields.Integer()
    excluded_count = fields.Integer()
    expected_untaxed = fields.Monetary(compute='_controls')
    expected_tax = fields.Monetary(compute='_controls')
    expected_total = fields.Monetary(compute='_controls')
    acknowledged_total = fields.Monetary(compute='_controls')
    verified_total = fields.Monetary(compute='_controls')
    total_difference = fields.Monetary(compute='_controls')
    sent_count = fields.Integer(compute='_controls')
    accepted_count = fields.Integer(compute='_controls')
    cancelled_count = fields.Integer(compute='_controls')
    queued_count = fields.Integer(compute='_controls')

    @api.depends('job_ids.state','job_ids.verification','job_ids.actual','job_ids.expected',
                 'job_ids.untaxed','job_ids.tax','job_ids.accepted_total','job_ids.difference',
                 'job_ids.issue_ids.state','job_ids.binding_id','job_ids.dispatched_at','job_ids.financial','job_ids.divergent')
    def _controls(self):
        for batch in self:
            jobs = batch.job_ids.filtered('financial')
            accepted = jobs.filtered('binding_id')
            verified = accepted.filtered(lambda j: j.state == j.verification == 'verified' and not j.divergent
                and not any(i.state != 'resolved' for i in j.issue_ids))
            batch.queued_count = len(jobs.filtered(lambda j:j.state=='queued'))
            batch.sent_count = len(jobs.filtered('dispatched_at'))
            batch.accepted_count = len(accepted)
            batch.cancelled_count = len(jobs.filtered(lambda j:j.state=='cancelled'))
            for field, subset, key in (
                ('expected_untaxed',jobs,'untaxed'), ('expected_tax',jobs,'tax'),
                ('expected_total',jobs,'expected'), ('acknowledged_total',accepted,'accepted_total'),
                ('verified_total',verified,'actual'), ('total_difference',jobs,'difference')):
                batch[field] = float(sum(decimal(value) for value in subset.mapped(key)))
            batch.remaining_total = batch.expected_total - batch.verified_total
            batch.control = ('USD · queued %d · sent %d · acknowledged %d · verified %d · cancelled %d\n'
                             'Untaxed %.2f + tax %.2f = %.2f\nAcknowledged %.2f · verified %.2f · delta %.2f') % (
                batch.queued_count, batch.sent_count, batch.accepted_count, len(verified), batch.cancelled_count,
                batch.expected_untaxed, batch.expected_tax, batch.expected_total,
                batch.acknowledged_total, batch.verified_total, batch.total_difference)

