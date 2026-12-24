"""Document reconciliation. A connector cycle reads one exact bound identity."""
from datetime import timedelta

from odoo import api, fields, models
from odoo.fields import Domain

from .foundation import choices, require, uid
from .discovery import now
from . import preflight
from ..invoice_xml import decimal

GOOD = ('verified', 'synchronization_delay')
WAIT = ('queued', 'reading')
STATUSES = choices('queued reading interrupted verified synchronization_delay insufficient_evidence '
                   'source_document_changed stale remote_missing external_record_changed amount_difference '
                   'tax_difference payment_allocation_difference balance_difference uncertain_financial_outcome '
                   'pending_export pending_verification closed_period_blocked blocked')


def balance(original, confirmed, pending, local, observed):
    """Only verified connector receipts reduce the original remote baseline."""
    expected = decimal(original) - decimal(confirmed)
    delta = decimal(observed) - expected
    explained = decimal(pending) if expected - decimal(local) == decimal(pending) else 0
    status = ('balance_difference' if delta else
              'insufficient_evidence' if expected - decimal(local) != decimal(pending) else
              'synchronization_delay' if explained else 'verified')
    return status, expected, delta, explained


class Request(models.TransientModel):
    _name = 'gt.qbd.reconcile'
    _description = 'Request financial reconciliation'

    connection_id = fields.Many2one('gt.qbd.connection', required=True)
    date_from = fields.Date()
    date_to = fields.Date()
    exceptions_only = fields.Boolean()

    def action_start(self):
        self.ensure_one()
        self.check_access('read')
        self.connection_id._authorize('operator')
        domain = [('connection_id','=',self.connection_id.id),('financial','=',True)]
        if self.date_from:
            domain.append(('accounting_date','>=',self.date_from))
        if self.date_to:
            domain.append(('accounting_date','<=',self.date_to))
        if self.exceptions_only:
            domain.append(('issue_ids','any',[('state','!=','resolved')]))
        return self.env['gt.qbd.job'].search(domain,limit=201)._reconcile(self.date_from,self.date_to)


class Job(models.Model):
    _inherit = 'gt.qbd.job'

    last_clean_run = fields.Datetime()
    reconciliation_ids = fields.One2many('gt.qbd.reconciliation.line','job_id')
    last_result_id = fields.Many2one('gt.qbd.reconciliation.line', check_company=True, ondelete='restrict')

    def action_reconcile(self):
        return self._reconcile()

    def _reconcile(self, start=None, end=None):
        self._authorize('operator')
        c = self.connection_id
        require(self and len(c)==1 and len(self)<=200 and all(j.financial for j in self),
                'Select 1–200 financial jobs for one connection.')
        c._lock()
        require(c.enabled and c.company_id.currency_id.name=='USD', 'Reverify the USD company first.')
        require(not self.env['gt.qbd.reconciliation.line'].sudo().search_count([
            ('job_id','in',self.ids),('status','in',list(WAIT))]), 'A read is already pending for this selection.')
        self.move_id.check_access('read')
        self.payment_id.check_access('read')
        scope = dict(company_id=c.company_id.id, connection_id=c.id)
        run = self.env['gt.qbd.reconciliation.run'].sudo()._insert(dict(**scope, requested_by=self.env.uid,
            started_at=now(), date_from=start, date_to=end))
        values = []
        for j in self.sudo().sorted('id'):
            require(j.company_id==c.company_id and j.snapshot_payload['file']==c.verified_company_identity
                    and preflight.checksum(j.snapshot_payload)==j.snapshot_hash, 'Invalid baseline or company.')
            status = ('queued' if j.binding_id else
                      'uncertain_financial_outcome' if j.state in ('uncertain','in_flight') else
                      'closed_period_blocked' if any('period' in i.exception_type and i.state!='resolved' for i in j.issue_ids)
                      else 'pending_export' if j.state=='queued' else 'blocked')
            values.append(dict(**scope, run_id=run.id, job_id=j.id, status=status,
                expected=j.expected, expected_tax=j.tax, expected_applied=sum(j.allocation_ids.mapped('amount')),
                remote_txn=j.remote_txn, baseline_at=j.binding_id.last_verified_at,
                initial_residual=j.move_id.amount_residual if j.move_id else 0, source_at=now()))
        self.env['gt.qbd.reconciliation.line'].sudo()._insert(values)
        c._event('Requested reconciliation',run.name)
        run._complete()
        if c.run_id.state not in ('running','queued'):
            c.sudo()._next_reconciliation()
        return dict(type='ir.actions.act_window',name='Financial reconciliation',res_model=run._name,
                    res_id=run.id,view_mode='form')


class Cycle(models.Model):
    _inherit = 'gt.qbd.run'

    reconciliation_line_id = fields.Many2one('gt.qbd.reconciliation.line', index=True, check_company=True)


