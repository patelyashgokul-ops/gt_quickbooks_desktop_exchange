import json
from collections import Counter

from odoo import api, fields, models
from odoo.exceptions import AccessError, ValidationError

from .foundation import choices, digest, require, uid
from .references import TYPES

DOCUMENTS = choices('customer_invoice customer_payment')
TRANSITIONS = {
    'draft': {'blocked', 'queued', 'cancelled'},
    'blocked': {'draft', 'cancelled'},
    'queued': {'in_flight', 'blocked', 'cancelled'},
    'in_flight': {'acknowledged', 'retryable', 'failed', 'uncertain'},
    'acknowledged': {'verified', 'uncertain'},
    'retryable': {'queued', 'cancelled'},
    'uncertain': {'acknowledged', 'failed'},
    'verified': set(), 'failed': set(), 'cancelled': set(),
}


class Document(models.AbstractModel):
    _name = 'gt.qbd.document'
    _description = 'Exchange source document'
    _inherit = 'gt.qbd.scoped'

    document_type = fields.Selection(DOCUMENTS, required=True)
    move_id = fields.Many2one('account.move', index=True, ondelete='restrict', check_company=True)
    payment_id = fields.Many2one('account.payment', index=True, ondelete='restrict', check_company=True)
    source_fingerprint = fields.Char(required=True)

    @api.constrains('document_type', 'move_id', 'payment_id', 'company_id')
    def _validate_document(self):
        for row in self:
            invoice = row.document_type == 'customer_invoice'
            doc = row.move_id if invoice else row.payment_id
            require(doc and not (row.payment_id if invoice else row.move_id)
                    and doc.company_id == row.company_id, 'Source document or company mismatch.')
            require(doc.move_type == 'out_invoice' if invoice else
                    doc.partner_type == 'customer' and doc.payment_type == 'inbound',
                    'Expected customer invoice or inbound customer payment.')


class Binding(models.Model):
    _name = 'gt.qbd.binding'
    _description = 'Acknowledged Desktop transaction'
    _inherit = 'gt.qbd.document'
    _rec_name = 'remote_txn_id'

    local_document_uuid = fields.Char(required=True)
    remote_txn_id = fields.Char(required=True, index=True)
    remote_edit_sequence = fields.Char()
    remote_reference_number = fields.Char()
    acknowledged_at = fields.Datetime(required=True)
    last_verified_at = fields.Datetime()
    verification_state = fields.Selection(choices('acknowledged verified'), default='acknowledged', required=True)
    _invoice = models.Constraint('UNIQUE(connection_id, move_id)')
    _payment = models.Constraint('UNIQUE(connection_id, payment_id)')
    _remote = models.Constraint('UNIQUE(connection_id, document_type, remote_txn_id)')
    _one = models.Constraint("""CHECK((document_type='customer_invoice' AND move_id IS NOT NULL AND payment_id IS NULL)
        OR (document_type='customer_payment' AND payment_id IS NOT NULL AND move_id IS NULL))""")

    @api.constrains('remote_txn_id', 'connection_id')
    def _identity(self):
        for row in self:
            require(row.connection_id.verified_company_identity and row.remote_txn_id.strip(),
                    'Verified company and transaction identity required.')


