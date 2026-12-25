import logging
from threading import Event
from datetime import timedelta
from lxml import etree as X

from odoo import fields
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import HttpCase, tagged
from odoo.tests.common import JsonRpcException, new_test_user

from .. import codec as xml
from ..models.foundation import PREFIX, digest, uid
from .common import ExchangeCase

SOAP = xml.SOAP['text/xml']


def envelope(name, args, soap=SOAP):
    root = X.Element('{%s}Envelope' % soap)
    op = X.SubElement(X.SubElement(root,'{%s}Body' % soap), '{%s}%s' % (xml.NS,name))
    for k,v in args.items():
        X.SubElement(op,'{%s}%s' % (xml.NS,k)).text = str(v)
    return X.tostring(root)


def response(query, body='', code='0', severity='Info', **attrs):
    rq = xml.parse(query, True)[0][0]
    root = X.Element('QBXML')
    rs = X.SubElement(X.SubElement(root,'QBXMLMsgsRs'), rq.tag[:-2]+'Rs',
                      requestID=rq.get('requestID'), statusCode=code, statusMessage='Synthetic',
                      statusSeverity=severity, **attrs)
    rs.extend(X.fromstring('<rows>'+body+'</rows>'))
    return X.tostring(root, encoding='unicode')


HOST = """<HostRet><ProductName>QuickBooks Enterprise Solutions 24.0</ProductName>
<MajorVersion>34</MajorVersion><MinorVersion>1</MinorVersion><Country>US</Country>
<SupportedQBXMLVersion>8.0</SupportedQBXMLVersion><SupportedQBXMLVersion>13.0</SupportedQBXMLVersion></HostRet>"""
PREFS = """<PreferencesRet><AccountingPreferences><ClosingDate>2020-01-01</ClosingDate></AccountingPreferences>
<MultiCurrencyPreferences><IsMultiCurrencyOn>false</IsMultiCurrencyOn>
<HomeCurrencyRef><FullName>USD</FullName></HomeCurrencyRef></MultiCurrencyPreferences>
<SalesTaxPreferences/></PreferencesRet>"""
CAPS = dict(strHCPResponse='',strCompanyFileName='',qbXMLCountry='US',qbXMLMajorVers='16',qbXMLMinorVers='0')


def company(c):
    return f"""<CompanyRet><CompanyName>Synthetic</CompanyName><DataExtRet>
    <OwnerID>{xml.guid(c.app_owner_id)}</OwnerID><DataExtName>FileID</DataExtName>
    <DataExtType>STR255TYPE</DataExtType><DataExtValue>{xml.guid(c.app_file_id)}</DataExtValue>
    </DataExtRet></CompanyRet>"""


def row(name, key, extra='', active='true'):
    return f"""<{name}Ret><ListID>{key}</ListID><EditSequence>1</EditSequence>
    <Name>{key}</Name><IsActive>{active}</IsActive>{extra}</{name}Ret>"""


