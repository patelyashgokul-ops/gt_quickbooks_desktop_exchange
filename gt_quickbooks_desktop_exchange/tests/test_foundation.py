from datetime import timedelta

from psycopg2 import IntegrityError

from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import tagged
from odoo.tools import mute_logger

from .common import ExchangeCase, digest


@tagged('post_install', '-at_install')
class TestFoundation(ExchangeCase):
    def test_01_loading(self):
        self.assertTrue(self.env['gt.qbd.job']._auto)

    def test_03_config(self):
        conn = self.as_user(self.env['gt.qbd.connection'], self.manager).create({'name': 'Draft'})
        self.assertEqual(conn.company_id, self.a)
        self.assertFalse(conn.enabled)

    @mute_logger('odoo.sql_db')
    def test_04_writer(self):
        with self.assertRaises(IntegrityError), self.cr.savepoint():
            self.connection('Second')

    def test_05_identity(self):
        with self.assertRaises(AccessError):
            self.conn.write({'connection_uuid': 'changed'})
        self.assertFalse(self.conn._verify_identity(digest('other'), 'US', 'USD', 'Enterprise', '24.0'))
        self.assertEqual(self.conn.state, 'suspended')
        self.assertEqual(self.conn.verified_company_identity, digest('A'))

    def test_06_unverified(self):
        with self.assertRaises(ValidationError):
            self.connection('New', False)[0]._activate()

    def test_07_secret(self):
        self.assertGreaterEqual(len(self.password), 40)
        self.assertTrue(self.conn._authenticated(self.password))
        self.assertFalse(self.conn._authenticated('wrong'))
        self.assertNotIn(self.password, self.conn.credential_digest)

    def test_08_rotation(self):
        ticket = self.conn._issue(self.password)
        new = self.as_user(self.conn, self.manager).action_rotate()['params']['message']
        self.assertTrue(self.conn._authenticated(new))
        self.assertFalse(self.conn._authenticated(self.password))
        with self.assertRaises(ValidationError):
            self.conn._consume(ticket)

    def test_09_private(self):
        for user in (self.viewer, self.operator, self.manager):
            with self.assertRaises(AccessError):
                self.as_user(self.conn, user).read(['credential_digest'])
            with self.assertRaises(AccessError):
                self.as_user(self.env['gt.qbd.session'], user).search([])

    def test_10_session(self):
        ticket = self.conn._issue(self.password)
        self.conn._consume(ticket)
        session = self.env['gt.qbd.session'].search([('connection_id', '=', self.conn.id)])
        self.assertNotEqual(session.ticket_hash, ticket)
        session._update({'expires_at': fields.Datetime.now() - timedelta(minutes=1)})
        with self.assertRaises(ValidationError):
            self.conn._consume(ticket)

    def test_11_mapping(self):
        mapping = self.mapping(self.remote())
        self.as_user(mapping, self.manager).action_approve()
        self.assertEqual(mapping.state, 'approved')
        with self.assertRaises(ValidationError):
            mapping.write({'partner_id': self.partner_b.id})

    def test_12_category(self):
        with self.assertRaises(ValidationError):
            self.mapping(self.remote('item'))

    def test_13_scope(self):
        partner = self.env['res.partner'].create(dict(name='Other', company_id=self.b.id))
        with self.assertRaises(UserError):
            self.mapping(self.remote(), partner)

    @mute_logger('odoo.sql_db')
    def test_14_unique(self):
        remote = self.remote()
        self.mapping(remote)
        with self.assertRaises(IntegrityError), self.cr.savepoint():
            self.mapping(remote)

    def test_15_binding(self):
        job, attempt = self.accepted()
        self.assertEqual(job.binding_id.remote_txn_id, 'TXN')
        self.assertEqual(job.state, 'acknowledged')
        self.conn.action_suspend()
        self.assertTrue(job.binding_id.exists())

    @mute_logger('odoo.sql_db')
    def test_16_local(self):
        binding = self.accepted()[0].binding_id
        with self.assertRaises(IntegrityError), self.cr.savepoint():
            binding._insert(binding.copy_data({'remote_txn_id': 'OTHER'}))

    @mute_logger('odoo.sql_db')
    def test_17_remote(self):
        binding = self.accepted()[0].binding_id
        other = self._create_invoice()
        with self.assertRaises(IntegrityError), self.cr.savepoint():
            binding._insert(binding.copy_data({'move_id': other.id}))

    def test_18_duplicate(self):
        self.enqueue()
        with self.assertRaises(ValidationError):
            self.enqueue()

    def test_21_transition(self):
        with self.assertRaises(ValidationError):
            self.enqueue()._transition('verified')

    def test_22_uncertain(self):
        job, issue = self.uncertain()
        with self.assertRaises(ValidationError):
            self.as_user(job, self.operator).action_retry()
        with self.assertRaises(ValidationError):
            job._transition('queued')

    def test_23_snapshot(self):
        job = self.enqueue()
        attempt = job._claim()
        with self.assertRaises(AccessError):
            job.write({'snapshot_payload': {}})
        attempt._finish('communication_error', proven_unsent=True)
        self.as_user(job, self.operator).action_retry()
        self.assertEqual(job._claim().request_hash, attempt.request_hash)

    def test_24_edit(self):
        attempt = self.accepted()[1]
        with self.assertRaises(AccessError):
            attempt.write({'result': 'verified'})
        with self.assertRaises(ValidationError):
            attempt._finish('rejected')

    def test_25_delete(self):
        with self.assertRaises(AccessError):
            self.accepted()[1].unlink()

    def test_26_permissions(self):
        for user in (self.outsider, self.operator, self.viewer, self.other):
            with self.assertRaises(AccessError):
                self.as_user(self.conn, user).action_rotate()

    def test_27_read(self):
        job = self.enqueue()
        for user in (self.other, self.outsider):
            with self.assertRaises(AccessError):
                self.as_user(job, user).read(['state'])
        self.assertEqual(self.as_user(job, self.both).read(['state'])[0]['state'], 'queued')

    def test_28_job(self):
        with self.assertRaises(AccessError):
            self.as_user(self.env['gt.qbd.job'], self.other)._enqueue(
                self.as_user(self.conn, self.other), self.as_user(self.invoice, self.other))

    def test_29_binding(self):
        with self.assertRaises(UserError):
            self.env['gt.qbd.binding']._insert(dict(company_id=self.b.id, connection_id=self.conn.id,
                document_type='customer_invoice', move_id=self.invoice.id, remote_txn_id='x',
                local_document_uuid='x', source_fingerprint='x', acknowledged_at=fields.Datetime.now()))

    def test_30_exceptions(self):
        issue = self.uncertain()[1]
        with self.assertRaises(AccessError):
            self.as_user(issue, self.other).read(['state'])
        self.assertTrue(self.as_user(issue, self.viewer).read(['state']))

    def test_31_cutoff(self):
        today = fields.Date.today()
        self.conn.write({'configured_closing_date': today - timedelta(days=1)})
        self.conn._update({'detected_closing_date': today})
        with self.assertRaises(ValidationError):
            self.conn._check_date(today)
        self.conn._check_date(today + timedelta(days=1))
        self.conn._update({'closing_date_verified_at': False})
        with self.assertRaises(ValidationError):
            self.conn._check_date(today + timedelta(days=1))

    def test_32_batch(self):
        self.uncertain()
        self.assertEqual(self.batch.uncertain_count, 1)
        self.assertEqual(self.batch.state, 'completed_with_exceptions')

    def test_33_resolve(self):
        job, issue = self.uncertain()
        issue = self.as_user(issue, self.manager)
        with self.assertRaises(ValidationError):
            issue.action_resolve()
        issue.write(dict(resolution_reason='Reviewed', evidence_reference='CASE-1'))
        issue.action_resolve()
        self.assertEqual(job.state, 'uncertain')

    def test_34_protection(self):
        with self.assertRaises(AccessError):
            self.enqueue().with_context(internal=True).write({'state': 'verified'})
        conn = self.as_user(self.env['gt.qbd.connection'], self.manager).with_context(
            default_enabled=True, default_state='active').create({'name': 'Injection'})
        self.assertFalse(conn.enabled)
        self.assertEqual(conn.state, 'draft')

    def test_35_no_live(self):
        job = self.enqueue()
        self.assertFalse(job.binding_id)
        self.assertFalse(job.acknowledged_at)
        self.assertFalse(job.verified_at)

    def test_37_views(self):
        for name in ('connection', 'job', 'mapping', 'exception', 'batch'):
            model = self.as_user(self.env['gt.qbd.' + name], self.manager)
            for kind in ('form', 'list', 'search'):
                self.assertTrue(model.get_view(view_type=kind)['arch'])
        self.assertTrue(self.env.ref('gt_quickbooks_desktop_exchange.root').active)

    def test_mapping_snapshot(self):
        mapping = self.mapping(self.remote())
        mapping.action_approve()
        job = self.env['gt.qbd.job']._enqueue(self.conn, self.invoice, mappings=mapping)
        job._claim()
        mapping.action_archive()
        self.assertEqual(job.snapshot_payload['mappings'][0]['list_id'], 'LIST')
        self.assertEqual(job.snapshot_payload['mappings'][0]['mapping'], mapping.id)

    def test_mapping_changed(self):
        job = self.enqueue()
        self.mapping(self.remote()).action_approve()
        self.assertFalse(job._claim())
        self.assertEqual(job.state, 'blocked')

    def test_source_changed(self):
        job = self.enqueue()
        # Simulate stale evidence without changing the posted test document.
        job._update({'source_fingerprint': digest('earlier revision')})
        self.assertFalse(job._claim())
        self.assertEqual(job.state, 'blocked')

    def test_closed_exception(self):
        self.conn.write({'configured_closing_date': self.invoice.date})
        job = self.enqueue()
        self.assertFalse(job._claim())
        issue = self.env['gt.qbd.exception'].search([('job_id', '=', job.id)])
        self.assertEqual(issue.exception_type, 'closed_period')
        self.assertFalse(job.attempt_ids)

    def test_payment_dependency(self):
        dep = self.enqueue()
        payment = self.init_payment(15)
        with self.assertRaises(ValidationError):
            self.env['gt.qbd.job']._enqueue(self.conn, payment, dependency=dep)

    def test_rejection(self):
        job = self.enqueue()
        job._claim()._finish('rejected', 'synthetic rejection')
        self.assertEqual(job.state, 'failed')
        self.assertEqual(self.batch.failed_count, 1)
        self.assertFalse(job.binding_id)

    def test_company_b_configuration(self):
        new = self.as_user(self.env['gt.qbd.connection'], self.other).create({'name': 'B'})
        self.assertEqual(new.company_id, self.b)
        with self.assertRaises(AccessError):
            self.as_user(new, self.manager).action_suspend()

    def test_ordinary_creation(self):
        for model in ('binding', 'attempt', 'remote.record', 'session', 'job'):
            with self.assertRaises(AccessError):
                self.as_user(self.env['gt.qbd.' + model], self.manager).create({})

    def test_archive(self):
        self.conn.action_archive()
        self.assertFalse(self.conn.active)
        self.assertFalse(self.conn.enabled)
        with self.assertRaises(AccessError):
            self.conn.unlink()

    def test_reference_categories(self):
        for category, remote, key, local in [
            ('item', 'item', 'product_id', self.product_a),
            ('receivable_account', 'account', 'account_id', self.company_data['default_account_receivable']),
            ('tax_item', 'sales_tax_item', 'tax_id', self.tax_sale_a),
            ('tax_code', 'sales_tax_code', 'tax_id', self.tax_sale_a),
        ]:
            mapping = self.env['gt.qbd.mapping'].create({
                'company_id': self.a.id, 'connection_id': self.conn.id,
                'remote_record_id': self.remote(remote).id, 'mapping_type': category, key: local.id})
            mapping.action_approve()
            self.assertEqual(mapping.state, 'approved')

    def test_unsupported_remote(self):
        fresh, _ = self.connection('Unsupported', False)
        self.assertFalse(fresh._verify_identity(digest('file'), 'US', 'EUR', 'Enterprise', '24.0'))
        self.assertEqual(fresh.state, 'suspended')
        with self.assertRaises(ValidationError):
            fresh._activate()

    def test_ticket_scope(self):
        ticket = self.conn._issue(self.password)
        second = self.env['gt.qbd.connection'].with_company(self.b).create({'name': 'B'})
        second.action_rotate()
        second._verify_identity(digest('file B'), 'US', 'USD', 'Enterprise', '24.0')
        second._activate()
        with self.assertRaises(ValidationError):
            second._consume(ticket)
        self.conn._consume(ticket)

    def test_demo_link(self):
        module = self.env['ir.module.module'].search([('name', '=', 'gt_quickbooks_desktop_exchange')])
        self.assertIn('mailto:patelyash.gokul@gmail.com?subject=QuickBooks%20Desktop%20Exchange%20-%20Demo%20Request', module.description_html)
        self.assertIn('gt_quickbooks_desktop_exchange/static/description/banner.gif', module.description_html)
        self.assertEqual(module.url, 'https://mail.google.com/mail/?view=cm&fs=1&to=patelyash.gokul%40gmail.com&su=Schedule%20Demo%20-%20QuickBooks%20Desktop%20Exchange')
