"""Synthetic accounting fixtures only. No transport or production verification."""
from odoo import Command, fields
from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.tests.common import new_test_user

from ..models.foundation import PREFIX, digest


class ExchangeCase(AccountTestInvoicingCommon):
    country_code = 'US'
    chart_template = 'generic_coa'

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(su=True)
        cls.a = cls.env.company
        cls.b = cls.env['res.company'].create({'name': 'Isolated B'})
        for name, role, companies in [
            ('viewer', 'viewer', cls.a), ('operator', 'operator', cls.a),
            ('manager', 'manager', cls.a), ('other', 'manager', cls.b),
            ('both', 'viewer', cls.a | cls.b), ('outsider', '', cls.a),
        ]:
            user = new_test_user(cls.env, login='qbd_' + name,
                groups=PREFIX + role if role else 'base.group_user',
                company_id=companies[0].id, company_ids=[Command.set(companies.ids)])
            setattr(cls, name, user)
        cls.conn, cls.password = cls.connection('A')
        cls.invoice = cls._create_invoice(partner_id=cls.partner_a, post=True,
            invoice_line_ids=[cls._prepare_invoice_line(name='Fixture', price_unit=25)])
        cls.batch = cls.env['gt.qbd.batch']._insert(dict(company_id=cls.a.id,
            connection_id=cls.conn.id, document_type='customer_invoice', requested_by=cls.manager.id))

    @classmethod
    def connection(cls, name, activate=True):
        conn = cls.env['gt.qbd.connection'].create({'name': name})
        password = conn.action_rotate()['params']['message']
        if activate:
            conn._verify_identity(digest(name), 'US', 'USD', 'Enterprise', '24.0')
            conn._activate()
            conn._update(dict(closing_date_source='remote', closing_date_verified_at=fields.Datetime.now()))
        return conn, password

    def as_user(self, record, user):
        return record.with_user(user).with_context(allowed_company_ids=user.company_ids.ids)

    def remote(self, category='customer'):
        details = {
            'customer': dict(kind='CustomerRet'),
            'item': dict(kind='ItemServiceRet', income='INCOME'),
            'account': dict(kind='AccountRet', AccountType='AccountsReceivable'),
            'sales_tax_item': dict(kind='ItemSalesTaxRet', TaxRate=str(self.tax_sale_a.amount)),
            'sales_tax_code': dict(kind='SalesTaxCodeRet', IsTaxable='true'),
        }.get(category, {})
        self.conn._update(dict(sales_tax=True))
        if category == 'item':
            self.env['gt.qbd.remote.record']._insert(dict(company_id=self.a.id,
                connection_id=self.conn.id, remote_list_id='INCOME', remote_full_name='Sales',
                record_type='account', last_verified_at=fields.Datetime.now(),
                details=dict(kind='AccountRet', AccountType='Income')))
        return self.env['gt.qbd.remote.record']._insert(dict(company_id=self.a.id,
            connection_id=self.conn.id, remote_list_id='LIST', remote_full_name='Fixture',
            record_type=category, details=details, last_verified_at=fields.Datetime.now(), metadata={'inventory': False}))

    def mapping(self, remote, partner=None):
        return self.env['gt.qbd.mapping'].create(dict(company_id=self.a.id, connection_id=self.conn.id,
            partner_id=(partner or self.partner_a).id, mapping_type='customer', remote_record_id=remote.id))

    def enqueue(self):
        return self.env['gt.qbd.job']._enqueue(self.conn, self.invoice, self.batch)

    def accepted(self):
        job = self.enqueue()
        attempt = job._claim()
        attempt._finish('accepted', 'synthetic', 'TXN')
        return job, attempt

    def uncertain(self):
        job = self.enqueue()
        job._claim()._finish('communication_error')
        return job, self.env['gt.qbd.exception'].search([('job_id', '=', job.id)])

