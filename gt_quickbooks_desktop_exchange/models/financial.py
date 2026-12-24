"""Single invoice per authenticated run, single mutation per message set."""
from odoo import api, fields, models
from odoo.exceptions import ValidationError

from .. import invoice_xml as xml, payment_xml
from ..codec import check, scalar, guid
from . import invoices, preflight
from .discovery import now
from .foundation import digest, require, PREFIX

STEPS = ('Reference', 'CustomerDate', 'Add', 'Readback', 'Cleanup', 'Candidate', 'Before', 'After')


class Readback(models.Model):
    _name = 'gt.qbd.readback'
    _description = 'Invoice comparison'
    _inherit = 'gt.qbd.scoped'
    _order = 'id desc'
    _rec_name = 'txn'

    job_id = fields.Many2one('gt.qbd.job', required=True, check_company=True, ondelete='restrict', index=True)
    run_id = fields.Many2one('gt.qbd.run', required=True, check_company=True, ondelete='restrict')
    stage = fields.Char()
    txn = fields.Char()
    result = fields.Char()
    details = fields.Json(groups=PREFIX+'manager')
    checksum = fields.Char()
    comparison = fields.Text()
    reviewed_by = fields.Many2one('res.users')
    decision = fields.Char()
    reason = fields.Text(groups=PREFIX+'manager')

    def _review(self):
        self._authorize()
        (self.job_id.move_id or self.job_id.payment_id).check_access('read')
        self.connection_id._lock()
        self.job_id._lock()
        self._lock()
        require(self.stage in ('Reference','CustomerDate','Candidate') and self.txn and not self.decision and self.job_id.state in ('blocked','uncertain')
                and not self.job_id.binding_id, 'Review is unavailable.')

    def action_check(self):
        self._review()
        self.job_id._schedule('Candidate', self.txn)

    def _decide(self, reason, link=False):
        self._review()
        require(isinstance(reason,str) and 10 <= len(reason.strip()) <= 500, 'Document independent evidence.')
        job = self.job_id.sudo()
        external = self.details.get('ExternalGUID')
        try:
            matches = bool(external and guid(external) == guid(job.job_uuid))
        except ValueError:
            raise ValidationError('Invalid external identity. Request a fresh comparison.') from None
        require(link or not matches, 'The original external identity cannot be dismissed.')
        if link:
            require(self.stage=='Candidate' and self.result=='verified',
                    'Request a matching exact TxnID comparison first.')
            require(self.run_id == self.connection_id.run_id and self.run_id.state=='completed'
                    and self.connection_id._fresh(self.run_id.finished_at),
                    'Refresh the candidate in a new connector run.')
            require(not job._diverged() and job.snapshot_payload['file']==self.connection_id.verified_company_identity,
                    'The source or company identity changed.')
            require(not any(r.stage in ('Candidate','Reference','CustomerDate') and r.txn
                            and r.txn != self.txn and r.decision!='unrelated' for r in job.evidence_ids),
                    'Resolve other payment candidates first.' if job.payment_id else 'Resolve other invoice candidates first.')
            require(not external or matches, 'Conflicting external transaction identity.')
            if job.dispatched_at:
                require(matches, 'Lost acknowledgement requires the original external identity.')
            job._bind(self.details, existing=True)
            if job.payment_id or job.dispatched_at:
                job._update(dict(verification='pending', cleanup='pending' if job.dispatched_at else False))
            else:
                job._record_result(self)
        self.sudo()._update(dict(reviewed_by=self.env.uid, reason=reason, decision='linked' if link else 'unrelated'))
        self.connection_id._event('Candidate '+self.decision, job.job_uuid, self.checksum)