class Batch(models.Model):
    _name = 'gt.qbd.batch'
    _description = 'Exchange batch'
    _inherit = 'gt.qbd.scoped'

    name = fields.Char(required=True, default=lambda self: 'B-' + uid())
    document_type = fields.Selection(DOCUMENTS, required=True)
    requested_by = fields.Many2one('res.users', required=True)
    requested_at = fields.Datetime(default=fields.Datetime.now)
    job_ids = fields.One2many('gt.qbd.job', 'batch_id')
    currency_id = fields.Many2one(related='company_id.currency_id')
    state = fields.Selection(choices('draft queued processing completed completed_with_exceptions cancelled'),
                             compute='_summary', store=True, index=True)
    total_count = fields.Integer(compute='_summary', store=True)
    pending_count = fields.Integer(compute='_summary', store=True)
    completed_count = fields.Integer(compute='_summary', store=True)
    blocked_count = fields.Integer(compute='_summary', store=True)
    failed_count = fields.Integer(compute='_summary', store=True)
    uncertain_count = fields.Integer(compute='_summary', store=True)

    @api.depends('job_ids.state','job_ids.verification','job_ids.divergent','job_ids.issue_ids.state',
                 'excluded_count')
    def _summary(self):
        for row in self:
            counts = Counter(job.state for job in row.job_ids)
            row.total_count = sum(counts.values())
            exceptions = row.job_ids.filtered(lambda job:job.financial and (
                job.divergent or (job.payment_id and any(i.state != 'resolved' for i in job.issue_ids))
                or job.verification in ('mismatch','unavailable','remote_missing','requires_review')))
            row.completed_count = counts['verified'] - len(exceptions.filtered(lambda job:job.state=='verified'))
            row.blocked_count = counts['blocked']
            row.failed_count = counts['failed']
            row.uncertain_count = counts['uncertain']
            row.pending_count = sum(counts[s] for s in ('draft', 'queued', 'retryable', 'in_flight', 'acknowledged')) - len(
                exceptions.filtered(lambda job:job.state=='acknowledged'))
            if not counts:
                row.state = 'draft'
            elif counts['cancelled'] == row.total_count:
                row.state = 'cancelled'
            elif row.completed_count == row.total_count and row.document_type == 'customer_payment' and row.excluded_count:
                row.state = 'completed_with_exceptions'
            elif row.completed_count == row.total_count:
                row.state = 'completed'
            elif exceptions and not row.pending_count:
                row.state = 'completed_with_exceptions'
            elif counts['acknowledged'] or counts['in_flight']:
                row.state = 'processing'
            elif row.pending_count:
                row.state = 'queued'
            else:
                row.state = 'completed_with_exceptions'


def fingerprint(doc):
    # Foundation evidence only. Workflow adapters must extend this with allocation details.
    data = [doc._name, doc.id, doc.write_date, doc.state, doc.date, doc.partner_id.id,
            doc.currency_id.id, doc.company_id.id]
    if doc._name == 'account.move':
        data.extend([doc.amount_total, doc.invoice_date,
                     [(line.id, line.write_date, line.balance, line.tax_ids.ids) for line in doc.line_ids]])
    else:
        data.extend([doc.amount, doc.move_id.id, doc.move_id.write_date])
    return digest(json.dumps(data, default=str))


