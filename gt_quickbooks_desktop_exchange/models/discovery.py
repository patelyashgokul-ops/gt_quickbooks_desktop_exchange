import re
from datetime import timedelta, date

from lxml import etree as X
from odoo import api, fields, models
from odoo.tools import config

from .. import codec
from .foundation import Connection as BaseConnection, PREFIX, choices, require, uid, digest

now = fields.Datetime.now
OWNER = 'e6a1c1f3-f8f8-4dc0-a4fc-0df637f2fb91'


class Run(models.Model):
    _name = 'gt.qbd.run'
    _inherit = 'gt.qbd.scoped'
    _description = 'Master discovery run'
    _order = 'id desc'

    name = fields.Char(default=lambda self: uid(), required=True)
    scope = fields.Selection(choices('verification masters invoices'), required=True)
    state = fields.Selection([('queued', 'Waiting for Web Connector'), ('running', 'Running'),
                              ('completed', 'Completed'), ('failed', 'Failed')], default='queued', index=True)
    requested_by = fields.Many2one('res.users')
    started_at = fields.Datetime()
    finished_at = fields.Datetime()
    current_query = fields.Char()
    created_count = fields.Integer()
    updated_count = fields.Integer()
    unchanged_count = fields.Integer()
    error = fields.Char()
    events = fields.One2many('gt.qbd.event', 'run_id')
    _one = models.UniqueIndex("(connection_id) WHERE state IN ('queued','running')")


class Event(models.Model):
    _name = 'gt.qbd.event'
    _inherit = 'gt.qbd.scoped'
    _description = 'Connector evidence'
    _order = 'id desc'

    name = fields.Char(required=True)
    run_id = fields.Many2one('gt.qbd.run', index=True, check_company=True)
    actor_id = fields.Many2one('res.users')
    correlation = fields.Char(index=True)
    payload_hash = fields.Char()
    progress = fields.Integer()


