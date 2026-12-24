import hashlib
import secrets
import uuid
from datetime import timedelta

from passlib.hash import pbkdf2_sha512

from odoo import api, fields, models
from odoo.exceptions import AccessError, ValidationError

PREFIX = 'gt_quickbooks_desktop_exchange.group_qbd_'
PRIVATE = '.'
PASSWORD = pbkdf2_sha512.using(rounds=220000)


def choices(names):
    return [(s, s.replace('_', ' ').title()) for s in names.split()]


def uid():
    return str(uuid.uuid4())


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def require(condition, message):
    if not condition:
        raise ValidationError(message)


class Protected(models.AbstractModel):
    _name = 'gt.qbd.protected'
    _description = 'Exchange access boundary'
    _editable = frozenset()
    _edit_role = 'manager'
    _check_company_auto = True

    company_id = fields.Many2one('res.company', required=True, index=True,
                                 default=lambda self: self.env.company, ondelete='restrict')

    def _authorize(self, role='manager'):
        if not self.env.su and not self.env.user.has_group(PREFIX + role):
            raise AccessError('Insufficient exchange privileges.')
        self.check_access('read')
        if self.company_id - self.env.companies:
            raise AccessError('Select the authorized company first.')

    def _lock(self):
        self.ensure_one()
        self.lock_for_update()
        self.invalidate_recordset()

    @api.model_create_multi
    def create(self, vals_list):
        if not self._editable:
            raise AccessError('Exchange records are created by the exchange service.')
        self._authorize(self._edit_role)
        for vals in vals_list:
            if vals.keys() - self._editable - {'company_id'}:
                raise AccessError('Protected exchange fields.')
        records = self._insert(vals_list)
        records._authorize(self._edit_role)
        records._validate_config()
        return records

    def _insert(self, vals):
        # Discard RPC default_* and import context, including on privileged inserts.
        clean = self.with_context({}, allowed_company_ids=self.env.companies.ids)
        return super(Protected, clean).create(vals)

    def _update(self, vals):
        return super(Protected, self).write(vals)

    def write(self, vals):
        if not self._editable or vals.keys() - self._editable:
            raise AccessError('Protected exchange fields.')
        self._authorize(self._edit_role)
        for record in self.sorted('id'):
            record._before_edit(vals)
        result = self._update(vals)
        self._validate_config()
        return result

    @api.ondelete(at_uninstall=False)
    def _retain(self):
        raise AccessError('Exchange history cannot be deleted.')


class Connection(models.Model):
    _name = 'gt.qbd.connection'
    _inherit = 'gt.qbd.protected'
    _description = 'QuickBooks company connection'
    _editable = set('name expected_company_file configured_closing_date exchange_start_date responsible_user_id notes'.split())

    name = fields.Char(required=True)
    active = fields.Boolean(default=True)
    state = fields.Selection(choices('draft awaiting_verification active suspended error archived'),
                             default='draft', required=True, index=True)
    enabled = fields.Boolean()
    connection_uuid = fields.Char(default=lambda self: uid(), required=True)
    app_owner_id = fields.Char(default=lambda self: uid(), required=True)
    app_file_id = fields.Char(default=lambda self: uid(), required=True)
    qbwc_username = fields.Char(default=lambda self: 'qb-' + uid(), required=True)
    credential_digest = fields.Char(groups=PRIVATE, exportable=False)
    credential_changed_at = fields.Datetime()
    expected_company_file = fields.Char(groups=PREFIX + 'manager')
    verified_company_identity = fields.Char()
    remote_company_name = fields.Char()
    remote_company_country = fields.Char()
    remote_home_currency = fields.Char()
    remote_product_name = fields.Char()
    remote_product_version = fields.Char()
    negotiated_qbxml_version = fields.Char()
    last_verified_at = fields.Datetime()
    configured_closing_date = fields.Date()
    detected_closing_date = fields.Date()
    closing_date_verified_at = fields.Datetime()
    closing_date_source = fields.Selection(choices('remote'))
    exchange_start_date = fields.Date()
    responsible_user_id = fields.Many2one('res.users', check_company=True)
    notes = fields.Text(groups=PREFIX + 'manager')

    _uuid = models.Constraint('UNIQUE(connection_uuid)')
    _login = models.Constraint('UNIQUE(qbwc_username)')
    _file = models.Constraint('UNIQUE(verified_company_identity)')
    _writer = models.UniqueIndex('(company_id) WHERE enabled', 'Only one writer per company.')
    _valid = models.Constraint("""CHECK((enabled IS TRUE) = (state = 'active')
        AND (state != 'active' OR (active AND verified_company_identity IS NOT NULL
        AND last_verified_at IS NOT NULL)))""")

    def _validate_config(self):
        for row in self:
            require(row.name.strip(), 'Enter a connection name.')

    def _before_edit(self, vals):
        self._lock()
        require(self.active, 'Archived configuration is frozen.')
        if 'expected_company_file' in vals and vals['expected_company_file'] != self.expected_company_file:
            self.action_suspend()

    def _stop(self, state):
        self._authorize()
        self._lock()
        require(self.active, 'Connection archived.')
        self._update(dict(state=state, enabled=False, active=state != 'archived',
                          closing_date_verified_at=False))
        self._revoke()

    def action_suspend(self):
        self._stop('suspended')

    def action_archive(self):
        self._stop('archived')

    def _verify_identity(self, identity, country, currency, product, version):
        """Trusted protocol adapter supplies a stable opaque file fingerprint."""
        self._authorize()
        self._lock()
        require(self.active and identity and len(identity) == 64, 'Missing file evidence.')
        if self.verified_company_identity and self.verified_company_identity != identity:
            self.action_suspend()
            self.env['gt.qbd.exception']._raise_issue(self, 'company_file_mismatch')
            return False
        if (country, currency, product, version) != ('US', 'USD', 'Enterprise', '24.0'):
            self.action_suspend()
            return False
        self._update(dict(verified_company_identity=identity, remote_company_country=country,
                          remote_home_currency=currency, remote_product_name=product,
                          remote_product_version=version, last_verified_at=fields.Datetime.now()))
        return True

    def _activate(self):
        self._authorize()
        self._lock()
        require(self.state == 'awaiting_verification' and self.last_verified_at
                and self.verified_company_identity and self.company_id.currency_id.name == 'USD'
                and self.remote_company_country == 'US' and self.remote_home_currency == 'USD'
                and self.remote_product_name == 'Enterprise' and self.remote_product_version == '24.0',
                'Fresh verification required.')
        self._update(dict(state='active', enabled=True))

    def _revoke(self):
        self.env['gt.qbd.session'].sudo().search([
            ('connection_id', '=', self.id), ('revoked', '=', False)])._update({'revoked': True})

    def action_rotate(self):
        self._authorize()
        self._lock()
        require(self.active, 'Connection archived.')
        password = secrets.token_urlsafe(32)
        vals = dict(credential_digest=PASSWORD.hash(password), credential_changed_at=fields.Datetime.now())
        if self.state == 'draft':
            vals['state'] = 'awaiting_verification'
        self.sudo()._update(vals)
        self._revoke()
        return dict(type='ir.actions.client', tag='display_notification',
                    params=dict(title='Copy the new password now. Shown once.',
                                message=password, sticky=True, type='warning'))

    def _authenticated(self, password):
        self.ensure_one()
        stored = self.sudo().credential_digest
        return bool(self.active and self.state in ('awaiting_verification', 'active')
                    and stored and password and PASSWORD.verify(password, stored))

    def _issue(self, password):
        self._authorize()
        self._lock()
        require(self.enabled and self._authenticated(password), 'Authentication failed.')
        ticket = secrets.token_urlsafe(32)
        self.env['gt.qbd.session'].sudo()._insert(dict(
            company_id=self.company_id.id, connection_id=self.id, ticket_hash=digest(ticket),
            expires_at=fields.Datetime.now() + timedelta(minutes=15)))
        return ticket

    def _consume(self, ticket):
        self._authorize()
        self._lock()
        now = fields.Datetime.now()
        session = self.env['gt.qbd.session'].sudo().search([
            ('connection_id', '=', self.id), ('company_id', '=', self.company_id.id),
            ('ticket_hash', '=', digest(ticket)), ('revoked', '=', False), ('expires_at', '>', now)])
        require(self.enabled and session, 'Invalid session.')
        session._update({'last_activity_at': now})