class Job(models.Model):
    _name = 'gt.qbd.job'
    _description = 'Desktop exchange operation'
    _inherit = 'gt.qbd.document'
    _rec_name = 'job_uuid'
    _order = 'id desc'

    job_uuid = fields.Char(default=lambda self: uid(), required=True)
    batch_id = fields.Many2one('gt.qbd.batch', index=True, ondelete='restrict', check_company=True)
    operation = fields.Selection([('add', 'Add')], required=True, default='add')
    state = fields.Selection(choices(' '.join(TRANSITIONS)), default='draft', required=True, index=True)
    idempotency_key = fields.Char(required=True)
    snapshot_payload = fields.Json(groups='.', exportable=False)
    snapshot_hash = fields.Char()
    mapping_revision = fields.Integer()
    mapping_ids = fields.Many2many('gt.qbd.mapping', check_company=True)
    dependency_job_id = fields.Many2one('gt.qbd.job', ondelete='restrict', check_company=True)
    requested_by = fields.Many2one('res.users', required=True)
    requested_at = fields.Datetime(default=fields.Datetime.now)
    dispatched_at = fields.Datetime()
    acknowledged_at = fields.Datetime()
    verified_at = fields.Datetime()
    attempt_count = fields.Integer()
    issue_ids = fields.One2many('gt.qbd.exception', 'job_id')
    attempt_ids = fields.One2many('gt.qbd.attempt', 'job_id')
    next_retry_at = fields.Datetime(index=True)
    binding_id = fields.Many2one('gt.qbd.binding', check_company=True, ondelete='restrict')
    _uuid = models.Constraint('UNIQUE(job_uuid)')
    _operation = models.Constraint('UNIQUE(idempotency_key)', 'Operation already queued.')

    @api.constrains('connection_id', 'batch_id', 'dependency_job_id', 'binding_id')
    def _relations(self):
        for row in self:
            for rel in (row.batch_id, row.dependency_job_id, row.binding_id):
                require(not rel or rel.connection_id == row.connection_id, 'Connection mismatch.')
            require(not row.batch_id or row.batch_id.document_type == row.document_type, 'Batch mismatch.')
            require(not row.dependency_job_id or (row.document_type == 'customer_payment'
                    and row.dependency_job_id.document_type == 'customer_invoice'), 'Invalid dependency.')
            require(not row.binding_id or (row.binding_id.move_id == row.move_id
                    and row.binding_id.payment_id == row.payment_id), 'Binding mismatch.')

    @api.model
    def _enqueue(self, connection, doc, batch=None, dependency=None, mappings=None):
        connection._authorize('operator')
        connection._lock()
        doc.ensure_one()
        doc.check_access('read')
        require(doc._name in ('account.move', 'account.payment') and connection.enabled
                and doc.company_id == connection.company_id, 'Invalid company or source.')
        for rel in (batch, dependency):
            if rel:
                rel.check_access('read')
                require(rel.connection_id == connection, 'Connection mismatch.')
        if mappings:
            mappings.check_access('read')
            require(mappings._name == 'gt.qbd.mapping' and all(
                m.connection_id == connection and m.state == 'approved' for m in mappings
            ), 'Only approved mappings for this company file may be used.')
            mappings._validate_config()
        invoice = doc._name == 'account.move'
        key = digest(f'{connection.connection_uuid}:add:{doc._name}:{doc.id}')
        require(not self.search_count([('idempotency_key', '=', key)]), 'Already queued.')
        vals = dict(connection_id=connection.id, company_id=connection.company_id.id,
                    document_type='customer_invoice' if invoice else 'customer_payment',
                    requested_by=self.env.uid, batch_id=batch.id if batch else False,
                    dependency_job_id=dependency.id if dependency else False,
                    mapping_revision=connection.mapping_revision, idempotency_key=key,
                    source_fingerprint=fingerprint(doc))
        vals['move_id' if invoice else 'payment_id'] = doc.id
        if mappings:
            vals['mapping_ids'] = [fields.Command.set(mappings.ids)]
        job = self.sudo()._insert(vals)
        job._transition('queued')
        return job.with_env(self.env)

    def _transition(self, target, **values):
        self._lock()
        require(target in TRANSITIONS[self.state], 'Unsafe job transition.')
        if target == 'queued' and self.dependency_job_id:
            require(self.dependency_job_id.state == 'verified' and (not self.dependency_job_id.financial or
                    self.dependency_job_id._payment_identity()), 'Dependency not verified.')
        if target in ('acknowledged', 'verified'):
            require(values.get('binding_id') or self.binding_id, 'Missing acknowledgement.')
        self._update(dict(values, state=target))

    def action_retry(self):
        self._authorize('operator')
        self._lock()
        require(self.state == 'retryable' and self.connection_id.enabled, 'Retry is unsafe.')
        self.sudo()._transition('queued')

    def _claim(self):
        self._authorize('operator')
        connection = self.connection_id
        connection._lock()
        self._lock()
        require(not self.financial and connection.enabled and self.state == 'queued', 'Operation unavailable.')
        doc = self.move_id or self.payment_id
        doc.check_access('read')
        doc._check_company()
        doc.lock_for_update()
        doc.invalidate_recordset()
        issue = None
        if fingerprint(doc) != self.source_fingerprint:
            issue = 'source_changed'
        elif (self.mapping_revision != connection.mapping_revision or
              (connection.run_id and connection.run_id.state != 'completed')):
            issue = 'invalid_mapping'
        elif self.dependency_job_id and (self.dependency_job_id.state != 'verified' or
                (self.dependency_job_id.financial and not self.dependency_job_id._payment_identity())):
            issue = 'dependency_missing'
        elif doc.currency_id.name != 'USD' or doc.company_id.currency_id.name != 'USD':
            issue = 'unsupported_currency'
        elif doc.state not in (('posted',) if self.move_id else ('paid', 'reconciled')):
            issue = 'unsupported_document'
        if issue:
            self.sudo()._transition('blocked')
            self.env['gt.qbd.exception']._raise_issue(connection, issue, self)
            return False
        try:
            connection._check_date(doc.date)
        except ValidationError:
            self.sudo()._transition('blocked')
            self.env['gt.qbd.exception']._raise_issue(connection, 'closed_period', self)
            return False
        self.mapping_ids._validate_config()
        for mapping in self.mapping_ids:
            mapping._compatible()
        references = [
            dict(mapping=m.id, category=m.mapping_type, local=m[TYPES[m.mapping_type][0]].id,
                 list_id=m.remote_record_id.remote_list_id,
                 sequence=m.remote_record_id.remote_edit_sequence)
            for m in self.mapping_ids.sorted('id')
        ]
        snapshot = dict(file=connection.verified_company_identity, operation=self.idempotency_key,
                        source=self.source_fingerprint, revision=self.mapping_revision, mappings=references)
        number = self.attempt_count + 1
        checksum = digest(json.dumps(snapshot, sort_keys=True))
        require(not self.snapshot_hash or checksum == self.snapshot_hash, 'Request changed.')
        values = {} if self.snapshot_hash else dict(snapshot_payload=snapshot, snapshot_hash=checksum)
        self.sudo()._transition('in_flight', dispatched_at=fields.Datetime.now(), attempt_count=number, **values)
        return self.env['gt.qbd.attempt'].sudo()._insert(dict(
            job_id=self.id, company_id=self.company_id.id, connection_id=connection.id,
            attempt_number=number, request_hash=checksum, recovery_identifier=self.job_uuid))

    def _acknowledge(self, txn_id, *, reviewed_existing=False):
        self._lock()
        legacy = reviewed_existing and self.financial and self.state == 'blocked' and not self.dispatched_at
        require((legacy or self.state in ('in_flight', 'uncertain')) and txn_id, 'Unexpected acknowledgement.')
        now = fields.Datetime.now()
        binding = self.env['gt.qbd.binding']._insert(dict(
            connection_id=self.connection_id.id, company_id=self.company_id.id,
            move_id=self.move_id.id, payment_id=self.payment_id.id, document_type=self.document_type,
            local_document_uuid=self.job_uuid, source_fingerprint=self.source_fingerprint,
            remote_txn_id=txn_id, acknowledged_at=now))
        if legacy:
            # A verified pre-cutover identity has no local dispatch or uncertain attempt.
            self._update(dict(state='acknowledged', binding_id=binding.id, acknowledged_at=now))
        else:
            self._transition('acknowledged', binding_id=binding.id, acknowledged_at=now)