class Connection(models.Model):
    _inherit = 'gt.qbd.connection'

    def _next_reconciliation(self):
        line = self.env['gt.qbd.reconciliation.line'].search([
            ('connection_id','=',self.id),('status','=','queued'),
            '|',('retry_at','=',False),('retry_at','<=',now())],order='id',limit=1)
        if line:
            require(line.job_id.connection_id == self and line.remote_txn == line.job_id.remote_txn,
                    'Binding changed.')
            line.job_id._schedule('Readback')
            self.run_id._update(dict(reconciliation_line_id=line.id))
            line._update(dict(status='reading', attempts=line.attempts+1))


class Run(models.Model):
    _name = 'gt.qbd.reconciliation.run'
    _description = 'Reconciliation run'
    _inherit = 'gt.qbd.scoped'
    _order = 'id desc'

    name = fields.Char(default=lambda self: 'R-'+uid(), required=True)
    requested_by = fields.Many2one('res.users',required=True)
    started_at = fields.Datetime()
    completed_at = fields.Datetime()
    date_from = fields.Date()
    date_to = fields.Date()
    state = fields.Selection(choices('waiting completed completed_with_exceptions incomplete'),default='waiting',index=True)
    line_ids = fields.One2many('gt.qbd.reconciliation.line','run_id')
    controls = fields.Text(compute='_totals')

    @api.model
    def _access_domain(self, operation):
        domain = super()._access_domain(operation)
        if operation=='read' and not self.env.su:
            allowed = self.env['gt.qbd.job']._access_domain('read')
            domain &= Domain('line_ids','not any!',Domain('job_id','not any!',allowed))
        return domain

    def _complete(self):
        statuses = set(self.line_ids.mapped('status'))
        if statuses.intersection(WAIT):
            return
        if 'interrupted' in statuses:
            self._update(dict(state='incomplete'))
            return
        self._update(dict(state='completed' if statuses.issubset(GOOD) else 'completed_with_exceptions',
                          completed_at=now()))
        self.connection_id._update(dict(last_reconciliation=now()))
        self.connection_id._event('Reconciliation '+self.state,self.name)

    @api.depends('line_ids.status','state')
    def _totals(self):
        for run in self:
            lines = run.line_ids
            good = lines.filtered(lambda l:l.status in GOOD)
            missing = lines.filtered(lambda l:l.status=='remote_missing')
            mismatched = lines.filtered(lambda l:l.status in (
                'amount_difference','tax_difference','payment_allocation_difference',
                'balance_difference','external_record_changed','source_document_changed'))
            report = [f'{len(lines)} selected · {len(good)} matched · {len(lines-good)} unresolved or pending',
                      f'{len(mismatched)} mismatched · {len(missing)} missing',
                      f'{len(lines.filtered("remote_at"))} observed · {len(lines.filtered(lambda l:l.status=="insufficient_evidence"))} insufficient']
            for kind in ('customer_invoice','customer_payment'):
                group = lines.filtered(lambda l:l.job_id.document_type==kind)
                if not group:
                    continue
                matched = group & good
                def total(rows, field):
                    return f'{sum(rows.mapped(field)):,.2f}' if rows else '—'
                report.append(f"{kind.replace('_',' ').title()} USD · expected {total(group,'expected')} · matched {total(matched,'observed')}")
                if kind=='customer_payment':
                    report.append(f"Applications · expected {total(group,'expected_applied')} · matched {total(matched,'observed_applied')}")
                else:
                    known = group.filtered('balance_known')
                    report.append(f"Open · expected {total(known,'expected_balance')} · observed {total(known,'observed_balance')} · timing {total(known,'explained')}")
                observed = group.filtered('amount_known')
                report.append(f"Observed discrepancies · net {total(observed,'net')} · gross {total(observed,'gross')}")
            run.controls = '\n'.join(report) if run.completed_at else report[0]+' · Incomplete, totals withheld'


