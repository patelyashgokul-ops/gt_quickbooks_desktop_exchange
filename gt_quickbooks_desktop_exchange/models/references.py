from odoo.exceptions import ValidationError
from odoo import api, fields, models

from .foundation import choices, require

TYPES = {
    'customer': ('partner_id', 'customer'),
    'item': ('product_id', 'item'),
    'receivable_account': ('account_id', 'account'),
    'revenue_account': ('account_id', 'account'),
    'deposit_account': ('account_id', 'account'),
    'tax_item': ('tax_id', 'sales_tax_item'),
    'tax_code': ('tax_id', 'sales_tax_code'),
    'payment_method': ('method_id', 'payment_method'),
    'payment_term': ('term_id', 'payment_term'),
}
LOCAL = {pair[0] for pair in TYPES.values()}


class RemoteRecord(models.Model):
    _name = 'gt.qbd.remote.record'
    _description = 'Verified Desktop reference'
    _inherit = 'gt.qbd.scoped'
    _rec_name = 'remote_full_name'

    record_type = fields.Selection(choices('customer item account sales_tax_item sales_tax_group sales_tax_code payment_method payment_term'), required=True)
    remote_list_id = fields.Char(required=True, index=True)
    remote_full_name = fields.Char(required=True)
    remote_edit_sequence = fields.Char()
    remote_active = fields.Boolean(default=True)
    last_verified_at = fields.Datetime(required=True)
    details = fields.Json()
    seen_run_id = fields.Many2one('gt.qbd.run', check_company=True, index=True)
    metadata = fields.Json()
    _identity = models.Constraint('UNIQUE(connection_id, record_type, remote_list_id)')

    @api.constrains('metadata', 'connection_id', 'remote_list_id')
    def _validate_reference(self):
        for row in self:
            require(row.connection_id.verified_company_identity and row.remote_list_id.strip(),
                    'Verified company and ListID required.')
            data = row.metadata
            if data is not False and data is not None:
                require(isinstance(data, dict) and data.keys() <= {'taxable', 'inventory'}
                        and all(type(v) is bool for v in data.values()), 'Invalid reference flags.')


