"""Payment stages inside the existing file-serialized financial session."""
from odoo import fields, models
from odoo.exceptions import ValidationError

from . import invoices, payments, preflight, receipts
from .foundation import require, digest
from .discovery import now
from .. import invoice_xml as xml, payment_xml
from ..codec import check, scalar, guid


class Job(models.Model):
    _inherit = 'gt.qbd.job'

    allocation_ids = fields.One2many('gt.qbd.allocation', 'job_id')

    def _receipt_enabled(self):
        return payments.DEVICE_VERIFIED and invoices.DEVICE_VERIFIED and self.connection_id._authorized_payment()

    def _diverged(self):
        if not self.payment_id or not self.financial:
            return super()._diverged()
        try:
            changed = preflight.checksum(receipts.extract(self.payment_id)) != self.source_fingerprint
        except payments.ERRORS:
            changed = True
        if changed and not self.divergent:
            self._update(dict(divergent=True))
            self._issue('payment_reversed' if self.payment_id.state not in ('paid','reconciled')
                        or self.payment_id.move_id.reversal_move_ids else 'payment_source_changed')
        return self.divergent

    def _open_issues(self):
        return self.env['gt.qbd.exception'].sudo().search_count([('job_id','=',self.id),('state','!=','resolved')])

    def _resume_receipt(self):
        self.payment_id.check_access('read')
        j = self.sudo()
        require(j._receipt_enabled() and j.financial and j.state == 'blocked' and not (
            j.binding_id or j.attempt_ids or j.dispatched_at or j.exact_request or j.divergent or j._open_issues())
            and not j.evidence_ids.filtered(lambda r: r.stage in ('Reference','CustomerDate','Candidate')
                                            and r.decision != 'unrelated'), 'Investigate blocked receipt first.')
        require(receipts.inspect(self.connection_id, self.payment_id, preflight.catalogue(self.connection_id, self.payment_id))
                == j.snapshot_payload, 'Source or mapping changed.')
        j._transition('draft')
        j._transition('queued')
        self._schedule('Reference')

    def _balances_due(self):
        # The connection lock serializes callbacks. Persistent job state holds the
        # reservation between callbacks, including after a lost acknowledgement.
        due = {r['txn']: xml.decimal(r['original']) for r in self.snapshot_payload['allocations']}
        targets = self.allocation_ids.invoice_job_id.sorted('id')
        targets.lock_for_update()
        others = self.env['gt.qbd.allocation'].search([('invoice_job_id','in',targets.ids),
            ('job_id','!=',self.id), ('job_id.state','not in',['cancelled','failed'])])
        for row in others:
            j = row.job_id
            if j.state in ('queued','blocked') and j.id > self.id and not j.dispatched_at:
                continue
            require(j.state == j.verification == 'verified' and not j._diverged() and not j._open_issues()
                    and j.binding_id.verification_state == 'verified' and j.cleanup not in ('pending','review'),
                    'Competing receipt requires investigation.')
            due[row.txn] -= xml.decimal(row.amount)
        return due

    def _gate(self):
        if not self.payment_id:
            return super()._gate()
        c, p = self.connection_id, self.payment_id
        for records in (p, p.move_id, p.move_id.line_ids.sorted('id'), p.move_id.line_ids.matched_debit_ids.sorted('id')):
            records.lock_for_update()
            records.invalidate_recordset()
        invoices_to_check = self.allocation_ids.invoice_job_id.move_id.sorted('id')
        invoices_to_check.lock_for_update()
        invoices_to_check.line_ids.sorted('id').lock_for_update()
        if self._diverged():
            return False
        try:
            c._check_date(p.date)
        except ValidationError:
            self._issue('closed_payment_period')
            return False
        try:
            data = receipts.inspect(c, p, preflight.catalogue(c, p))
            before = self.evidence_ids.filtered(lambda e: e.run_id == c.run_id and e.stage == 'Before')
            due = self._balances_due()
            require(self._receipt_enabled() and self.state == 'queued' and not (
                self.attempt_ids or self.exact_request or self.dispatched_at or self.binding_id or self._open_issues())
                and not self.env['gt.qbd.binding'].search_count([('connection_id','=',c.id),('payment_id','=',p.id)])
                and data == self.snapshot_payload and preflight.checksum(data) == self.snapshot_hash
                and len(before) == len(due) == len(self.allocation_ids)
                and {a.txn:xml.money(a.amount) for a in self.allocation_ids}
                    == {r['txn']:r['amount'] for r in data['allocations']}
                and all(e.result == 'verified' and c._fresh(e.create_date.replace(microsecond=0))
                        and xml.decimal(e.details['BalanceRemaining']) == due[e.txn] for e in before),
                'Payment gate closed.')
        except payments.ERRORS:
            self._issue('invalid_mapping')
            return False
        return True

    def _receipt_difference(self, row):
        details = row.details or {}
        code = 'remote_payment_changed'
        if row.result == 'remote_missing':
            code = 'remote_payment_missing'
        elif details.get('originalDelta') not in (None, '0.00'):
            code = 'payment_amount_difference'
        elif any(k.startswith('allocation') or k == 'application_structure' for k in details.get('differences', [])):
            code = 'payment_allocation_difference'
        self._issue(code)
        self._update(dict(verification=row.result, state='acknowledged',
                          actual=float(details.get('original',0)), difference=float(details.get('originalDelta',0))))
        self.binding_id._update(dict(verification_state='acknowledged'))