class Invoice(models.Model):
    _inherit = 'gt.qbd.job'

    def _interrupted(self):
        self._lock()
        if self.state == 'in_flight':
            started = self.attempt_ids.filtered(lambda a:a.result=='started')
            if started:
                started._finish('uncertain')
            else:
                self._transition('uncertain')
                self._issue('uncertain_payment' if self.payment_id else 'uncertain_transaction')
                self._open_case()
            self._update(dict(cleanup='review'))
        elif self.state == 'queued':
            self._transition('blocked')
            self._issue('connection_error')
        elif self.connection_id.run_id.current_query == 'Cleanup':
            self._update(dict(cleanup='review'))
            self._issue('connection_error')
        elif self.binding_id:
            self._update(dict(verification='unavailable', state='acknowledged'))
            self.binding_id._update(dict(verification_state='acknowledged'))
            self._issue('external_record_changed')

    def _gate(self):
        c = self.connection_id
        move = self.move_id
        move.lock_for_update()
        move.invalidate_recordset()
        if self._diverged():
            return False
        try:
            c._check_date(move.date)
        except ValidationError:
            self._issue('closed_period')
            return False
        try:
            data = preflight.inspect(c, move, preflight.catalogue(c,move))
            require(invoices.DEVICE_VERIFIED and self.state=='queued' and not self.binding_id
                    and not self.dispatched_at and not self.attempt_ids and not self.exact_request
                    and not self.env['gt.qbd.binding'].search_count([('connection_id','=',c.id),
                        ('move_id','=',move.id)])
                    and not self.env['gt.qbd.exception'].search_count([('job_id','=',self.id),
                        ('state','!=','resolved')])
                    and data == self.snapshot_payload and preflight.checksum(data) == self.snapshot_hash,
                    'Stale validation.')
        except (ValueError, ValidationError, ArithmeticError):
            self._issue('invalid_mapping')
            return False
        return True

    def _bind(self, details, existing=False):
        txn = details['TxnID']
        require(txn and len(txn)<=36 and not self.binding_id and not self.env['gt.qbd.binding'].search_count([
            ('connection_id','=',self.connection_id.id), ('remote_txn_id','=',txn)]), 'Conflicting identity.')
        self._acknowledge(txn, reviewed_existing=existing)
        self.binding_id._update(dict(remote_edit_sequence=details.get('EditSequence'),
            remote_reference_number=details.get('RefNumber')))
        self._update(dict(verification='pending', accepted_total=float(details.get('original',0))))
        self.connection_id._event('Payment bound' if self.payment_id else 'Invoice bound', self.job_uuid)

    def _record_result(self, row):
        result = row.result
        details = row.sudo().details or {}
        self._update(dict(verification=result, actual=float(details.get('original',0)),
            difference=float(details.get('originalDelta',0))))
        if result=='verified' and self._diverged():
            self._update(dict(verification='requires_review'))
            result = 'requires_review'
        if result=='verified':
            self.binding_id._update(dict(verification_state='verified', last_verified_at=now(),
                                         remote_edit_sequence=details['EditSequence'],
                                         invoice_line_keys=details['line_ids']))
            if self.state=='acknowledged':
                self._transition('verified', verified_at=now())
        else:
            self.binding_id._update(dict(verification_state='acknowledged'))
            if self.state == 'verified':
                self._update(dict(state='acknowledged'))
            self._issue('amount_difference' if any(k in details.get('differences',[]) for k in xml.TOTALS)
                        else 'external_record_changed')
        self.connection_id._event('Readback '+result, self.job_uuid, row.checksum)


class Binding(models.Model):
    _inherit = 'gt.qbd.binding'

    invoice_line_keys = fields.Json(groups='.', exportable=False)


