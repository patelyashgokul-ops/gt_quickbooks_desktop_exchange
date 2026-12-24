import re
import secrets
from datetime import date, timedelta

from lxml import etree as X
from odoo import fields, models
from odoo.exceptions import ValidationError

from .. import codec as xml
from ..codec import check, scalar
from .foundation import PASSWORD, digest, uid
from .discovery import now


class Limit(models.Model):
    _name = 'gt.qbd.limit'
    _description = 'Private connector authentication throttle'
    bucket = fields.Char(required=True)
    stamp = fields.Datetime()
    attempts = fields.Integer()
    _key = models.Constraint('UNIQUE(bucket)')

    def _allowed(self, source):
        # Fixed number of anonymous buckets. Atomic increment across workers.
        self.env.cr.execute("""
            INSERT INTO gt_qbd_limit (bucket,stamp,attempts) VALUES (%s,%s,1)
            ON CONFLICT (bucket) DO UPDATE SET
                attempts=CASE WHEN gt_qbd_limit.stamp < %s THEN 1 ELSE gt_qbd_limit.attempts+1 END,
                stamp=CASE WHEN gt_qbd_limit.stamp < %s THEN EXCLUDED.stamp ELSE gt_qbd_limit.stamp END
            RETURNING attempts
        """, (digest(source)[:4], now(), now()-timedelta(minutes=1), now()-timedelta(minutes=1)))
        return self.env.cr.fetchone()[0] <= 10


class Protocol(models.Model):
    _inherit = 'gt.qbd.connection'

    def _login_connector(self, args, source):
        denied = ['', 'nvu']
        if not self.env['gt.qbd.limit']._allowed(source):
            return denied
        c = self.search([('qbwc_username','=',args['strUserName'])], limit=1)
        password = args['strPassword']
        if not password:
            PASSWORD.hash('')
            return denied
        if c:
            c = c.with_company(c.company_id)
            c._lock()
        if not self.env['gt.qbd.limit']._allowed('user:'+args['strUserName']):
            return denied
        if not c or not c.credential_digest or c.state not in ('active','awaiting_verification'):
            PASSWORD.hash(password)
            return denied
        if not c._authenticated(password):
            c._update(dict(last_error='Authentication failed'))
            c._event('Authentication failed')
            c.env['gt.qbd.exception']._raise_issue(c,'authentication_error')
            return denied
        c._update(dict(last_auth=now(), last_callback=now()))
        run = c.run_id
        if run.state == 'running' and not c._live():
            c._interrupt('Session expired')
        if run.state not in ('queued','running') and c.enabled:
            c._next_reconciliation()
            run = c.run_id
        if run.state not in ('queued','running') and c.enabled and not c.hold_reason:
            job = c.env['gt.qbd.job'].search([('connection_id','=',c.id),('state','=','queued'),
                ('financial','=',True)], order='id', limit=1)
            if job:
                job._schedule('Reference')
                run = c.run_id
        if run.state != 'queued':
            outcome = 'busy' if run.state == 'running' else 'none'
            c._event('Authenticated '+outcome)
            return ['', outcome]
        check(run.connection_id == c and (run.scope == 'verification' or c.enabled))
        ticket = secrets.token_urlsafe(32)
        c.env['gt.qbd.session']._insert(dict(connection_id=c.id, company_id=c.company_id.id,
            generation=c.generation, run_id=run.id, ticket_hash=digest(ticket),
            expires_at=now()+timedelta(minutes=30)))
        run._update(dict(state='running', started_at=now(), current_query='Host'))
        c._event('Session opened')
        return [ticket, c.expected_company_file or '']

    def _callback(self, name, args, source):
        if name == 'serverVersion':
            return '2.0'
        if name == 'clientVersion':
            return '' if re.fullmatch(r'2(\.\d+){1,3}', args['strVersion']) else 'E:Use QBWC 2.x'
        if name == 'authenticate':
            return self._login_connector(args, source)
        check(name in xml.OPS)
        s = self.env['gt.qbd.session'].search([('ticket_hash','=',digest(args['ticket']))], limit=1)
        check(s and s.run_id)
        s = s.with_company(s.company_id)
        c = s.connection_id
        c._lock()
        s._lock()
        check(not s.revoked and c.active and s.company_id == c.company_id and c.run_id == s.run_id
              and s.run_id.connection_id == c and s.generation == c.generation and s.expires_at > now()
              and s.last_activity_at > now()-timedelta(minutes=5))
        if s.closed_at:
            check(name == 'closeConnection')
            return 'Closed'
        s._update(dict(last_activity_at=now()))
        c._update(dict(last_callback=now()))
        if name == 'closeConnection':
            if c.run_id.state == 'running':
                s._fail('Interrupted update')
            s._update(dict(closed_at=now()))
            c._event('Session closed')
            return 'Closed'
        if name == 'getLastError':
            return c.run_id.error or 'No connector error'
        check(c.state in ('active','awaiting_verification'))
        if name == 'connectionError':
            check(c.run_id.state == 'running')
            code = args['hresult'].lower()
            s._fail({
                '0x80040416': 'Open the intended company in QuickBooks or configure its full path',
                '0x8004041e': 'Single-user access required. Close competing sessions and try again',
            }.get(code, 'Check QuickBooks, file path and application authorization'))
            return 'DONE'
        try:
            with self.env.cr.savepoint():
                if name == 'sendRequestXML':
                    return s._send(args)
                check(name == 'receiveResponseXML')
                return s._receive(args)
        except (ValueError, X.XMLSyntaxError, ValidationError, OverflowError) as exc:
            if c.run_id.state != 'running':
                raise ValueError('Unexpected callback') from None
            reason = str(exc) if type(exc) is ValueError and str(exc) in ERRORS else 'Invalid response or callback sequence'
            s._fail(reason)
            return -1 if name == 'receiveResponseXML' else ''