class Attempt(models.Model):
    _name = 'gt.qbd.attempt'
    _description = 'Exchange attempt'
    _inherit = 'gt.qbd.scoped'
    _rec_name = 'request_identifier'

    job_id = fields.Many2one('gt.qbd.job', required=True, index=True, check_company=True, ondelete='restrict')
    attempt_number = fields.Integer(required=True)
    request_identifier = fields.Char(default=lambda self: uid(), required=True)
    recovery_identifier = fields.Char(required=True)
    started_at = fields.Datetime(default=fields.Datetime.now)
    finished_at = fields.Datetime()
    request_hash = fields.Char(required=True)
    response_hash = fields.Char()
    result = fields.Selection(choices('started accepted rejected communication_error uncertain verification_failed verified'),
                              required=True, default='started')
    _number = models.Constraint('UNIQUE(job_id, attempt_number)')

    @api.constrains('job_id', 'connection_id')
    def _match(self):
        for row in self:
            require(row.job_id.connection_id == row.connection_id, 'Attempt mismatch.')

    def _finish(self, result, response='', txn_id=None, *, proven_unsent=False):
        self._lock()
        job = self.job_id
        job._lock()
        require(self.result == 'started' and job.state == 'in_flight'
                and self.attempt_number == job.attempt_count, 'Attempt already closed.')
        if result == 'accepted':
            require(response and txn_id, 'Missing response evidence.')
            job._acknowledge(txn_id)
        elif result == 'communication_error' and proven_unsent:
            job._transition('retryable')
        else:
            require(result in ('rejected', 'communication_error', 'uncertain'), 'Invalid outcome.')
            rejected = result == 'rejected'
            job._transition('failed' if rejected else 'uncertain')
            self.env['gt.qbd.exception']._raise_issue(self.connection_id,
                'remote_rejection' if rejected else ('uncertain_payment' if job.payment_id else 'uncertain_transaction'), job)
        self._update(dict(result=result, finished_at=fields.Datetime.now(),
                          response_hash=digest(response) if response else False))


