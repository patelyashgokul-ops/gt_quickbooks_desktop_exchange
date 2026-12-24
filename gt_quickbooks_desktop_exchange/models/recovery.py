"""Recovery never schedules a financial write."""
import json
import re

from odoo import api, fields, models, release

from .foundation import choices, digest, require
from .discovery import now


def classify(code, cleanup=False):
    if cleanup and code == '600':
        return 'cleanup_missing'
    return {'0': 'set_ok', '9001': 'checksum_conflict', '9002': 'response_missing',
            '9004': 'invalid_identifier', '9005': 'storage_failure'}.get(code, 'unknown')


class Attempt(models.Model):
    _inherit = 'gt.qbd.attempt'

    set_status = fields.Char()
    transaction_status = fields.Char()
    status_class = fields.Char()

    def _finish(self, result, response='', txn_id=None, *, proven_unsent=False):
        require(not (self.job_id.financial and proven_unsent), 'Financial replay is disabled.')
        super()._finish(result, response, txn_id, proven_unsent=proven_unsent)
        if self.job_id.financial and self.job_id.state == 'uncertain':
            self.job_id._open_case()


class Session(models.Model):
    _inherit = 'gt.qbd.session'

    def _set_error(self, msg, data):
        run = self.run_id
        job = run.invoice_job_id
        if not job or run.state != 'running' or not self.request_key:
            return False
        cleanup = run.current_query == 'Cleanup'
        if not cleanup and run.current_query != 'Add':
            return False
        code = msg.get('messageSetStatusCode', '')
        if code == '0' or (len(msg) and msg[0].get('requestID') != self.request_key):
            return False
        category = classify(code, cleanup)
        code = code if re.fullmatch('[0-9]{1,6}', code) else 'unknown'
        self.connection_id._event('SDK '+category+' '+code, self.request_key, digest(data))
        if not cleanup:
            attempt = job.attempt_ids
            if attempt.request_identifier == self.request_key and attempt.result == 'started':
                attempt._update(dict(set_status=code, status_class=category, response_hash=digest(data)))
        if category == 'storage_failure':
            self.connection_id._hold('storage_failure')
        self._fail('SDK '+category)
        return True


class Job(models.Model):
    _inherit = 'gt.qbd.job'

    case_ids = fields.One2many('gt.qbd.recovery.case', 'job_id')
    accounting_date = fields.Date(compute='_document_info', store=True, index=True)
    customer_id = fields.Many2one('res.partner', compute='_document_info', store=True)

    @api.depends('move_id.date', 'payment_id.date', 'move_id.partner_id', 'payment_id.partner_id')
    def _document_info(self):
        for j in self:
            doc = j.move_id or j.payment_id
            j.accounting_date = doc.date
            j.customer_id = doc.partner_id

    def _open_case(self):
        self._lock()
        require(self.financial and self.state == 'uncertain', 'Expected an uncertain dispatch.')
        if not self.case_ids:
            self.env['gt.qbd.recovery.case']._insert(dict(company_id=self.company_id.id,
                connection_id=self.connection_id.id, job_id=self.id, attempt_id=self.attempt_ids[:1].id,
                responsible_user_id=self.connection_id.responsible_user_id.id))
            self.connection_id._event('Opened recovery case', self.job_uuid, self.snapshot_hash)
        return self.case_ids


