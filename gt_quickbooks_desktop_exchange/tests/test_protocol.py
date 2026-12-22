from datetime import timedelta
from lxml import etree as X

from odoo import fields
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import HttpCase, tagged

from .. import codec as xml
from ..models.foundation import digest, uid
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
    def test_http(self):
        env = self.env(su=True)
        env['ir.config_parameter'].set_param('gt_qbd.origin',self.base_url())
        c = env['gt.qbd.connection'].create(dict(name='HTTP', expected_name='Synthetic'))
        password = c.action_rotate()['params']['message']
        c.action_verify()

        def call(name, **args):
            reply = self.url_open(xml.PATH, data=envelope(name,args),
                headers={'Content-Type':'text/xml; charset=utf-8','SOAPAction':'"'+xml.NS+name+'"'})
            self.assertEqual(reply.status_code,200)
            return xml.parse(reply.content)[0][0][0]

        self.assertEqual(call('serverVersion').text,'2.0')
        ticket = call('authenticate',strUserName=c.qbwc_username,strPassword=password)[0].text
        for body,progress in zip((HOST,company(c),PREFS),('33','66','100')):
            query = call('sendRequestXML',ticket=ticket,**CAPS).text
            self.assertEqual(call('receiveResponseXML',ticket=ticket,response=response(query,body),
                                  hresult='',message='').text,progress)
        self.assertEqual(call('closeConnection',ticket=ticket).text,'Closed')
        c.invalidate_recordset()
        self.assertTrue(c.pending_review)
        self.assertFalse(c.enabled)
        bad = self.url_open(xml.PATH+'?db=wrong',data=envelope('serverVersion',{}),
                            headers={'Content-Type':'text/xml','SOAPAction':xml.NS+'serverVersion'})
        self.assertEqual(bad.status_code,500)
        self.assertIn(b'Fault',bad.content)
