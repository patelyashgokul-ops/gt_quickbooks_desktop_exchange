"""Opt-in because committed fixtures must be visible to independent transactions."""
import os
from contextlib import ExitStack
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import SkipTest

from odoo import api, Command, fields, SUPERUSER_ID
from odoo.exceptions import LockError
from odoo.tests import tagged, TransactionCase

from ..models.foundation import digest, uid


@tagged('post_install', '-at_install')
class TestConcurrency(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if not (cls.cr.dbname.startswith('gtqbd_p1_') and os.getenv('QBD_DISPOSABLE') == cls.cr.dbname):
            raise SkipTest('Requires explicit QBD_DISPOSABLE database for committed fixtures')
        with cls.registry.cursor() as cr:
            env = api.Environment(cr, SUPERUSER_ID, {})
            company = env['res.company'].create({'name': 'Race ' + uid(), 'country_id': env.ref('base.us').id})
            env['account.chart.template'].try_loading('generic_coa', company)
            cls.company = company.id
            env = env(context={'allowed_company_ids': [company.id]})
            conn = env['gt.qbd.connection'].create({'name': 'Synthetic race fixture'})
            conn._update({'state': 'awaiting_verification'})
            conn._verify_identity(digest(uid()), 'US', 'USD', 'Enterprise', '24.0')
            conn._activate()
            conn._update(dict(closing_date_source='remote', closing_date_verified_at=fields.Datetime.now()))
            cls.connection = conn.id
            invoices = env['account.move'].create([dict(
                move_type='out_invoice', partner_id=company.partner_id.id, invoice_date=fields.Date.today(),
                invoice_line_ids=[Command.create(dict(name='Synthetic', price_unit=10,
                    account_id=env['account.account'].search([('company_ids', 'in', company.ids),
                                                            ('account_type', '=', 'income')], limit=1).id))])
                for _ in range(2)])
            invoices.action_post()
            cls.invoice = invoices[0].id
            cls.job = env['gt.qbd.job']._enqueue(conn, invoices[1]).id

    def race(self, claim):
        gate = Barrier(2, timeout=15)

        def compete(env):
            cr = env.cr
            cr.execute('SELECT pg_backend_pid()')
            pid, = cr.fetchone()
            gate.wait()
            try:
                if claim:
                    result = env['gt.qbd.job'].browse(self.job)._claim()
                else:
                    result = env['gt.qbd.job']._enqueue(env['gt.qbd.connection'].browse(self.connection),
                                                      env['account.move'].browse(self.invoice))
                outcome = bool(result)
            except LockError:
                outcome = False
            gate.wait()
            return pid, outcome

        # The module loader holds Registry._lock on the test runner thread.
        # Initialize both transactions there before transferring each to one worker.
        with ExitStack() as stack:
            workers = [api.Environment(stack.enter_context(self.registry.cursor()), SUPERUSER_ID,
                                       {'allowed_company_ids': [self.company]}) for _ in range(2)]
            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(compete, workers))
        self.assertNotEqual(results[0][0], results[1][0])
        self.assertCountEqual([ok for _, ok in results], [True, False])
        with self.registry.cursor() as cr:
            env = api.Environment(cr, SUPERUSER_ID, {'allowed_company_ids': [self.company]})
            if claim:
                job = env['gt.qbd.job'].browse(self.job)
                self.assertEqual(job.state, 'in_flight')
                self.assertEqual(len(job.attempt_ids), 1)
            else:
                self.assertEqual(env['gt.qbd.job'].search_count([('move_id', '=', self.invoice)]), 1)

    def test_19_enqueue(self):
        self.race(False)

    def test_20_claim(self):
        self.race(True)