class Connection(models.Model):
    _inherit = 'gt.qbd.connection'
    _editable = BaseConnection._editable | set('expected_name page_size evidence manual_date confirmed_open'.split())

    app_owner_id = fields.Char(default=OWNER)
    _file_id = models.Constraint('UNIQUE(app_file_id)')
    expected_name = fields.Char(string='Expected QuickBooks company name')
    page_size = fields.Integer(default=100)
    generation = fields.Integer()
    pending_review = fields.Boolean()
    host_info = fields.Json()
    last_auth = fields.Datetime()
    last_callback = fields.Datetime()
    last_completed = fields.Datetime()
    last_refresh = fields.Datetime()
    last_failure = fields.Datetime()
    last_error = fields.Char()
    run_id = fields.Many2one('gt.qbd.run', check_company=True)
    health = fields.Char(compute='_status')
    period_status = fields.Char(compute='_status')
    cutoff = fields.Date(compute='_status')
    sales_tax = fields.Boolean(string='Sales tax preferences returned')
    closing_date_source = fields.Selection(selection_add=[('manager', 'Manager evidence')],
                                           ondelete={'manager': 'set null'})
    evidence = fields.Char(groups=PREFIX+'manager', string='USD and period evidence reference')
    manual_date = fields.Date(groups=PREFIX+'manager')
    confirmed_open = fields.Boolean(groups=PREFIX+'manager', string='Confirmed no closing date')
    evidence_at = fields.Datetime()
    evidence_by = fields.Many2one('res.users')
    exception_count = fields.Integer(compute='_status')

    @api.depends('state','active','last_verified_at','last_error','pending_review','run_id.state',
                 'closing_date_verified_at','detected_closing_date','configured_closing_date',
                 'exchange_start_date','company_id','hold_reason','last_auth')
    def _status(self):
        for c in self:
            c.exception_count = self.env['gt.qbd.exception'].search_count([
                ('connection_id', '=', c.id), ('state', '!=', 'resolved')])
            c.cutoff = c._boundary()
            c.period_status = ('Unavailable' if not c.closing_date_verified_at else
                               'Stale' if not c._fresh(c.closing_date_verified_at) else
                               'Verified cutoff' if c.detected_closing_date else 'Confirmed no closing date')
            c.health = ('Suspended - '+c.last_error if c.state == 'suspended' and c.last_error else
                        c.state if not c.active or c.state == 'suspended' else
                        'Financial hold - '+c.hold_reason if c.hold_reason else
                        'Not configured' if c.state == 'draft' else
                        'Waiting for Web Connector' if c.run_id.state == 'queued' else
                        'Active session' if c.run_id.state == 'running' and c._live() else
                        'Interrupted' if c.run_id.state == 'running' else
                        c.last_error or ('Awaiting confirmation' if c.pending_review else
                        'Never authenticated' if not c.last_auth and not c.last_verified_at else
                        'Awaiting enrollment' if not c.last_verified_at else
                        'Stale' if not c._fresh(c.last_verified_at) else 'Recently verified'))

    def _boundary(self):
        company = self.company_id.sudo()
        dates = [self.configured_closing_date, self.detected_closing_date, company.user_hard_lock_date]
        dates.extend(company._get_user_lock_date(key, ignore_exceptions=True)
                     for key in ('sale_lock_date', 'tax_lock_date', 'fiscalyear_lock_date'))
        if self.exchange_start_date and self.exchange_start_date > date.min:
            dates.append(self.exchange_start_date - timedelta(days=1))
        return max([v for v in dates if v and v > date.min], default=False)

    def _fresh(self, stamp):
        return bool(stamp and now()-timedelta(hours=1) <= stamp <= now())

    def _check_date(self, value):
        boundary = self._boundary()
        require(self._fresh(self.closing_date_verified_at) and self.closing_date_source
                and value and (not boundary or value > boundary)
                and (not self.exchange_start_date or value >= self.exchange_start_date),
                'Period unavailable, stale or closed.')

    def _event(self, label, key=None, payload=None, progress=0):
        self.env['gt.qbd.event'].sudo()._insert(dict(company_id=self.company_id.id,
            connection_id=self.id, run_id=self.run_id.id, name=label, correlation=key,
            actor_id=self.env.uid, payload_hash=payload, progress=progress))

    def _validate_config(self):
        super()._validate_config()
        for c in self:
            require(1 <= c.page_size <= 250, 'Page size must be between 1 and 250.')

    def _before_edit(self, vals):
        super()._before_edit(vals)
        if vals.keys() & {'expected_name', 'expected_company_file'}:
            self.action_suspend()
        if vals.keys() & {'expected_name','expected_company_file','evidence','manual_date','confirmed_open'}:
            self._update(dict(evidence_at=False, closing_date_verified_at=False, pending_review=False))
        if vals.keys() & {'configured_closing_date','exchange_start_date'}:
            self._update(dict(mapping_revision=self.mapping_revision+1))
        require(self.run_id.state not in ('queued','running'), 'Finish or suspend the run first.')

    def _live(self):
        return self.env['gt.qbd.session'].sudo().search([
            ('connection_id','=',self.id), ('run_id','=',self.run_id.id), ('revoked','=',False),
            ('closed_at','=',False), ('expires_at','>',now()),
            ('last_activity_at','>',now()-timedelta(minutes=5))], limit=1)

    def _interrupt(self, reason, request_key=None):
        if self.run_id.state in ('queued','running'):
            self.run_id.sudo()._update(dict(state='failed', error=reason, finished_at=now()))
            self.sudo()._update(dict(last_failure=now(), last_error=reason))
            self._event(reason, request_key)

    def _stop(self, state):
        super()._stop(state)
        self._interrupt('Stopped by manager')
        self._update(dict(pending_review=False, evidence_at=False, approved_at=False, approved_by=False,
                          receipt_approval=False, receipt_manager_id=False))

    def action_rotate(self):
        result = super().action_rotate()
        if self.app_owner_id != OWNER and not self.verified_company_identity and not self.last_verified_at:
            self._update(dict(app_owner_id=OWNER))
        self._interrupt('Credentials changed')
        self._update(dict(generation=self.generation+1, pending_review=False, approved_at=False, approved_by=False,
                          receipt_approval=False, receipt_manager_id=False))
        self._event('Credentials changed')
        return result

    def action_attest(self):
        self._authorize()
        self._lock()
        require(self.active and self.expected_name and (self.evidence or '').strip()
                and bool(self.manual_date) != self.confirmed_open
                and self.run_id.state not in ('queued','running'), 'Provide USD evidence and one period choice.')
        self._update(dict(evidence_at=now(), evidence_by=self.env.uid))
        self._event('Manager confirmed USD and period', payload=digest(self.evidence))

    def action_verify(self):
        self._queue('verification')

    def action_refresh(self):
        self._queue('masters')

    def _queue(self, scope):
        self._authorize('manager' if scope == 'verification' else 'operator')
        self._lock()
        c = self.sudo()
        require(c.active and c.credential_digest and c.expected_name and c.company_id.currency_id.name == 'USD'
                and (scope == 'verification' or c.enabled), 'Configure USD, company and credentials first.')
        if c.run_id.state == 'running' and not c._live():
            c._interrupt('Session expired')
        require(c.run_id.state not in ('queued','running'), 'Work already queued.')
        c.run_id.flush_recordset(["state"])
        c._revoke()
        run = self.env['gt.qbd.run'].sudo()._insert(dict(connection_id=c.id, company_id=c.company_id.id,
                                                       scope=scope, requested_by=self.env.uid))
        vals = dict(run_id=run.id, pending_review=False, last_error=False)
        if scope == 'verification':
            vals.update(enabled=False, state='awaiting_verification', closing_date_verified_at=False)
        c._update(vals)
        c._event('Queued '+scope)

    def action_confirm(self):
        self._authorize()
        self._lock()
        require(self.pending_review and self.run_id.state == 'completed' and self._fresh(self.last_verified_at)
                and self.remote_company_name == self.expected_name, 'Repeat verification first.')
        self._activate()
        self._update(dict(pending_review=False))
        self._event('Enrollment confirmed')

    @api.model
    def _connector_origin(self):
        origin = self.env['ir.config_parameter'].sudo().get_str('gt_qbd.origin', '')
        require((len(origin) <= 261 and re.fullmatch(
                    r'https://(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}', origin))
                or (config['test_enable'] and re.fullmatch(r'http://(localhost|127\.0\.0\.1):\d+', origin)),
                'Set gt_qbd.origin to a dedicated HTTPS origin.')
        return origin

    def action_setup(self):
        self._authorize()
        self.ensure_one()
        view = self.env.ref('gt_quickbooks_desktop_exchange.setup_steps')
        return dict(type='ir.actions.act_window', name='Set up Web Connector', target='new',
                    res_model=self._name, res_id=self.id, views=[(view.id, 'form')])

    def action_download(self):
        self._authorize()
        self.ensure_one()
        self._configuration()
        return dict(type='ir.actions.act_url', url=codec.PATH+f'/{self.id}/configuration.qwc', target='download')

    def _configuration(self):
        self._authorize()
        self._lock()
        require(self.active and self.sudo().credential_digest, 'Generate credentials first.')
        require(self.app_owner_id == OWNER, 'Rotate credentials before enrollment or migrate the legacy identity.')
        root = X.Element('QBWCXML')
        for key, value in dict(AppName='Golok '+self.name+' '+self.app_file_id[:8], AppID='',
            AppURL=self._connector_origin()+codec.PATH, AppDescription='Read-only QuickBooks Desktop discovery',
            AppSupport=self._connector_origin()+codec.PATH+'/support', UserName=self.qbwc_username,
            OwnerID=codec.guid(self.app_owner_id), FileID=codec.guid(self.app_file_id),
            QBType='QBFS', AuthFlags='0x8').items():
            X.SubElement(root, key).text = value
        X.SubElement(X.SubElement(root, 'Scheduler'), 'RunEveryNMinutes').text = '5'
        return X.tostring(root, encoding='UTF-8', xml_declaration=True)