@tagged('post_install','-at_install')
class TestTransport(HttpCase):
    def test_rpc_and_download_isolation(self):
        env = self.env(su=True)
        env['ir.config_parameter'].set_str('gt_qbd.origin', self.base_url())
        other = env['res.company'].create({'name': 'RPC second company'})
        model = 'gt.qbd.connection'
        local = env[model].create({'name': 'RPC local'})
        foreign = env[model].with_company(other).create({'name': 'RPC foreign'})
        password = local.action_rotate()['params']['message']
        foreign.action_rotate()
        original = foreign.credential_digest

        def rpc(method, args, **kwargs):
            return self.make_jsonrpc_request('/web/dataset/call_kw', {
                'model': model, 'method': method, 'args': args, 'kwargs': kwargs})

        for role in ('manager', 'viewer'):
            user = new_test_user(env, login='qbd_rpc_' + role, groups=PREFIX + role,
                                 company_id=local.company_id.id, company_ids=[(6, 0, local.company_id.ids)])
            self.authenticate(user.login, user.login)
            self.assertEqual(rpc('read', [local.ids, ['name']])[0]['name'], local.name)
            for method, args, kwargs in [
                ('read', [local.ids, ['credential_digest']], {}),
                ('read', [foreign.ids, ['name']], {}),
                ('action_diagnostics', [foreign.ids], {}),
                ('action_rotate', [foreign.ids], {'context': {'allowed_company_ids': other.ids}}),
                ('action_download', [foreign.ids], {}),
                ('dashboard', [local.company_id.id, foreign.id], {}),
            ]:
                expected = 'ValidationError' if method == 'dashboard' else 'AccessError'
                with self.subTest(role=role, method=method), self.assertRaisesRegex(JsonRpcException, expected):
                    rpc(method, args, **kwargs)
            for ref in (foreign.id, 2147483647, 2147483648):
                self.assertEqual(self.url_open(f'{xml.PATH}/{ref}/configuration.qwc').status_code, 404)
            path = f'{xml.PATH}/{local.id}/configuration.qwc'
            if role == 'manager':
                self.assertEqual(rpc('action_download', [local.ids])['url'], path)
                reply = self.url_open(path)
                self.assertEqual(reply.status_code, 200)
                self.assertIn('no-store', reply.headers['Cache-Control'])
                self.assertEqual(X.fromstring(reply.content).findtext('UserName'), local.qbwc_username)
                self.assertNotIn(password.encode(), reply.content)
                self.assertNotIn(local.credential_digest.encode(), reply.content)
            else:
                self.assertEqual(self.url_open(path).status_code, 404)
                with self.assertRaisesRegex(JsonRpcException, 'AccessError'):
                    rpc('action_rotate', [local.ids])
        foreign.invalidate_recordset()
        self.assertEqual(foreign.credential_digest, original)

    def test_http(self):
        env = self.env(su=True)
        env['ir.config_parameter'].set_str('gt_qbd.origin',self.base_url())
        c = env['gt.qbd.connection'].create(dict(name='HTTP', expected_name='Synthetic'))
        password = c.action_rotate()['params']['message']
        c.action_verify()

        def call(name, **args):
            reply = self.url_open(xml.PATH, data=envelope(name,args),
                headers={'Content-Type':'text/xml; charset=utf-8','SOAPAction':'"'+xml.NS+name+'"'})
            self.assertEqual(reply.status_code,200)
            return xml.parse(reply.content)[0][0][0]

        self.assertEqual(call('serverVersion').text,'2.0')
        seen = []
        request_logged = Event()

        class Monitor(logging.Handler):
            def emit(self, record):
                message = record.getMessage()
                seen.append(message)
                if record.name == 'odoo.http.server' and xml.PATH in message:
                    request_logged.set()

        logger = logging.getLogger('odoo')
        monitor = Monitor()
        logger.addHandler(monitor)
        try:
            ticket = call('authenticate',strUserName=c.qbwc_username,strPassword=password)[0].text
            # The HTTP worker can log completion just after the client reads
            # the response. Keep monitoring until the access record arrives.
            self.assertTrue(request_logged.wait(5), 'Missing connector access log')
        finally:
            logger.removeHandler(monitor)
        self.assertFalse(any(password in line or ticket in line for line in seen))
        self.assertTrue(seen)
        for body,progress in zip((HOST,company(c),PREFS),('33','66','100')):
            query = call('sendRequestXML',ticket=ticket,**CAPS).text
            self.assertEqual(call('receiveResponseXML',ticket=ticket,response=response(query,body),
                                  hresult='',message='').text,progress)
        self.assertEqual(call('closeConnection',ticket=ticket).text,'Closed')
        c.invalidate_recordset()
        self.assertTrue(c.pending_review)
        self.assertFalse(c.enabled)
        def call12(name, **args):
            soap = xml.SOAP['application/soap+xml']
            reply = self.url_open(xml.PATH, data=envelope(name,args,soap),
                headers={'Content-Type': f'application/soap+xml; charset=utf-8; action="{xml.NS}{name}"'})
            self.assertEqual(reply.status_code,200)
            return xml.parse(reply.content)[0][0][0]

        c.action_confirm()
        c.action_refresh()
        ticket = call12('authenticate',strUserName=c.qbwc_username,strPassword=password)[0].text
        bodies = [HOST,company(c),PREFS,row('Account','Sales','<AccountType>Income</AccountType>'),
                  row('Customer','CustomerA'),row('ItemService','ServiceA',
                  '<SalesOrPurchase><AccountRef><ListID>Sales</ListID></AccountRef></SalesOrPurchase>'),
                  row('SalesTaxCode','Taxable','<IsTaxable>true</IsTaxable>'),
                  row('PaymentMethod','Cash','<PaymentMethodType>Cash</PaymentMethodType>'),
                  row('StandardTerms','Net30','<StdDueDays>30</StdDueDays>')]
        for i, body in enumerate(bodies,1):
            query = call12('sendRequestXML',ticket=ticket,**CAPS).text
            attrs = dict(iteratorRemainingCount='0') if i in (5,6) else {}
            result = call12('receiveResponseXML',ticket=ticket,response=response(query,body,**attrs),
                            hresult='',message='')
            self.assertEqual(int(result.text),100*i//9)
        self.assertEqual(call12('closeConnection',ticket=ticket).text,'Closed')
        c.invalidate_recordset()
        self.assertEqual(c.run_id.created_count,6)
        self.assertEqual(c.run_id.state,'completed')
        bad = self.url_open(xml.PATH+'?db=wrong',data=envelope('serverVersion',{}),
                            headers={'Content-Type':'text/xml','SOAPAction':xml.NS+'serverVersion'})
        self.assertEqual(bad.status_code,500)
        self.assertIn(b'Fault',bad.content)


@tagged('post_install','-at_install')
class TestProtocol(ExchangeCase):
    def setUp(self):
        super().setUp()
        self.conn.action_suspend()
        self.c, self.pw = self.connection('Synthetic', False)
        self.c.write(dict(expected_name='Synthetic'))
        self.c.action_verify()
        self.model = self.env['gt.qbd.connection']
        self.env['ir.config_parameter'].set_str('gt_qbd.origin','https://connector.example.com')

    def login(self, password=None, user=None, source='local'):
        return self.model._callback('authenticate',dict(strUserName=user or self.c.qbwc_username,
            strPassword=password or self.pw),source)

    def begin(self):
        self.ticket, selector = self.login()
        self.assertTrue(self.ticket)
        self.assertEqual(selector,'')
        self.session = self.env['gt.qbd.session'].search([('run_id','=',self.c.run_id.id)])

    def call(self, op, **args):
        return self.model._callback(op,dict(ticket=self.ticket,**args),'local')

    def send(self):
        return self.call('sendRequestXML',**CAPS)

    def receive(self, data, hresult=''):
        return self.call('receiveResponseXML',response=data,hresult=hresult,message='private')

    def step(self, body, **attrs):
        data = response(self.send(),body,**attrs)
        self.assertGreater(self.receive(data),0)
        return data

    def verify(self):
        self.begin()
        self.step(HOST)
        self.step(company(self.c))
        self.step(PREFS)

    def enroll(self):
        self.verify()
        self.assertTrue(self.c.pending_review)
        self.assertEqual(self.c.health,'Awaiting confirmation')
        self.c.action_confirm()
        self.assertTrue(self.c.enabled)

    def scan(self, rename='First', active='true'):
        self.as_user(self.c,self.operator).action_refresh()
        self.verify()
        self.step(row('Account','Sales','<AccountType>Income</AccountType>'))
        iterator = xml.guid(uid())
        data = self.step(row('Customer','A',f'<FullName>{rename}</FullName>',active),
                         iteratorID=iterator,iteratorRemainingCount='1')
        count = self.c.run_id.created_count
        self.assertGreater(self.receive(data),0)
        self.assertEqual(self.c.run_id.created_count,count)
        query = self.send()
        self.assertEqual(xml.parse(query,True)[0][0].get('iteratorID'),iterator)
        self.assertGreater(self.receive(response(query,row('Customer','B'),
            iteratorID=iterator,iteratorRemainingCount='0')),0)
        self.step(row('ItemService','Work','<SalesAndPurchase><IncomeAccountRef><ListID>Sales</ListID>'
            '</IncomeAccountRef></SalesAndPurchase>')+row('ItemSalesTax','Tax','<TaxRate>5</TaxRate>'),
            iteratorRemainingCount='0')
        self.step(row('SalesTaxCode','Code','<IsTaxable>true</IsTaxable>'))
        self.step(row('PaymentMethod','Cash','<PaymentMethodType>Cash</PaymentMethodType>'))
        last = self.step(row('StandardTerms','Net','<StdDueDays>30</StdDueDays>'))
        self.assertEqual(self.receive(last),100)
        self.assertEqual(self.c.run_id.state,'completed')
        self.records = {r.remote_list_id:r for r in self.env['gt.qbd.remote.record'].search([
            ('connection_id','=',self.c.id)])}
        self.assertEqual(len(self.records),8)
        self.assertFalse(self.as_user(self.env['gt.qbd.remote.record'],self.other).search([
            ('connection_id','=',self.c.id)]))

    def test_discovery(self):
        self.enroll()
        self.scan()
        self.assertEqual(self.c.run_id.created_count,8)
        self.assertEqual(self.c.health,'Recently verified')
        self.assertEqual(self.c.period_status,'Verified cutoff')
        self.assertTrue(self.c.last_refresh)
        self.assertEqual(self.records['Tax'].record_type,'sales_tax_item')
        self.assertEqual(self.records['Net'].details['StdDueDays'],'30')
        self.assertEqual(self.records['Cash'].details['PaymentMethodType'],'Cash')
        mappings = self.env['gt.qbd.mapping']
        for kind, key, local, remote in [
                ('customer','partner_id',self.partner_a,'A'), ('item','product_id',self.product_a,'Work'),
                ('receivable_account','account_id',self.company_data['default_account_receivable'],'Sales')]:
            m = self.env['gt.qbd.mapping'].create(dict(connection_id=self.c.id, mapping_type=kind,
                remote_record_id=self.records[remote].id, **{key:local.id}))
            if kind == 'receivable_account':
                with self.assertRaises(ValidationError):
                    m.action_approve()
                continue
            with self.assertRaises(AccessError):
                self.as_user(m,self.operator).action_approve()
            with self.assertRaises(AccessError):
                m.write(dict(state='approved'))
            self.as_user(m,self.manager).action_approve()
            mappings |= m
        old = self.records['A']
        self.scan('Renamed')
        self.assertEqual(self.records['A'],old)
        self.assertEqual(old.remote_full_name,'Renamed')
        self.assertEqual(self.c.run_id.unchanged_count,7)
        self.assertEqual(mappings.mapped('state'),['approved','approved'])
        self.scan('Renamed','false')
        self.assertEqual(mappings[0].state,'invalid')
        self.assertFalse(old.remote_active)

    def test_interruption(self):
        self.enroll()
        self.scan()
        self.c.action_refresh()
        self.verify()
        self.step(row('Account','Sales','<AccountType>Income</AccountType>'))
        self.step(row('Customer','C'),iteratorID=xml.guid(uid()),iteratorRemainingCount='2')
        self.call('closeConnection')
        self.assertEqual(self.c.run_id.state,'failed')
        self.assertTrue(self.records['A'].remote_active)
        self.c.action_refresh()
        self.verify()
        self.step('',code='1')
        self.assertFalse(self.records['Sales'].remote_active)
        query = self.send()
        self.assertEqual(xml.parse(query,True)[0][0].get('iterator'),'Start')
        self.assertEqual(self.receive(response(query,'<CustomerRet/>',iteratorRemainingCount='0')),-1)
        self.assertTrue(self.records['A'].remote_active)

    def test_auth(self):
        self.assertEqual(self.login('bad'),['','nvu'])
        self.assertEqual(self.login(user='missing'),['','nvu'])
        self.begin()
        self.assertFalse(self.c.last_verified_at)
        self.assertTrue(self.c.last_auth)
        self.assertEqual(self.session.ticket_hash,digest(self.ticket))
        self.assertEqual(self.login(),['','busy'])
        self.assertEqual(self.c.health,'Active session')
        self.c.action_rotate()
        with self.assertRaises(ValueError):
            self.send()
        self.c.action_suspend()
        self.assertEqual(self.login(),['','nvu'])

    def test_limit(self):
        for _ in range(10):
            self.assertTrue(self.env['gt.qbd.limit']._allowed('local'))
        self.assertEqual(self.login(),['','nvu'])

    def test_expired(self):
        self.begin()
        self.session._update(dict(last_activity_at=fields.Datetime.now()-timedelta(minutes=6)))
        with self.assertRaises(ValueError):
            self.send()
        self.assertEqual(self.login(),['','none'])
        self.assertEqual(self.c.run_id.state,'failed')

    def test_completion(self):
        self.verify()
        self.assertEqual(self.c.negotiated_qbxml_version,'13.0')
        self.assertEqual(str(self.c.detected_closing_date),'2020-01-01')
        self.assertEqual(self.login(),['','none'])
        for _ in range(2):
            self.assertEqual(self.call('closeConnection'),'Closed')
        self.assertNotIn(self.ticket,str(self.c.run_id.events.read(['name','payload_hash','correlation'])))

    def test_wrong_file(self):
        self.begin()
        self.step(HOST)
        self.assertEqual(self.receive(response(self.send(),company(self.conn))),-1)
        self.assertEqual(self.c.state,'suspended')
        self.assertFalse(self.c.verified_company_identity)

    def test_missing_marker(self):
        self.begin()
        self.step(HOST)
        self.assertEqual(self.receive(response(self.send(),'<CompanyRet/>')),-1)
        self.assertEqual(self.c.state,'suspended')

    def test_conflict(self):
        self.begin()
        data = self.step(HOST)
        self.assertEqual(self.receive(data.replace('34','35')),-1)

    def test_order(self):
        self.begin()
        self.send()
        self.assertFalse(self.send())
        self.assertEqual(self.c.run_id.state,'failed')

    def test_hresult(self):
        self.begin()
        self.send()
        self.assertEqual(self.receive('','0x80040400'),-1)
        self.assertEqual(self.call('getLastError'),'SDK transport error')

    def test_error(self):
        self.begin()
        self.assertEqual(self.call('connectionError',hresult='error',message='private'),'DONE')
        self.assertNotIn('private',self.call('getLastError'))

    def test_rejections(self):
        for kind in ('country','edition','sdk','type','key','status','foreign'):
            with self.subTest(kind=kind):
                if self.c.state == 'suspended':
                    self.c.action_verify()
                self.begin()
                if kind == 'foreign':
                    self.step(HOST)
                    self.step(company(self.c))
                    data = response(self.send(),PREFS.replace('USD','EUR'))
                else:
                    data = response(self.send(),HOST)
                    a,b = {'country':('US','CA'),'edition':('Enterprise','Pro'),
                        'sdk':('SupportedQBXMLVersion','UnknownVersion'),'type':('HostQueryRs','ItemQueryRs'),
                        'key':(self.session.request_key,uid()),'status':('statusCode="0"','statusCode="999"')}[kind]
                    data = data.replace(a,b)
                self.assertEqual(self.receive(data),-1)
                self.assertEqual(self.c.state,'suspended')

    def test_qwc(self):
        with self.assertRaises(AccessError):
            self.as_user(self.c,self.operator)._configuration()
        manager = self.as_user(self.c,self.manager)
        view = manager.action_setup()['views'][0][0]
        self.assertTrue(manager.get_view(view_id=view,view_type='form')['arch'])
        config = self.as_user(self.c,self.manager)._configuration()
        self.assertEqual(config,self.c._configuration())
        for value in (self.pw,self.c.credential_digest):
            self.assertNotIn(value.encode(),config)
        root = xml.parse(config)
        self.assertEqual(root.findtext('OwnerID'),xml.guid(self.conn.app_owner_id))
        self.assertNotEqual(self.c.app_file_id,self.conn.app_file_id)
        self.assertEqual(root.findtext('AppURL'),'https://connector.example.com'+xml.PATH)

    def test_evidence(self):
        self.c.action_suspend()
        self.c.write(dict(evidence='Review 17',confirmed_open=True))
        self.c.action_attest()
        self.c.action_verify()
        self.begin()
        self.step(HOST)
        self.step(company(self.c))
        self.step(PREFS.replace('<ClosingDate>2020-01-01</ClosingDate>',''))
        self.assertEqual(self.c.closing_date_source,'manager')
        today = fields.Date.today()
        self.c._check_date(today)
        self.c.write(dict(configured_closing_date=today))
        for value in (today,today-timedelta(days=1)):
            with self.assertRaises(ValidationError):
                self.c._check_date(value)
        self.c._update(dict(closing_date_verified_at=fields.Datetime.now()-timedelta(hours=2)))
        with self.assertRaises(ValidationError):
            self.c._check_date(today+timedelta(days=1))

    def test_xml(self):
        for soap in xml.SOAP.values():
            args = dict(strUserName='a&b',strPassword='<x>')
            data = envelope('authenticate',args,soap)
            self.assertEqual(xml.decode(data,soap,xml.NS+'authenticate')[1],args)
            for raw in (data.replace(soap.encode(),b'wrong'),data.replace(b'authenticate',b'write'),
                        data.replace(b'strPassword',b'strUserName')):
                with self.assertRaises(ValueError):
                    xml.decode(raw,soap,xml.NS+'authenticate')
        for bad in [b'<!DOCTYPE x><x/>',b'<!DOCTYPE x [<!ENTITY a SYSTEM "file:///x">]><x>&a;</x>',
                    b'<!DOCTYPE x [<!ENTITY a "x"><!ENTITY b "&a;&a;">]><x>&b;</x>',
                    b'<a>'*40+b'</a>'*40,b'x'*(xml.LIMIT+1),b'<wrong>',b'\xff']:
            with self.assertRaises((ValueError,X.XMLSyntaxError)):
                xml.parse(bad)
        with self.assertRaises(ValueError):
            xml.query('InvoiceAdd','key','8.0',uid(),100)


    def test_mapping_policy(self):
        self.enroll()
        self.scan()
        for kind, key, local, remote, changes in [
            ('item','product_id',self.product_a,'Work',[dict(kind='ItemInventoryRet')]),
            ('customer','partner_id',self.partner_a,'A',[dict(CurrencyRef='EUR'),dict(ParentRef='other')]),
            ('tax_code','tax_id',self.tax_sale_a,'Code',[dict(IsTaxable='false')]),
        ]:
            record = self.records[remote]
            original = record.details
            vals = dict(connection_id=self.c.id, mapping_type=kind, remote_record_id=record.id, **{key:local.id})
            draft = self.env['gt.qbd.mapping'].create(vals)
            for change in changes:
                record._update(dict(details=dict(original,**change)))
                with self.assertRaises(ValidationError):
                    draft.action_approve()
            record._update(dict(details=original))
            if kind == 'customer':
                record._update(dict(last_verified_at=fields.Datetime.now()-timedelta(days=1)))
                with self.assertRaises(ValidationError):
                    draft.action_approve()
                record._update(dict(last_verified_at=fields.Datetime.now(),remote_active=False))
                with self.assertRaises(ValidationError):
                    draft.action_approve()
                record._update(dict(remote_active=True))
                draft.action_approve()
                other = self.env['gt.qbd.mapping'].create(dict(vals,partner_id=self.partner_b.id))
                with self.assertRaises(ValidationError):
                    other.action_approve()
                self.assertIn(self.partner_a.id, other.local_domain[0][2])

    def test_period_missing(self):
        self.begin()
        self.step(HOST)
        self.step(company(self.c))
        self.step(PREFS.replace('<ClosingDate>2020-01-01</ClosingDate>',''))
        self.assertFalse(self.c.closing_date_source)
        with self.assertRaises(ValidationError):
            self.c._check_date(fields.Date.today())
        self.c.action_confirm()
        revision = self.c.mapping_revision
        self.c.action_refresh()
        self.verify()
        self.assertGreater(self.c.mapping_revision,revision)

    def test_scope(self):
        self.enroll()
        self.c.action_refresh()
        self.verify()
        self.assertFalse(self.as_user(self.c.run_id,self.other).search([('id','=',self.c.run_id.id)]))
        with self.assertRaises(AccessError):
            self.as_user(self.c,self.other).action_refresh()
        self.session._update(dict(generation=-1))
        with self.assertRaises(ValueError):
            self.send()

    def test_suspended(self):
        self.c.action_suspend()
        self.assertEqual(self.login(),['','nvu'])
        self.c.action_verify()
        self.begin()
        self.session._update(dict(revoked=True))
        with self.assertRaises(ValueError):
            self.send()

    def test_no_identity_replacement(self):
        self.enroll()
        previous = self.c.verified_company_identity
        self.c.action_refresh()
        self.begin()
        self.step(HOST)
        self.assertEqual(self.receive(response(self.send(),company(self.conn))),-1)
        self.assertEqual(self.c.verified_company_identity,previous)
        self.assertFalse(self.c.enabled)

    def test_duplicate_marker(self):
        from psycopg2 import IntegrityError
        from odoo.tools import mute_logger
        with mute_logger('odoo.sql_db'), self.assertRaises(IntegrityError), self.cr.savepoint():
            self.c._update(dict(app_file_id=self.conn.app_file_id))
            self.c.flush_recordset()

    def test_bad_iterator(self):
        self.enroll()
        self.c.action_refresh()
        self.verify()
        self.step('',code='1')
        self.step(row('Customer','A'),iteratorID=uid(),iteratorRemainingCount='2')
        data = response(self.send(),row('Customer','B'),iteratorID=uid(),iteratorRemainingCount='1')
        self.assertEqual(self.receive(data),-1)
        self.assertEqual(self.c.run_id.created_count,1)

    def test_invalid_origin(self):
        for host in ('host.example@attacker.example', 'host-.example', 'a'*64+'.example',
                     'example.org/path', 'abc.'*64+'org'):
            self.env['ir.config_parameter'].set_str('gt_qbd.origin','https://'+host)
            with self.assertRaises(ValidationError):
                self.c._configuration()

    def test_missing_file_path(self):
        self.begin()
        request = self.call('sendRequestXML', **dict(CAPS, strCompanyFileName=r'C:\test\A.qbw'))
        self.assertGreater(self.receive(response(request, HOST)), 0)
        self.assertEqual(self.send(), '')
        self.assertEqual(self.c.state, 'suspended')
        self.assertEqual(self.c.run_id.error, 'Company identity mismatch')

    def test_financial_number_format(self):
        from ..invoice_xml import money
        for value in ('1_000.00', '1E3', '1e999999999', '1.001', 'NaN', '１２'):
            with self.assertRaises(ValueError):
                money(value)
        self.assertEqual(money('-100.25'), '-100.25')


    def test_file_changed_mid_scan(self):
        self.enroll()
        self.c.action_refresh()
        self.begin()
        for body in (HOST, company(self.c), PREFS):
            data = self.call('sendRequestXML', **dict(CAPS, strCompanyFileName=r'C:\test\A.qbw'))
            self.assertGreater(self.receive(response(data, body)), 0)
        self.assertEqual(self.call('sendRequestXML', **dict(CAPS, strCompanyFileName=r'C:\test\B.qbw')), '')
        self.assertFalse(self.c.enabled)
        self.assertEqual(self.c.state, 'suspended')
        self.assertEqual(self.c.run_id.error, 'Company identity mismatch')
        issue = self.env['gt.qbd.exception'].search([('connection_id', '=', self.c.id)])
        self.assertEqual(issue.severity, 'high')
        self.assertFalse(self.c.run_id.created_count)

    def test_distributor_refresh(self):
        import time
        start = time.monotonic()
        self.enroll()
        self.c.write({'page_size': 250})
        model = self.env['gt.qbd.remote.record']
        domain = [('connection_id', '=', self.c.id), ('record_type', '=', 'customer')]
        counts = []
        for phase in ('initial', 'interrupted', 'restart'):
            self.c.action_refresh()
            self.verify()
            self.step('', code='1')
            iterator = xml.guid(uid())
            for offset in range(0, 10000, 250):
                body = ''.join(row('Customer', str(i), '<FullName>Client %s %d</FullName>' %
                    ('new' if phase != 'initial' and i % 10 == 0 else 'old', i))
                    for i in range(offset, offset+250))
                previous = self.cr.sql_log_count
                self.step(body, iteratorID=iterator, iteratorRemainingCount=str(9750-offset))
                counts.append(self.cr.sql_log_count - previous)
                if phase == 'interrupted' and offset == 750:
                    break
            if phase == 'interrupted':
                self.call('closeConnection')
                self.assertEqual(self.c.run_id.state, 'failed')
                self.assertEqual(model.search_count(domain + [('remote_active','=',True)]), 10000)
                continue
            for _ in range(4):
                self.step('', code='1')
            self.assertEqual(self.c.run_id.state, 'completed')
            self.assertEqual(model.search_count(domain), 10000)
            if phase == 'initial':
                self.assertEqual(self.c.run_id.created_count, 10000)
            else:
                self.assertEqual(self.c.run_id.created_count, 0)
                self.assertEqual(self.c.run_id.updated_count, 900)
                self.assertEqual(self.c.run_id.unchanged_count, 9100)
        logging.getLogger(__name__).info('Distributor test: %d pages, peak SQL %d per page, %.2fs',
                                         len(counts), max(counts), time.monotonic()-start)
        self.assertLess(max(counts), 125)


    def test_warning_and_file_diagnostics(self):
        self.begin()
        self.assertEqual(self.call('connectionError', hresult='0x80040416', message='secret'), 'DONE')
        self.assertIn('Open the intended company', self.call('getLastError'))
        self.c.action_verify()
        self.begin()
        self.assertEqual(self.receive(response(self.send(), HOST, code='999', severity='Warn')), -1)
        self.assertEqual(self.call('getLastError'), 'Warning requires review')
        self.assertFalse(self.c.pending_review)

    def test_completed_absence_invalidates_once(self):
        self.enroll()
        self.scan()
        mapping = self.env['gt.qbd.mapping'].create(dict(connection_id=self.c.id,
            mapping_type='customer', partner_id=self.partner_a.id, remote_record_id=self.records['A'].id))
        mapping.action_approve()
        self.c.action_refresh()
        self.verify()
        self.step('', code='1')
        self.step('', code='1')
        self.assertEqual(mapping.state, 'invalid')
        self.assertTrue(mapping.invalid_reason)
        self.assertFalse(self.records['A'].remote_active)
        self.assertEqual(len(self.c.run_id.events.filtered(lambda e: e.name == 'Mapping invalidated')), 1)