class Session(models.Model):
    _inherit = 'gt.qbd.session'

    def _financial_job(self):
        job = self.run_id.invoice_job_id
        c = self.connection_id
        check(c.enabled and self.run_id.scope=='invoices' and self.verified_at and self.version=='13.0'
              and job and job.financial and job.connection_id==c and job.company_id==self.company_id
              and job.snapshot_payload['file']==c.verified_company_identity)
        job._lock()
        return job

    def _advance(self, stage=None):
        if stage:
            self.run_id._update(dict(current_query=stage))
        else:
            self.run_id._update(dict(state='completed', finished_at=now(), current_query=False))
            self.connection_id._update(dict(last_completed=now()))

    def _financial_send(self, kind, key):
        job = self._financial_job()
        c = self.connection_id
        run = self.run_id
        if kind=='Add':
            check(run.purpose=='Reference' and job.state=='queued' and
                  all(run.events.filtered(lambda e:e.name=='Received '+step and e.progress)
                      for step in ('Reference','CustomerDate')))
            if not job._gate():
                job._transition('blocked')
                self._advance()
                return ''
        if kind=='Cleanup':
            check((not job.payment_id or job._receipt_enabled())
                  and invoices.DEVICE_VERIFIED and c._authorized_invoice()
                  and job.cleanup=='pending' and job.binding_id and job.verification=='verified'
                  and not job.divergent and not self.env['gt.qbd.exception'].search_count([
                      ('job_id','=',job.id),('state','!=','resolved')]))
        data = xml.request(kind, key, job.snapshot_payload, job.job_uuid, job.recovery,
                           run.candidate_txn or job.binding_id.remote_txn_id)
        if kind=='Add':
            job._transition('in_flight', exact_request=data, dispatch_session_id=self.id,
                            attempt_count=1, dispatched_at=now(), cleanup='pending')
            self.env['gt.qbd.attempt']._insert(dict(job_id=job.id, company_id=c.company_id.id,
                connection_id=c.id, attempt_number=1, request_identifier=key,
                recovery_identifier=job.recovery, request_hash=digest(data)))
        return data

    def _comparison(self, job, kind, node, data):
        details = {}
        result = 'remote_missing'
        if node is not None:
            # Preserve identity even if an amount or line cannot be parsed.
            details = dict(TxnID=scalar(node,'TxnID'), ExternalGUID=xml.value(node,'ExternalGUID'))
            check(len(details['TxnID']) <= 36)
            try:
                details = (payment_xml if job.payment_id else xml).compare(node, job.snapshot_payload)
                if kind=='Readback' and job.binding_id.invoice_line_keys and (
                        details['line_ids'] != job.binding_id.invoice_line_keys):
                    details['differences'].append('line_identity')
                if kind in ('Add','Readback') and job.dispatched_at and guid(details['ExternalGUID'])!=guid(job.job_uuid):
                    details['differences'].append('ExternalGUID')
                result = 'mismatch' if details['differences'] else 'verified'
            except (ValueError, ArithmeticError):
                result = 'unavailable'
        summary = '' if job.payment_id else ' · '.join('%s %s / %s' % (k,job.snapshot_payload[k],details.get(k,'?')) for k in xml.TOTALS)
        if job.payment_id:
            summary = 'USD %s / %s · applied %s · unused %s · allocation deltas %s' % (
                job.snapshot_payload['TotalAmount'], details.get('original','?'), details.get('applied','?'),
                details.get('unused','?'), details.get('deltas',{}))
        summary += ' · balance '+details.get('BalanceRemaining','?')+' · '+', '.join(details.get('differences',[]))
        return self.env['gt.qbd.readback']._insert(dict(connection_id=job.connection_id.id,
            company_id=job.company_id.id, run_id=self.run_id.id, job_id=job.id, stage=kind,
            txn=details.get('TxnID'), result=result, details=details, checksum=digest(data), comparison=summary))

    def _financial_receive(self, msg, data):
        job = self._financial_job()
        kind = self.run_id.current_query
        check(kind in STEPS and self.request_key and self.run_id.state=='running')
        if kind=='Cleanup':
            check(not len(msg) and msg.get('messageSetStatusCode')=='0'
                  and msg.get('oldMessageSetID')==job.recovery)
            job._update(dict(cleanup='cleared'))
            return self._finish_step(data, None)
        rs = msg[0]
        balance = kind in ('Before','After')
        entity = 'ReceivePayment' if job.payment_id and not balance else 'Invoice'
        check(rs.tag==entity+('AddRs' if kind=='Add' else 'QueryRs') and 'statusMessage' in rs.attrib
              and set(rs.attrib) <= {'requestID','statusSeverity','statusCode','statusMessage','retCount'}
              and rs.get('retCount',str(len(rs)))==str(len(rs))
              and all(n.tag==entity+'Ret' for n in rs) and len(rs)<=50
              and msg.get('messageSetStatusCode','0')=='0')
        status = rs.get('statusCode'), rs.get('statusSeverity')
        next_step = None
        if kind=='Add':
            attempt = job.attempt_ids
            check(job.state=='in_flight' and job.dispatch_session_id==self
                  and attempt.request_identifier==self.request_key and attempt.request_hash==digest(job.exact_request)
                  and msg.get('newMessageSetID')==job.recovery and msg.get('messageSetStatusCode')=='0')
            attempt._update(dict(set_status='0',status_class='set_ok',
                                 transaction_status=status[0] if (status[0] or '').isdigit() else 'unknown'))
            if status in (('3140','Error'),('3120','Error')) and not len(rs):
                attempt._finish('rejected',data)
                job._update(dict(cleanup='review'))
            else:
                if status!=('0','Info') or len(rs)!=1:
                    attempt._update(dict(response_hash=digest(data)))
                    self._fail('Uncertain transaction response')
                    return -1
                row = self._comparison(job,kind,rs[0],data)
                job._bind(row.details)
                if not job.payment_id and row.result=='verified':
                    job.binding_id._update(dict(invoice_line_keys=row.details['line_ids']))
                attempt._update(dict(result='accepted', finished_at=now(), response_hash=digest(data)))
                if job.payment_id and row.result != 'verified':
                    job._receipt_difference(row)
                elif row.result=='mismatch':
                    job._issue('amount_difference' if row.details.get('originalDelta') not in ('0.00',None)
                               else 'external_record_changed')
                next_step = 'Readback'
        else:
            check(status==('0','Info') or (status==('1','Info') and not len(rs)))
            if balance:
                return self._balances(job, kind, rs, data)
            if job.payment_id and kind in ('Reference','CustomerDate'):
                return self._receipt_search(job, kind, rs, data)
            if kind in ('Reference','CustomerDate'):
                if len(rs):
                    for n in rs:
                        self._comparison(job,kind,n,data)
                    if job.state=='queued':
                        job._transition('blocked')
                    job._issue('duplicate_conflict')
                elif kind=='Reference':
                    next_step = 'CustomerDate'
                elif self.run_id.purpose=='Reference':
                    next_step = 'Add'
            else:
                check(len(rs)<=1 and (not len(rs) or scalar(rs[0],'TxnID')==
                    (self.run_id.candidate_txn if kind=='Candidate' else job.binding_id.remote_txn_id)))
                row = self._comparison(job,kind,rs[0] if len(rs) else None,data)
                if kind=='Readback':
                    job.connection_id._update({'last_payment_check' if job.payment_id else 'last_invoice_check':now()})
                    if self.run_id.reconciliation_line_id:
                        self.run_id.reconciliation_line_id._observe(row)
                        return self._finish_step(data,None)
                    if job.payment_id:
                        if row.result != 'verified':
                            job._receipt_difference(row)
                            return self._finish_step(data, None)
                        return self._finish_step(data, 'After')
                    job._record_result(row)
                    if (invoices.DEVICE_VERIFIED and job.connection_id._authorized_invoice()
                            and row.result=='verified' and job.cleanup=='pending' and job._payment_identity()):
                        next_step = 'Cleanup'
        return self._finish_step(data,next_step)

    def _finish_step(self,data,stage):
        progress = {'CustomerDate':55,'Before':60,'Add':65,'Readback':80,'After':85,'Cleanup':90}.get(stage,100)
        self.connection_id._event('Received '+self.run_id.current_query,self.request_key,digest(data),progress)
        self._update(dict(request_key=False))
        self._advance(stage)
        return progress