class Case(models.Model):
    _name = 'gt.qbd.recovery.case'
    _description = 'Financial recovery investigation'
    _inherit = 'gt.qbd.scoped'
    _rec_name = 'operation'
    _order = 'id desc'
    _one = models.Constraint('UNIQUE(job_id)')

    job_id = fields.Many2one('gt.qbd.job', required=True, check_company=True, ondelete='restrict')
    attempt_id = fields.Many2one('gt.qbd.attempt', check_company=True, ondelete='restrict')
    operation = fields.Char(related='job_id.job_uuid')
    recovery = fields.Char(related='job_id.recovery')
    dispatched_at = fields.Datetime(related='job_id.dispatched_at')
    request_hash = fields.Char(related='attempt_id.request_hash')
    set_status = fields.Char(related='attempt_id.set_status')
    status_class = fields.Char(related='attempt_id.status_class')
    transaction_status = fields.Char(related='attempt_id.transaction_status')
    move_id = fields.Many2one(related='job_id.move_id')
    payment_id = fields.Many2one(related='job_id.payment_id')
    amount = fields.Monetary(related='job_id.expected')
    currency_id = fields.Many2one(related='company_id.currency_id')
    remote_txn = fields.Char(related='job_id.remote_txn')
    health = fields.Char(related='connection_id.health')
    interruption = fields.Char(related='job_id.dispatch_session_id.run_id.error', compute_sudo=True)
    request_id = fields.Char(related='attempt_id.request_identifier')
    responsible_user_id = fields.Many2one('res.users', check_company=True)
    evidence_ids = fields.One2many(related='job_id.evidence_ids', compute_sudo=False)
    investigation_count = fields.Integer()
    last_investigation_at = fields.Datetime()
    notes = fields.Text()
    state = fields.Selection(choices('open awaiting_connector candidate_review unresolved confirmed_executed financially_mismatched resolved'),
                             compute='_state', store=True, index=True)

    @api.depends('job_id.state','job_id.verification','connection_id.run_id.state',
                 'connection_id.run_id.invoice_job_id','job_id.evidence_ids.decision','investigation_count')
    def _state(self):
        for case in self:
            j, run = case.job_id, case.connection_id.run_id
            case.state = ('financially_mismatched' if j.verification == 'mismatch' else
                          'resolved' if j.state == 'verified' else
                          'confirmed_executed' if j.binding_id else
                          'awaiting_connector' if run.invoice_job_id == j and run.state in ('running','queued') else
                          'candidate_review' if any(e.txn and not e.decision for e in j.evidence_ids) else
                          'unresolved' if case.investigation_count else 'open')

    def action_search(self):
        self._authorize()
        self.job_id.action_scan()

    def action_note(self, note):
        self._authorize()
        self._lock()
        require(isinstance(note, str) and 1 <= len(note.strip()) <= 500, 'Enter a short investigation note.')
        self.sudo()._update(dict(notes=(self.notes or '') + f'\n{now()} · {self.env.user.name} · {note}'))
        self.connection_id._event('Recovery note', self.operation, digest(note))


class Connection(models.Model):
    _inherit = 'gt.qbd.connection'

    hold_reason = fields.Selection(choices('restore storage_failure'))
    hold_since = fields.Datetime()
    last_reconciliation = fields.Datetime()
    last_invoice_check = fields.Datetime()
    last_payment_check = fields.Datetime()

    def _hold(self, reason):
        require(not self.hold_reason or self.hold_reason==reason, 'Investigate the existing financial hold.')
        self._update(dict(hold_reason=reason, hold_since=now(), approved_at=False, approved_by=False,
                          receipt_approval=False, receipt_manager_id=False, last_refresh=False))
        self.env['gt.qbd.exception']._raise_issue(self, reason)
        self._event('Writes suspended '+reason)

    def action_restore(self):
        self._authorize()
        self.action_suspend()
        self._hold('restore')

    def action_diagnostics(self):
        self._authorize()
        self.ensure_one()
        def counts(model, key):
            return dict(self.env['gt.qbd.'+model]._read_group(
                [('connection_id','=',self.id)], [key], ['__count']))
        summary = dict(odoo=release.version, addon=self.env['ir.module.module'].sudo().search(
            [('name','=','gt_quickbooks_desktop_exchange')], limit=1).latest_version,
            state=self.state, hold=self.hold_reason, enrolled=bool(self.verified_company_identity),
            product='US Enterprise 24.0' if self.remote_product_version=='24.0' else 'unverified',
            qbxml=self.negotiated_qbxml_version if self.negotiated_qbxml_version in ('8.0','13.0') else None,
            callback=self.last_callback, period=self.period_status, jobs=counts('job','state'),
            cases=counts('recovery.case','state'), mappings=counts('mapping','state'),
            recent_codes=self.env['gt.qbd.exception'].search([('connection_id','=',self.id)],
                order='id desc',limit=10).mapped('exception_type'),
            limits='QBWC 2.x target only. Live writes, SDK status checks and replay disabled.')
        return dict(type='ir.actions.client', tag='display_notification', params=dict(
            title='Review before sharing · authorized records only', sticky=True, type='info',
            className='o_qbd_diagnostics', message=json.dumps(summary, default=str, sort_keys=True)))


class Note(models.TransientModel):
    _name = 'gt.qbd.case.note'
    _description = 'Record investigation evidence'

    case_id = fields.Many2one('gt.qbd.recovery.case', required=True)
    note = fields.Text(required=True)

    def action_save(self):
        self.ensure_one()
        self.check_access('read')
        self.case_id.action_note(self.note)
        return dict(type='ir.actions.client', tag='soft_reload')


class CaseAction(models.Model):
    _inherit = 'gt.qbd.recovery.case'

    def action_open_note(self):
        self._authorize()
        return dict(type='ir.actions.act_window', name='Record finding', res_model='gt.qbd.case.note',
                    target='new', view_mode='form', context=dict(default_case_id=self.id))