class Session(models.Model):
    _inherit = 'gt.qbd.session'

    def _receipt_search(self, job, kind, rs, data):
        conflict = False
        for node in rs:
            txn = scalar(node, 'TxnID')
            known = self.env['gt.qbd.job'].search([('connection_id','=',job.connection_id.id),
                ('document_type','=','customer_payment'),('binding_id.remote_txn_id','=',txn)], limit=1)
            if known and known.state == known.verification == 'verified' and not known._diverged():
                actual = payment_xml.compare(node, known.snapshot_payload)
                if not actual['differences'] and actual['ExternalGUID'] and guid(actual['ExternalGUID']) == guid(known.job_uuid):
                    continue
            row = self._comparison(job, kind, node, data)
            own_guid = row.details.get('ExternalGUID')
            if (own_guid and guid(own_guid) == guid(job.job_uuid)) or not any(e.id != row.id and e.txn == txn and e.decision == 'unrelated'
                       and e.details == row.details and e.result != 'unavailable' for e in job.evidence_ids):
                conflict = True
            else:
                row._update(dict(decision='unrelated', reason='Prior identical comparison reviewed'))
        stage = None
        if conflict:
            if job.state == 'queued':
                job._transition('blocked')
            job._issue('existing_payment_conflict')
        elif kind == 'Reference':
            stage = 'CustomerDate'
        elif self.run_id.purpose == 'Reference':
            stage = 'Before'
        return self._finish_step(data, stage)

    def _balances(self, job, kind, rs, data):
        check(job.payment_id)
        targets = {a.txn:a for a in job.allocation_ids}
        nodes = {scalar(n,'TxnID'):n for n in rs}
        check(len(nodes) == len(rs) and nodes.keys() <= targets.keys())
        issue = None
        try:
            due = job._balances_due()
        except ValidationError:
            due = {}
            issue = 'existing_payment_conflict'
        for txn, a in targets.items():
            inv = a.invoice_job_id
            details = {}
            result = 'verified'
            try:
                node = nodes.get(txn)
                check(node is not None and inv._payment_identity() == txn)
                details = xml.compare(node, inv.snapshot_payload)
                check(not details['differences'] and details['line_ids'] == inv.binding_id.invoice_line_keys
                      and (not inv.dispatched_at or guid(details['ExternalGUID']) == guid(inv.job_uuid)))
                balance = xml.decimal(details['BalanceRemaining'])
                if due:
                    expected = due[txn] - (xml.decimal(a.amount) if kind == 'After' else 0)
                    details['expected'] = xml.money(expected)
                    if kind == 'Before' and balance < xml.decimal(a.amount):
                        issue = 'remote_balance_insufficient'
                        result = 'mismatch'
                    elif balance != expected or balance < 0:
                        issue = 'payment_allocation_difference'
                        result = 'mismatch'
                else:
                    result = 'unavailable'
            except (ValueError, ArithmeticError):
                issue = 'invoice_verification_failed'
                result = 'unavailable'
            self.env['gt.qbd.readback']._insert(dict(connection_id=job.connection_id.id,
                company_id=job.company_id.id, job_id=job.id, run_id=self.run_id.id, txn=txn,
                stage=kind, result=result, checksum=digest(data), details=details,
                comparison='Open USD %s / %s' % (details.get('expected','?'), details.get('BalanceRemaining','?'))))
        stage = None
        if issue:
            job._issue(issue)
            if kind == 'Before':
                job._transition('blocked')
            else:
                job._update(dict(state='acknowledged', verification='mismatch'))
                job.binding_id._update(dict(verification_state='acknowledged'))
        elif kind == 'Before':
            stage = 'Add'
        else:
            row = job.evidence_ids.filtered(lambda e: e.run_id == self.run_id and e.stage == 'Readback')
            check(len(row) == 1 and row.result == 'verified')
            if job._diverged() or job._open_issues():
                job._update(dict(state='acknowledged', verification='requires_review'))
                job.binding_id._update(dict(verification_state='acknowledged'))
            else:
                job._update(dict(verification='verified', actual=float(row.details['original']), difference=0))
                job.binding_id._update(dict(verification_state='verified', last_verified_at=now(),
                                             remote_edit_sequence=row.details['EditSequence']))
                if job.state == 'acknowledged':
                    job._transition('verified', verified_at=now())
                if job.cleanup == 'pending' and job._receipt_enabled():
                    stage = 'Cleanup'
        return self._finish_step(data, stage)