class Line(models.Model):
    _name = 'gt.qbd.reconciliation.line'
    _description = 'Reconciliation observation'
    _inherit = 'gt.qbd.scoped'
    _order = 'id desc'
    _rec_name = 'job_id'
    _one = models.Constraint('UNIQUE(run_id,job_id)')
    _active_read = models.UniqueIndex("(job_id) WHERE status IN ('queued','reading')")

    run_id = fields.Many2one('gt.qbd.reconciliation.run',required=True,check_company=True,index=True,ondelete='restrict')
    job_id = fields.Many2one('gt.qbd.job',required=True,check_company=True,index=True,ondelete='restrict')
    move_id = fields.Many2one(related='job_id.move_id')
    payment_id = fields.Many2one(related='job_id.payment_id')
    remote_txn = fields.Char()
    status = fields.Selection(STATUSES,required=True,index=True)
    attempts = fields.Integer()
    retry_at = fields.Datetime(index=True)
    evidence_id = fields.Many2one('gt.qbd.readback',check_company=True,ondelete='restrict')
    exception_id = fields.Many2one('gt.qbd.exception',check_company=True,ondelete='restrict')
    baseline_at = fields.Datetime()
    source_at = fields.Datetime()
    remote_at = fields.Datetime()
    initial_residual = fields.Float(digits=(16,2))
    local_residual = fields.Float(digits=(16,2))
    expected = fields.Float(digits=(16,2))
    observed = fields.Float(digits=(16,2))
    expected_tax = fields.Float(digits=(16,2))
    observed_tax = fields.Float(digits=(16,2))
    expected_applied = fields.Float(digits=(16,2))
    observed_applied = fields.Float(digits=(16,2))
    amount_known = fields.Boolean()
    balance_known = fields.Boolean()
    expected_balance = fields.Float(digits=(16,2))
    observed_balance = fields.Float(digits=(16,2))
    confirmed = fields.Float(digits=(16,2))
    pending = fields.Float(digits=(16,2))
    explained = fields.Float(digits=(16,2))
    amount_delta = fields.Float(digits=(16,2))
    balance_delta = fields.Float(digits=(16,2))
    allocation_gross = fields.Float(digits=(16,2))
    net = fields.Float(digits=(16,2))
    gross = fields.Float(digits=(16,2))

    def _retry(self):
        if self.status == 'reading':
            self._update(dict(status='queued' if self.attempts < 3 else 'interrupted',
                              retry_at=now()+timedelta(minutes=5**self.attempts)))
            self.connection_id._event('Reconciliation read interrupted',self.job_id.job_uuid)
            if self.attempts >= 3:
                self.job_id._issue('insufficient_evidence')
            self.run_id._complete()

    def _balance(self, data, vals):
        j = self.job_id
        if not data.get('BalanceRemaining') or not self.baseline_at or not j.dispatched_at:
            return 'insufficient_evidence'
        confirmed = pending = decimal(0)
        for a in self.env['gt.qbd.allocation'].search([('invoice_job_id','=',j.id)]):
            p = a.job_id
            if p.state in ('cancelled','failed'):
                continue
            if p._diverged():
                return 'insufficient_evidence'
            if p.state == p.verification == 'verified' and p.binding_id.verification_state=='verified' and not p._open_issues():
                confirmed += decimal(a.amount)
            elif p.state=='queued' and not p.dispatched_at:
                pending += decimal(a.amount)
            else:
                return 'insufficient_evidence'
        status, expected, delta, timing = balance(self.expected, confirmed, pending,
            j.move_id.amount_residual, data['BalanceRemaining'])
        vals.update(balance_known=True,expected_balance=float(expected),confirmed=float(confirmed),
                    pending=float(pending),balance_delta=float(delta),explained=float(timing))
        return status

    def _observe(self, row):
        self._lock()
        j, data = self.job_id, row.details or {}
        require(self.status=='reading' and row.job_id==j and row.run_id.reconciliation_line_id==self
                and row.connection_id==self.connection_id, 'Unexpected reconciliation response.')
        vals = dict(remote_at=now(),evidence_id=row.id,amount_known='original' in data,
                    local_residual=j.move_id.amount_residual if j.move_id else 0,
                    observed=float(data.get('original',0)), observed_tax=float(data.get('SalesTaxTotal',0)),
                    observed_applied=float(data.get('applied',0)), observed_balance=float(data.get('BalanceRemaining') or 0),
                    amount_delta=float(data.get('originalDelta',0)),
                    allocation_gross=float(sum(abs(decimal(v)) for v in data.get('deltas',{}).values())))
        differences = data.get('differences',[])
        changed = j._diverged()
        if row.result=='remote_missing':
            status = 'remote_missing'
        elif row.result=='unavailable':
            status = 'insufficient_evidence'
        elif 'SalesTaxTotal' in differences:
            status = 'tax_difference'
        elif vals['amount_delta']:
            status = 'amount_difference'
        elif any(k.startswith('allocation') or k=='application_structure' for k in differences):
            status = 'payment_allocation_difference'
        elif row.result!='verified':
            status = 'external_record_changed'
        elif changed:
            status = 'source_document_changed'
        elif j.move_id and self.initial_residual != vals['local_residual']:
            status = 'stale'
        elif j.move_id:
            status = self._balance(data,vals)
        else:
            status = 'verified'
        net = vals['amount_delta'] or vals.get('balance_delta',0)
        vals.update(status=status,net=net,gross=max(abs(net),vals['allocation_gross']))
        if status in GOOD:
            j._update(dict(last_clean_run=now()))
        elif status != 'source_document_changed':
            issue = j._issue('insufficient_evidence' if status=='stale' else status)
            vals['exception_id'] = issue.id
            if row.result!='verified':
                j._update(dict(state='acknowledged',verification=row.result,
                               actual=vals['observed'], difference=vals['amount_delta']))
                j.binding_id._update(dict(verification_state='acknowledged'))
        self._update(vals)
        j._update(dict(last_result_id=self.id))
        self.connection_id._event('Reconciliation '+status,j.job_uuid,row.checksum)
        self.run_id._complete()
