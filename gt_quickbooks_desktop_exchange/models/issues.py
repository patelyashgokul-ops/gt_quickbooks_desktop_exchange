from odoo import api, fields, models

from . import preflight, receipts
from .foundation import require, choices, digest
from .discovery import now

CRITICAL = {'company_file_mismatch','duplicate_conflict','uncertain_transaction','uncertain_payment',
            'existing_payment_conflict','restore','storage_failure'}
DIFFERENCES = {'external_record_changed','remote_payment_changed','payment_amount_difference',
               'amount_difference','payment_allocation_difference','remote_payment_missing',
               'balance_difference','remote_missing','insufficient_evidence','tax_difference'}


class Issue(models.Model):
    _inherit = 'gt.qbd.exception'
    _order = 'priority desc, detected_at, id'

    active_key = fields.Char()
    _unique_key = models.Constraint('UNIQUE(active_key)')
    occurrences = fields.Integer(default=1)
    last_detected = fields.Datetime(default=now)
    priority = fields.Integer(compute='_rank', store=True, index=True)
    urgency = fields.Selection(choices('critical high medium'), compute='_rank', store=True)
    source_move_id = fields.Many2one('account.move', check_company=True, ondelete='restrict')
    source_payment_id = fields.Many2one('account.payment', check_company=True, ondelete='restrict')
    source_date = fields.Date(compute='_source')
    source_amount = fields.Float(compute='_source', digits=(16,2))
    cutoff = fields.Date(related='connection_id.cutoff')
    period_status = fields.Char(related='connection_id.period_status')
    start_date = fields.Date(related='connection_id.exchange_start_date')

    @api.depends('exception_type')
    def _rank(self):
        for i in self:
            k = i.exception_type
            i.priority = (6 if k == 'company_file_mismatch' else 5 if k in CRITICAL else
                          4 if k in DIFFERENCES or 'changed' in k or 'reversed' in k else
                          3 if 'period' in k else 2 if 'invoice' in k else 1)
            i.urgency = 'critical' if i.priority >= 5 else 'high' if i.priority >= 3 else 'medium'

    def _source(self):
        for i in self:
            doc = i.source_move_id or i.source_payment_id or i.job_id.move_id or i.job_id.payment_id
            i.source_date = doc.date
            i.source_amount = (doc.amount if doc._name == 'account.payment' else doc.amount_total) if doc else 0

    @api.model
    def _preflight_issue(self, c, doc, code):
        kind = {'PERIOD':'closed_period','MAPPING':'missing_mapping','REFRESH':'invalid_mapping',
                'USD':'unsupported_currency','AUTH':'invalid_mapping'}.get(code, code)
        if kind not in self._fields['exception_type'].get_values(self.env):
            kind = 'unsupported_document'
        self._raise_issue(c, kind, source=doc)

    @api.model
    def _raise_issue(self, connection, category, job=None, source=None):
        require(not job or job.connection_id == connection, 'Incorrect exception scope.')
        require(not source or source.company_id == connection.company_id, 'Incorrect source scope.')
        connection._lock()
        key = f'{connection.id}/{category}/{job.id if job else 0}/{source._name if source else ""}/{source.id if source else 0}'
        scope = dict(connection_id=connection.id, exception_type=category, job_id=job.id if job else False)
        if not job:
            for field, model in [('source_move_id','account.move'),('source_payment_id','account.payment')]:
                scope[field] = source.id if source and source._name == model else False
        issue = self.sudo().search([(k,'=',v) for k,v in scope.items()]+[('state','!=','resolved')], limit=1)
        if issue:
            issue._lock()
            issue._update(dict(occurrences=issue.occurrences+1, last_detected=now()))
        else:
            if job and job.financial:
                scope.update(source_move_id=job.move_id.id, source_payment_id=job.payment_id.id)
            issue = self.sudo()._insert(dict(**scope, company_id=connection.company_id.id,
                responsible_user_id=connection.responsible_user_id.id, active_key=key))
        issue._activity()
        connection._event('Detected '+category, str(issue.id), digest(key))
        return issue

    def _activity(self, strict=False):
        owner = self.responsible_user_id
        doc = self.source_move_id or self.source_payment_id
        valid = owner and owner.active and self.company_id in owner.company_ids and all(
            r.with_context({}, allowed_company_ids=[self.company_id.id]).with_user(owner).has_access('read')
            for r in (self,doc) if r)
        if strict:
            require(valid, 'Assign a user authorized for this exception and its source.')
        if valid and doc:
            if self.activity_id:
                if self.activity_id.user_id != owner:
                    self.activity_id.write(dict(user_id=owner.id))
            else:
                activity = doc.with_context({}, allowed_company_ids=[self.company_id.id],mail_activity_quick_update=True).activity_schedule(
                    'mail.mail_activity_data_todo', user_id=owner.id,
                    summary='QuickBooks review - '+self.exception_type.replace('_',' '))
                self._update(dict(activity_id=activity.id))

    def action_refresh(self):
        self._authorize('operator')
        self.connection_id.action_refresh()

    def _recheck(self):
        c, j, k = self.connection_id, self.job_id.sudo(), self.exception_type
        if k in ('restore','storage_failure'):
            require(c.hold_reason == k and c.enabled and c._fresh(c.last_refresh)
                    and c._fresh(c.last_verified_at) and c._fresh(c.closing_date_verified_at)
                    and c.last_refresh >= c.hold_since, 'Re-enroll and refresh masters and preferences.')
            base = [('connection_id','=',c.id),('financial','=',True)]
            jobs = self.env['gt.qbd.job'].sudo()
            require(not jobs.search_count(base+[('state','in',['uncertain','in_flight','acknowledged'])])
                    and not jobs.search_count(base+[('binding_id','!=',False),'|',('last_clean_run','=',False),
                                                     ('last_clean_run','<=',c.hold_since)])
                    and not self.sudo().search_count([('connection_id','=',c.id),('job_id','!=',False),
                                                     ('state','!=','resolved')]), 'Resolve issues and reconcile all bindings.')
            require(not self.env['gt.qbd.mapping'].sudo().search_count([
                ('connection_id','=',c.id),('state','=','invalid')]), 'Review invalid mappings first.')
            c._update(dict(hold_reason=False))
            c._event('Manager confirmed restore and recovery readiness')
        elif k == 'company_file_mismatch':
            require(c.enabled and c._fresh(c.last_verified_at) and c.last_verified_at >= self.detected_at,
                    'Confirm a fresh company verification.')
        elif k == 'authentication_error':
            require(c.last_auth and c.last_auth >= self.last_detected, 'Authenticate again.')
        elif k == 'connection_error':
            require((j and not j.dispatched_at) or (c.last_completed and c.last_completed >= self.last_detected),
                    'Complete a fresh connector cycle.')
        elif not j and (self.source_move_id or self.source_payment_id):
            doc = self.source_move_id or self.source_payment_id
            doc.check_access('read')
            (preflight if self.source_move_id else receipts).inspect(c, doc, preflight.catalogue(c, doc))
        elif j.financial:
            (self.job_id.move_id or self.job_id.payment_id).check_access('read')
            if k in ('closed_period','closed_payment_period'):
                c._check_date(j.accounting_date)
                for inv in j.allocation_ids.invoice_job_id:
                    c._check_date(inv.accounting_date)
            elif k in CRITICAL:
                require(j.binding_id or (not j.dispatched_at and j.evidence_ids and
                    all(e.decision == 'unrelated' for e in j.evidence_ids if e.txn)),
                    'Establish the remote identity or exclude every candidate.')
            elif k in DIFFERENCES or j.divergent or j.dispatched_at:
                require(j.last_result_id.status in ('verified','synchronization_delay') and
                        j.last_clean_run and j.last_clean_run >= self.last_detected and not j._diverged(),
                        'A new matching reconciliation is required.')
            else:
                doc = self.job_id.move_id or self.job_id.payment_id
                current = (preflight if j.move_id else receipts).inspect(c,doc,preflight.catalogue(c,doc))
                require(current == j.snapshot_payload, 'The original validation no longer matches.')