class CandidateReview(models.TransientModel):
    _name = 'gt.qbd.review'
    _description = 'Existing Desktop invoice investigation'

    evidence_id = fields.Many2one('gt.qbd.readback', required=True)
    source_receipt = fields.Text(compute='_source_receipt', groups=PREFIX+'manager')

    def _source_receipt(self):
        for wizard in self:
            job = wizard.evidence_id.job_id
            wizard.source_receipt = False
            if job.payment_id:
                job.payment_id.check_access('read')
                d = job.sudo().snapshot_payload
                wizard.source_receipt = ('{RefNumber} · {TxnDate} · {CustomerRef} · USD {TotalAmount} · '
                    '{PaymentMethodRef} → {DepositToAccountRef}').format(**d) + ''.join(
                    '\n{txn} · USD {amount}'.format(**a) for a in d['allocations'])

    payment_id = fields.Many2one(related='evidence_id.job_id.payment_id', compute_sudo=False)
    move_id = fields.Many2one(related='evidence_id.job_id.move_id')
    partner_id = fields.Many2one(related='move_id.partner_id')
    invoice_date = fields.Date(related='move_id.invoice_date')
    txn = fields.Char(related='evidence_id.txn')
    comparison = fields.Text(related='evidence_id.comparison')
    details = fields.Json(related='evidence_id.details', groups=PREFIX+'manager')
    reason = fields.Text()

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        for wizard in records:
            wizard._row()
        return records

    def write(self, vals):
        require(set(vals) <= {'reason'}, 'Review identity is fixed.')
        return super().write(vals)

    def _row(self):
        self.ensure_one()
        self.check_access('read')
        row = self.evidence_id
        row._review()
        return row

    def action_link(self):
        self._row()._decide(self.reason, link=True)

    def action_unrelated(self):
        self._row()._decide(self.reason)

    def action_check(self):
        self._row().action_check()


class ReviewAction(models.Model):
    _inherit = 'gt.qbd.readback'

    def action_review(self):
        self._review()
        return dict(type='ir.actions.act_window', res_model='gt.qbd.review', target='new',
                    name='Review existing transaction', view_mode='form', context={'default_evidence_id':self.id})