class Scoped(models.AbstractModel):
    _name = 'gt.qbd.scoped'
    _inherit = 'gt.qbd.protected'
    _description = 'Company file scope'

    connection_id = fields.Many2one('gt.qbd.connection', required=True, index=True,
                                   ondelete='restrict', check_company=True)

    @api.model
    def _access_domain(self, operation):
        from odoo.fields import Domain
        domain = super()._access_domain(operation)
        if self.env.su or operation != 'read':
            return domain
        # A missing job is valid for connection or preflight issues. Apply
        # source permissions explicitly even for related records and exports.
        if self._name not in ('gt.qbd.job','gt.qbd.binding','gt.qbd.exception','gt.qbd.batch',
                              'gt.qbd.recovery.case','gt.qbd.reconciliation.line','gt.qbd.readback',
                              'gt.qbd.allocation','gt.qbd.attempt'):
            return domain
        moves = self.env['account.move']._access_domain('read')
        payments = self.env['account.payment']._access_domain('read')
        if self._name in ('gt.qbd.job','gt.qbd.binding'):
            invoice = Domain('move_id','=',False) | Domain('move_id','any!',moves)
            if self._name == 'gt.qbd.job':
                invoice |= Domain('financial','!=',True)
            return domain & invoice & (Domain('payment_id','=',False) | Domain('payment_id','any!',payments))
        if self._name == 'gt.qbd.batch':
            jobs = self.env['gt.qbd.job']._access_domain('read')
            return domain & Domain('job_ids','not any!',~jobs)
        if self._name in ('gt.qbd.recovery.case','gt.qbd.reconciliation.line','gt.qbd.readback',
                          'gt.qbd.allocation','gt.qbd.attempt','gt.qbd.exception'):
            jobs = self.env['gt.qbd.job']._access_domain('read')
            domain &= Domain('job_id','=',False) | Domain('job_id','any!',jobs)
        if self._name == 'gt.qbd.exception':
            for source, policy in [('source_move_id',moves),('source_payment_id',payments)]:
                domain &= Domain(source,'=',False) | Domain(source,'any!',policy)
        if self._name == 'gt.qbd.allocation':
            domain &= Domain('invoice_job_id','any!',jobs)
        return domain

    @api.constrains('company_id', 'connection_id')
    def _same_company(self):
        for row in self:
            require(row.company_id == row.connection_id.company_id, 'Company mismatch.')


class Session(models.Model):
    _name = 'gt.qbd.session'
    _inherit = 'gt.qbd.scoped'
    _description = 'Private exchange session'
    _rec_name = 'connection_id'

    ticket_hash = fields.Char(required=True, groups=PRIVATE, exportable=False)
    expires_at = fields.Datetime(required=True)
    last_activity_at = fields.Datetime(default=fields.Datetime.now)
    revoked = fields.Boolean()
    _ticket = models.Constraint('UNIQUE(ticket_hash)')