ERRORS = {'Unsupported US Enterprise release or SDK', 'Company identity mismatch',
          'Verify USD and disable multicurrency', 'QuickBooks rejected query',
          'Warning requires review', 'SDK transport error'}


class Session(models.Model):
    _inherit = 'gt.qbd.session'

    run_id = fields.Many2one('gt.qbd.run', index=True, check_company=True)
    generation = fields.Integer()
    closed_at = fields.Datetime()
    request_key = fields.Char()
    version = fields.Char()
    maximum = fields.Integer()
    iterator = fields.Char()
    remaining = fields.Integer()
    pages = fields.Integer()
    verified_at = fields.Datetime()
    file_path_hash = fields.Char()
    _run = models.Constraint('UNIQUE(run_id)')

    def _fail(self, reason):
        c = self.connection_id
        mismatch = reason == 'Company identity mismatch' or self.run_id.current_query == 'Company'
        identity = mismatch or self.run_id.current_query in xml.VERIFY or reason in {
            'Unsupported US Enterprise release or SDK', 'Verify USD and disable multicurrency'}
        c._interrupt(reason, self.request_key)
        vals = dict(closing_date_verified_at=False, pending_review=False)
        if identity:
            vals.update(enabled=False, state='suspended', evidence_at=False)
        c._update(vals)
        category = 'company_file_mismatch' if mismatch else 'connection_error'
        self.env['gt.qbd.exception']._raise_issue(c, category)

    def _send(self, args):
        c, run = self.connection_id, self.run_id
        check(run.state == 'running' and not self.request_key and self.pages < 2000)
        check(c.company_id.currency_id.name == 'USD', 'Verify USD and disable multicurrency')
        check(args['qbXMLCountry'] == 'US' and 8 <= int(args['qbXMLMajorVers']) <= 99
              and 0 <= int(args['qbXMLMinorVers']) <= 99, 'Unsupported US Enterprise release or SDK')
        path = args['strCompanyFileName']
        # Once supplied, a file path must remain present for this session.
        check(path or not (c.expected_company_file or self.file_path_hash), 'Company identity mismatch')
        check(not c.expected_company_file or path.casefold() == c.expected_company_file.casefold(),
              'Company identity mismatch')
        if path:
            fingerprint = digest(path.casefold())
            check(not self.file_path_hash or self.file_path_hash == fingerprint, 'Company identity mismatch')
            if not self.file_path_hash:
                self._update(dict(file_path_hash=fingerprint))
        if args['strHCPResponse']:
            hcp = xml.messages(args['strHCPResponse'])
            check(not self.pages and sorted(e.tag for e in hcp) == sorted(k+'QueryRs' for k in xml.VERIFY))
        if not self.pages:
            self._update(dict(maximum=int(args['qbXMLMajorVers']), version='8.0'))
        check(int(args['qbXMLMajorVers']) >= int(self.version.split('.')[0]))
        kind = run.current_query
        if run.scope == 'invoices' and kind not in xml.VERIFY:
            key = uid()
            data = self._financial_send(kind, key)
            if not data:
                return ''
            self._update(dict(request_key=key, pages=self.pages+1))
            c._event('Sent '+kind, key, digest(data))
            return data
        check(kind in xml.VERIFY or (self.verified_at and c.enabled and run.scope == 'masters'))
        key = uid()
        data = xml.query(kind, key, self.version, c.app_owner_id, c.page_size, self.iterator)
        self._update(dict(request_key=key, pages=self.pages+1))
        c._event('Sent '+kind, key, digest(data))
        return data

    def _receive(self, args):
        c, run = self.connection_id, self.run_id
        check(not args['hresult'], 'SDK transport error')
        data = args['response']
        msg = xml.messages(data)
        if self._set_error(msg,data):
            return -1
        if run.current_query=='Cleanup' and not len(msg):
            return self._financial_receive(msg,data)
        check(len(msg) == 1)
        rs = msg[0]
        key = rs.get('requestID')
        check(key)
        if key != self.request_key:
            event = self.env['gt.qbd.event'].search([('run_id','=',run.id), ('correlation','=',key),
                                                    ('progress','>',0)], limit=1)
            if event and event.payload_hash != digest(data) and run.invoice_job_id:
                run.invoice_job_id._issue('duplicate_conflict')
                if run.state=='running':
                    self._fail('Conflicting acknowledgement')
                return -1
            check(event and event.payload_hash == digest(data))
            return event.progress
        kind = run.current_query
        if run.scope=='invoices' and kind not in xml.VERIFY:
            return self._financial_receive(msg,data)
        check(run.state == 'running' and rs.tag == kind+'QueryRs' and 'statusMessage' in rs.attrib)
        check(not (rs.text or '').strip() and set(rs.attrib) <= {
            'statusCode','statusMessage','statusSeverity','requestID','iteratorID','iteratorRemainingCount','retCount'})
        code, severity = rs.get('statusCode'), rs.get('statusSeverity')
        check(severity not in ('Warn', 'Warning'), 'Warning requires review')
        check(severity == 'Info' and (code == '0' or (code == '1' and not len(rs) and kind in xml.MASTERS)),
              'QuickBooks rejected query')
        order = xml.VERIFY + (list(xml.MASTERS) if run.scope == 'masters' else [])
        if run.scope=='invoices':
            order = order + [('Reference' if run.purpose=='Search' else run.purpose)]
        index = order.index(kind)
        if kind in xml.VERIFY:
            check(len(rs) == 1 and rs[0].tag == kind+'Ret')
            self._verify(kind, rs[0])
            index += 1
        else:
            check(c.enabled and self.verified_at)
            if self._page(kind, rs):
                index += 1
        progress = 12*index if run.scope=='invoices' else max(1, 100*index//len(order))
        self._update(dict(request_key=False))
        c._event('Received '+kind, key, digest(data), progress)
        if progress == 100:
            run._update(dict(state='completed', finished_at=now(), current_query=False))
            vals = dict(last_completed=now(), last_error=False, pending_review=run.scope == 'verification')
            if run.scope == 'masters':
                vals['last_refresh'] = now()
            c._update(vals)
        else:
            run._update(dict(current_query=order[index]))
        return progress

    def _verify(self, kind, node):
        c = self.connection_id
        if kind == 'Host':
            product = scalar(node, 'ProductName')
            major, minor = scalar(node, 'MajorVersion'), scalar(node, 'MinorVersion')
            versions = node.findall('SupportedQBXMLVersion')
            supported = [e.text for e in versions if re.fullmatch(r'\d{1,2}\.\d', e.text or '')]
            selected = next((v for v in ('13.0','8.0') if v in supported and float(v) <= self.maximum), None)
            check(selected and scalar(node, 'Country') == 'US' and 'Enterprise' in product
                  and 'QuickBooks' in product and re.search(r'\b(24\.0|2024)\b', product)
                  and major.isdigit() and minor.isdigit(), 'Unsupported US Enterprise release or SDK')
            self._update(dict(version=selected))
            c._update(dict(host_info=dict(product=product, major=major, minor=minor, versions=supported),
                           negotiated_qbxml_version=selected))
        elif kind == 'Company':
            extensions = [e for e in node.findall('DataExtRet') if scalar(e, 'DataExtName') == 'FileID']
            check(len(extensions) == 1 and xml.guid(scalar(extensions[0], 'OwnerID')) == xml.guid(c.app_owner_id)
                  and xml.guid(scalar(extensions[0], 'DataExtValue')) == xml.guid(c.app_file_id)
                  and scalar(node, 'CompanyName') == c.expected_name
                  and (not c.remote_company_name or c.remote_company_name == c.expected_name),
                  'Company identity mismatch')
        else:
            multi = scalar(node, 'MultiCurrencyPreferences/IsMultiCurrencyOn', False)
            home = scalar(node, 'MultiCurrencyPreferences/HomeCurrencyRef/FullName', False)
            check(multi == 'false' and c.company_id.currency_id.name == 'USD'
                  and (home in ('USD','US Dollar','United States Dollar') or
                       (not home and c._fresh(c.evidence_at))), 'Verify USD and disable multicurrency')
            identity = digest(xml.guid(c.app_file_id))
            check(not c.verified_company_identity or c.verified_company_identity == identity,
                  'Company identity mismatch')
            check(c._verify_identity(identity, 'US','USD','Enterprise','24.0'))
            closing = scalar(node, 'AccountingPreferences/ClosingDate', False)
            cutoff = date.fromisoformat(closing) if closing else c.manual_date if c._fresh(c.evidence_at) else False
            source = 'remote' if closing else 'manager' if c._fresh(c.evidence_at) else False
            vals = dict(remote_company_name=c.expected_name, detected_closing_date=cutoff,
                        closing_date_verified_at=(now() if closing else c.evidence_at) if source else False,
                        closing_date_source=source, sales_tax=node.find('SalesTaxPreferences') is not None)
            if cutoff != c.detected_closing_date:
                vals['mapping_revision'] = c.mapping_revision+1
            c._update(vals)
            self._update(dict(verified_at=now()))
            c._event('Period '+(source or 'unavailable'))

    def _page(self, kind, rs):
        c, run = self.connection_id, self.run_id
        left = 0
        iterator = False
        if kind in xml.PAGED:
            left = int(rs.get('iteratorRemainingCount', '0' if not len(rs) and not self.iterator else '-1'))
            check(0 <= left <= 100000 and len(rs) <= c.page_size and (not left or len(rs)))
            if left or self.iterator:
                iterator = xml.guid(rs.get('iteratorID',''))
                check(not self.iterator or (iterator == self.iterator and self.remaining == left+len(rs) and len(rs)))
        else:
            check('iteratorID' not in rs.attrib and 'iteratorRemainingCount' not in rs.attrib)
            check(len(rs) <= 2000 and int(rs.get('retCount', str(len(rs)))) == len(rs))
        rows = [xml.record(kind, e) for e in rs]
        ids = [r['remote_list_id'] for r in rows]
        check(len(ids) == len(set(ids)))
        categories = [xml.MASTERS[kind]] if kind != 'Item' else ['item','sales_tax_item','sales_tax_group']
        domain = [('connection_id','=',c.id),('record_type','in',categories)]
        model = self.env['gt.qbd.remote.record']
        existing = {r.remote_list_id:r for r in model.search(domain+[('remote_list_id','in',ids)])}
        create, unchanged, changed = [], [], 0
        stamp = dict(last_verified_at=now(), seen_run_id=run.id)
        for row in rows:
            old = existing.get(row['remote_list_id'])
            if not old:
                create.append(dict(row, **stamp, connection_id=c.id, company_id=c.company_id.id))
            else:
                check(old.seen_run_id != run and old.record_type == row['record_type'])
                if any(old[k] != v for k,v in row.items()):
                    old._update(dict(row, **stamp))
                    changed += 1
                else:
                    unchanged.append(old.id)
        if create:
            model._insert(create)
        if unchanged:
            model.browse(unchanged)._update(stamp)
        c._review_mappings(model.browse([r.id for r in existing.values()]))
        if not left:
            absent = domain + [('remote_active', '=', True), ('seen_run_id', '!=', run.id)]
            while missing := model.search(absent, limit=500, order='id'):
                missing._update(dict(remote_active=False))
                c._review_mappings(missing)
                missing.flush_recordset(['remote_active'])
        run._update(dict(created_count=run.created_count+len(create), updated_count=run.updated_count+changed,
                         unchanged_count=run.unchanged_count+len(unchanged)))
        self._update(dict(iterator=iterator if left else False, remaining=left))
        return not left