class Mapping(models.Model):
    _name = 'gt.qbd.mapping'
    _description = 'Desktop master mapping'
    _inherit = 'gt.qbd.scoped'
    _rec_name = 'remote_record_id'
    _edit_role = 'operator'
    invalid_reason = fields.Char()
    remote_details = fields.Json(related='remote_record_id.details')
    _approved_remote = models.UniqueIndex("(connection_id, mapping_type, remote_record_id) WHERE state='approved'")
    _editable = LOCAL | {'mapping_type', 'connection_id', 'remote_record_id'}

    mapping_type = fields.Selection(choices(' '.join(TYPES)), required=True)
    remote_record_id = fields.Many2one('gt.qbd.remote.record', required=True, ondelete='restrict', check_company=True)
    partner_id = fields.Many2one('res.partner', ondelete='restrict', check_company=True)
    product_id = fields.Many2one('product.product', ondelete='restrict', check_company=True)
    account_id = fields.Many2one('account.account', ondelete='restrict', check_company=True)
    tax_id = fields.Many2one('account.tax', ondelete='restrict', check_company=True)
    method_id = fields.Many2one('account.payment.method.line', ondelete='restrict', check_company=True)
    term_id = fields.Many2one('account.payment.term', ondelete='restrict', check_company=True)
    state = fields.Selection(choices('draft approved invalid archived'), default='draft', required=True, index=True)
    active = fields.Boolean(default=True)
    validated_at = fields.Datetime()
    validated_by = fields.Many2one('res.users')

    _local = models.UniqueIndex(
        '(connection_id, mapping_type, COALESCE(partner_id, product_id, account_id, tax_id, method_id, term_id)) WHERE active',
        'Archive the existing mapping first.')

    local_domain = fields.Json(compute='_candidate_domains')
    remote_domain = fields.Json(compute='_candidate_domains')

    @api.depends('mapping_type','connection_id')
    def _candidate_domains(self):
        for row in self:
            row.local_domain = row.remote_domain = [('id','=',0)]
            if row.connection_id and row.mapping_type:
                key, category = TYPES[row.mapping_type]
                peers = self.search([('connection_id','=',row.connection_id.id),
                                     ('mapping_type','=',row.mapping_type), ('id','!=',row._origin.id or 0)])
                row.local_domain = [('id','not in',peers.mapped(key).ids)]
                row.remote_domain = [('connection_id','=',row.connection_id.id),
                                     ('record_type','=',category), ('remote_active','=',True),
                                     ('id','not in',peers.remote_record_id.ids)]

    def _before_edit(self, vals):
        self._lock()
        require(self.state == 'draft', 'Only draft mappings can be edited.')

    def _validate_config(self):
        for row in self:
            key, category = TYPES[row.mapping_type]
            require([k for k in LOCAL if row[k]] == [key], 'Choose exactly the applicable local record.')
            local = row[key]
            remote = row.remote_record_id
            for record in (local, remote, row.connection_id):
                record.check_access('read')
            company = row.company_id
            require(remote.connection_id == row.connection_id and remote.record_type == category
                    and remote.remote_active and remote.last_verified_at, 'Incompatible Desktop reference.')
            if key == 'account_id':
                kind = {'receivable_account': 'asset_receivable', 'revenue_account': 'income',
                        'deposit_account': 'asset_cash'}[row.mapping_type]
                require(company in local.company_ids and (local.account_type == kind or (row.mapping_type == "deposit_account" and local.account_type == "asset_current" and local.reconcile)), 'Wrong account type or company.')
            else:
                require(not local.company_id or local.company_id == company, 'Local company mismatch.')
            if key == 'method_id':
                require(local.payment_type == 'inbound', 'Choose an inbound payment method.')

    def _change(self, state):
        self._authorize()
        self.connection_id._lock()
        self._lock()
        require(self.active, 'Mapping archived.')
        vals = dict(state=state, active=state != 'archived')
        if state == 'approved':
            require(self.state == 'draft', 'Approval requires a draft.')
            connection = self.connection_id
            require(connection.enabled and connection._fresh(connection.last_verified_at)
                    and (not connection.run_id or connection.run_id.state == 'completed'), 'Verify the company and finish discovery.')
            result = self._validation_result()
            require(result['status'] == 'valid', result['message'])
            require(not self.search_count([('connection_id','=',connection.id),
                ('remote_record_id','=',self.remote_record_id.id), ('mapping_type','=',self.mapping_type),
                ('state','=','approved')]), 'DUPLICATE - Already mapped. Archive it before replacement.')
            connection._event('Mapping approved', str(self.id))
            vals.update(validated_at=fields.Datetime.now(), validated_by=self.env.uid)
        self._update(vals)
        connection = self.connection_id
        connection._lock()
        connection._update({'mapping_revision': connection.mapping_revision + 1})

    def _validation_result(self):
        try:
            self._validate_config()
            self._compatible()
        except ValidationError as exc:
            code, sep, message = str(exc).partition(' - ')
            return dict(status='invalid', code=code if sep else 'REFERENCE', message=str(exc))
        return dict(status='valid', code='OK', message='Compatible')

    def _compatible(self, *, reviewing=None, accounts=None):
        self.ensure_one()
        c, r = self.connection_id, self.remote_record_id
        info = r.details or {}
        kind = info.get('kind')
        local = self[TYPES[self.mapping_type][0]]
        require(c._fresh(r.last_verified_at) and r.remote_active and kind
                and (not r.seen_run_id or r.seen_run_id == reviewing or r.seen_run_id.state == 'completed'), 'STALE - Refresh this reference.')
        require(c.remote_home_currency == 'USD' and c.company_id.currency_id.name == 'USD'
                and info.get('CurrencyRef', 'USD') in ('USD','US Dollar','United States Dollar'),
                'CURRENCY - Only USD is supported.')
        require((local if reviewing else local.exists()) and ('active' not in local or local.active), 'LOCAL - Inactive local record.')
        if self.partner_id:
            require(kind == 'CustomerRet' and not info.get('ParentRef') and not info.get('JobStatus')
                    and local == local.commercial_partner_id, 'CUSTOMER - Use a top-level commercial customer.')
        elif self.product_id:
            require(kind in ('ItemServiceRet','ItemNonInventoryRet') and info.get('income')
                    and not (r.metadata or {}).get('inventory'), 'ITEM - Require a service or non-inventory sale.')
            account = accounts.get(info['income']) if accounts is not None else self.env['gt.qbd.remote.record'].search([
                ('connection_id','=',c.id),('record_type','=','account'),
                ('remote_list_id','=',info['income']),('remote_active','=',True)])
            require(account and c._fresh(account.last_verified_at) and (account.details or {}).get('AccountType') == 'Income',
                    'INCOME - Verify the item income account.')
        elif self.account_id:
            target = {'receivable_account': 'AccountsReceivable', 'revenue_account': 'Income',
                      'deposit_account': 'Bank'}[self.mapping_type]
            clearing = self.mapping_type == 'deposit_account' and local.account_type == 'asset_current'
            if clearing:
                target = 'OtherCurrentAsset'
            require(kind == 'AccountRet' and info.get('AccountType') == target
                    and (info.get('SpecialAccountType') == 'UndepositedFunds' if clearing else not info.get('SpecialAccountType'))
                    and (not local.currency_id or local.currency_id.name == 'USD'),
                    'ACCOUNT - Verify USD account type. Outstanding receipts require Undeposited Funds.')
        elif self.tax_id:
            require(c.sales_tax and local.company_id == c.company_id and local.type_tax_use == 'sale'
                    and local.amount_type == 'percent' and not local.price_include and local.amount >= 0,
                    'TAX - Only simple exclusive percentage sales taxes.')
            if self.mapping_type == 'tax_code':
                require(kind == 'SalesTaxCodeRet' and info.get('IsTaxable') == ('true' if local.amount else 'false'),
                        'TAX_CODE - Taxability differs.')
            else:
                try:
                    match = float(info.get('TaxRate','')) == local.amount
                except ValueError:
                    match = False
                require(kind == 'ItemSalesTaxRet' and match, 'TAX_RATE - Verify the item rate.')
        elif self.method_id:
            require(kind == 'PaymentMethodRet' and info.get('PaymentMethodType')
                    and local.journal_id.company_id == c.company_id
                    and (not local.journal_id.currency_id or local.journal_id.currency_id.name == 'USD')
                    and ((info['PaymentMethodType'] == 'Cash' and local.journal_id.type == 'cash')
                         or (info['PaymentMethodType'] != 'Cash' and local.journal_id.type == 'bank')), 'METHOD - Confirm the inbound method type.')
        elif self.term_id:
            lines = local.line_ids
            require(kind == 'StandardTermsRet' and len(lines) == 1 and not local.early_discount
                    and lines.delay_type == 'days_after' and str(lines.nb_days) == info.get('StdDueDays')
                    and not info.get('StdDiscountDays') and not info.get('DiscountPct'),
                    'TERMS - Require matching standard days without discounts.')

    def action_approve(self):
        self._change('approved')

    def action_archive(self):
        self._change('archived')