class ExceptionRecord(models.Model):
    _name = 'gt.qbd.exception'
    _description = 'Exchange exception'
    _inherit = 'gt.qbd.scoped'
    _rec_name = 'exception_type'

    activity_id = fields.Many2one('mail.activity', ondelete='set null', groups='.')
    severity = fields.Selection(choices('high review'), compute='_severity')

    @api.depends('exception_type')
    def _severity(self):
        for issue in self:
            issue.severity = 'high' if issue.exception_type in (
                'company_file_mismatch', 'duplicate_conflict', 'uncertain_transaction', 'uncertain_payment') else 'review'

    job_id = fields.Many2one('gt.qbd.job', index=True, check_company=True, ondelete='restrict')
    batch_id = fields.Many2one(related='job_id.batch_id')
    exception_type = fields.Selection(choices(
        'connection_error authentication_error company_file_mismatch missing_mapping invalid_mapping '
        'unsupported_document unsupported_currency closed_period dependency_missing duplicate_conflict '
        'source_changed remote_rejection uncertain_transaction amount_difference payment_allocation_difference '
        'unsupported_payment_type missing_posted_payment_entry unsupported_receipt_recognition '
        'missing_customer_mapping invalid_payment_method invalid_receivable_account invalid_deposit_destination '
        'missing_invoice_binding invoice_verification_failed incompatible_customer_allocation '
        'incompatible_receivable_accounts unsupported_payment_adjustment unallocated_payment payment_overallocation '
        'remote_balance_insufficient closed_payment_period existing_payment_conflict uncertain_payment '
        'payment_amount_difference payment_source_changed payment_reversed remote_payment_missing '
        'remote_payment_changed external_record_changed'), required=True)
    state = fields.Selection(choices('open investigating resolved'), default='open', required=True, index=True)
    responsible_user_id = fields.Many2one('res.users', check_company=True)
    detected_at = fields.Datetime(default=fields.Datetime.now)
    resolved_at = fields.Datetime()
    resolved_by = fields.Many2one('res.users')
    resolution_reason = fields.Text()
    evidence_reference = fields.Char()

    @api.model
    def _raise_issue(self, connection, category, job=None):
        require(not job or job.connection_id == connection, 'Incorrect exception scope.')
        issue = self.sudo()._insert(dict(connection_id=connection.id, company_id=connection.company_id.id,
            exception_type=category, responsible_user_id=connection.responsible_user_id.id,
            job_id=job.id if job else False))
        owner = issue.responsible_user_id
        if (job and job.financial and owner and owner.active and job.company_id in owner.company_ids and
                (job.move_id or job.payment_id).with_context({}, allowed_company_ids=[job.company_id.id]).with_user(owner).has_access('read') and
                issue.with_context({}, allowed_company_ids=[job.company_id.id]).with_user(owner).has_access('read')):
            activity = (job.move_id or job.payment_id).sudo().activity_schedule('mail.mail_activity_data_todo',
                user_id=owner.id, summary='QuickBooks review - '+category.replace('_',' '))
            issue._update(dict(activity_id=activity.id))
        return issue

    def action_investigate(self):
        self._authorize('operator')
        self._lock()
        require(self.state == 'open' and self.responsible_user_id == self.env.user, 'Assignment required.')
        self.sudo()._update({'state': 'investigating'})

    def write(self, vals):
        self._authorize()
        self._lock()
        if self.state == 'resolved' or vals.keys() - {'resolution_reason', 'evidence_reference', 'responsible_user_id'}:
            raise AccessError('Only open investigation details can be edited.')
        return self._update(vals)

    def action_resolve(self):
        self._authorize()
        self._lock()
        require(self.state != 'resolved' and (self.resolution_reason or '').strip()
                and (self.evidence_reference or '').strip(), 'Enter a reason and evidence reference.')
        self._update(dict(state='resolved', resolved_at=fields.Datetime.now(), resolved_by=self.env.uid))
        if self.sudo().activity_id:
            self.sudo().activity_id.action_feedback()
        self.connection_id._event('Resolved '+self.exception_type, str(self.id), digest(self.evidence_reference))