class Connection(models.Model):
    _inherit = 'gt.qbd.connection'

    mapping_revision = fields.Integer(default=0)


    def _review_mappings(self, references):
        # Only examine the references touched by this response. The Account
        # query precedes Item, so income accounts are already available.
        if not references:
            return
        mappings = self.env['gt.qbd.mapping'].search([
            ('connection_id', '=', self.id), ('state', '=', 'approved'),
            ('remote_record_id', 'in', references.ids)])
        if not mappings:
            return
        incomes = {(r.details or {}).get('income') for r in mappings.remote_record_id}
        incomes.discard(None)
        incomes.discard('')
        accounts = {}
        if incomes:
            accounts = {r.remote_list_id: r for r in self.env['gt.qbd.remote.record'].search([
                ('connection_id', '=', self.id), ('record_type', '=', 'account'),
                ('remote_active', '=', True), ('remote_list_id', 'in', list(incomes))])}
        failures = {}
        events = []
        for mapping in mappings:
            try:
                mapping._validate_config()
                mapping._compatible(reviewing=self.run_id, accounts=accounts)
            except ValidationError as exc:
                failures.setdefault(str(exc), []).append(mapping.id)
                events.append(dict(company_id=self.company_id.id, connection_id=self.id,
                    run_id=self.run_id.id, actor_id=self.env.uid, name='Mapping invalidated',
                    correlation=str(mapping.id)))
        if events:
            for reason, ids in failures.items():
                mappings.browse(ids)._update(dict(state='invalid', invalid_reason=reason))
            self.env['gt.qbd.event']._insert(events)
            self._update(dict(mapping_revision=self.mapping_revision + 1))
