"""Strict document/literal QBWC subset. No generic dispatcher or XML templates."""
import re
from uuid import UUID

from lxml import etree as X

NS = 'http://developer.intuit.com/'
SOAP = {'text/xml': 'http://schemas.xmlsoap.org/soap/envelope/',
        'application/soap+xml': 'http://www.w3.org/2003/05/soap-envelope'}
OPS = {
    'serverVersion': '', 'clientVersion': 'strVersion',
    'authenticate': 'strUserName strPassword',
    'connectionError': 'ticket hresult message',
    'sendRequestXML': 'ticket strHCPResponse strCompanyFileName qbXMLCountry qbXMLMajorVers qbXMLMinorVers',
    'receiveResponseXML': 'ticket response hresult message',
    'getLastError': 'ticket', 'closeConnection': 'ticket',
}
LIMIT = 4 * 1024 * 1024
PATH = '/gt_quickbooks_desktop_exchange/qbwc'


def check(ok, reason='Invalid XML structure'):
    if not ok:
        raise ValueError(reason)


def parse(data, qb=False):
    raw = data.encode() if isinstance(data, str) else data
    check(0 < len(raw) <= (LIMIT // 2 if qb else LIMIT))
    raw.decode('utf-8-sig')
    check(b'\x00' not in raw and b'<!DOCTYPE' not in raw)
    check(raw.count(b'<') <= 100000)
    declaration = re.match(br'^(?:\xef\xbb\xbf)?<\?xml\s+([^?]*)\?>', raw)
    if declaration and not qb and b'encoding' in declaration[1]:
        check(re.search(br'''encoding\s*=\s*["']utf-8["']''', declaration[1], re.I))
    parser = X.XMLParser(resolve_entities=False, no_network=True, load_dtd=False,
                         huge_tree=False, encoding='utf-8')
    parser.feed(raw)
    root = parser.close()
    check(not root.getroottree().docinfo.doctype and root.getnext() is None)
    pi = root.getprevious()
    if pi is not None:
        check(qb and pi.getprevious() is None and getattr(pi, 'target', '') == 'qbxml'
              and re.fullmatch(r'version="[0-9]{1,2}\.[0-9]"', pi.text))
    depth = 0
    for i, (event, node) in enumerate(X.iterwalk(root, events=('start', 'end'))):
        depth += 1 if event == 'start' else -1
        check(i < 100000 and depth <= 32 and isinstance(node.tag, str)
              and not (node.tail or '').strip() and (not len(node) or not (node.text or '').strip()))
    return root


def decode(data, soap, action):
    root = parse(data)
    s, n = '{%s}' % soap, '{%s}' % NS
    check(root.tag == s+'Envelope' and len(root) in (1, 2))
    if len(root) == 2:
        check(root[0].tag == s+'Header' and not len(root[0]))
    body = root[-1]
    check(body.tag == s+'Body' and len(body) == 1)
    op = body[0]
    name = X.QName(op).localname
    check(name in OPS and op.tag == n+name and all(not e.attrib for e in root.iter()))
    check(action == NS+name or (not action and soap == SOAP['application/soap+xml']))
    keys = OPS[name].split()
    values = {}
    for child in op:
        key = X.QName(child).localname
        check(child.tag == n+key and key in keys and not len(child))
        keys = keys[keys.index(key)+1:]
        values[key] = child.text or ''
    for key in OPS[name].split():
        if key in ('ticket', 'strUserName', 'strPassword', 'strVersion', 'qbXMLMajorVers', 'qbXMLMinorVers'):
            check(key in values)
        values.setdefault(key, '')
        if key in ('qbXMLMajorVers', 'qbXMLMinorVers'):
            check(re.fullmatch(r'-?[0-9]{1,9}',values[key]))
        check(len(values[key]) <= (LIMIT // 2 if key in ('response','strHCPResponse') else 1024))
    return name, values


def encode(soap, name=None, result=None):
    root = X.Element('{%s}Envelope' % soap, nsmap={'soap': soap})
    body = X.SubElement(root, '{%s}Body' % soap)
    if name:
        wrapper = X.SubElement(body, '{%s}%sResponse' % (NS, name), nsmap={None: NS})
        value = X.SubElement(wrapper, name+'Result')
        if name == 'authenticate':
            for item in result:
                X.SubElement(value, 'string').text = item
        else:
            value.text = str(result)
    else:
        fault = X.SubElement(body, '{%s}Fault' % soap)
        if soap == SOAP['text/xml']:
            X.SubElement(fault, 'faultcode').text = 'soap:Client'
            X.SubElement(fault, 'faultstring').text = 'Invalid connector request'
        else:
            def part(tag, key):
                return X.SubElement(X.SubElement(fault, '{%s}%s' % (soap, tag)), '{%s}%s' % (soap, key))
            part('Code', 'Value').text = 'soap:Sender'
            reason = part('Reason', 'Text')
            reason.set('{http://www.w3.org/XML/1998/namespace}lang', 'en')
            reason.text = 'Invalid connector request'
    return X.tostring(root, encoding='UTF-8', xml_declaration=True)


VERIFY = ['Host', 'Company', 'Preferences']
MASTERS = {'Account': 'account', 'Customer': 'customer', 'Item': 'item',
           'SalesTaxCode': 'sales_tax_code', 'PaymentMethod': 'payment_method', 'Terms': 'payment_term'}
PAGED = ('Customer', 'Item')
FIELDS = {
    'Customer': 'FullName ParentRef CurrencyRef TermsRef SalesTaxCodeRef ItemSalesTaxRef JobStatus PriceLevelRef',
    'Account': 'FullName ParentRef CurrencyRef AccountType AccountNumber SpecialAccountType',
    'Item': 'FullName SalesOrPurchase SalesAndPurchase SalesTaxCodeRef TaxRate UnitOfMeasureSetRef',
    'SalesTaxCode': 'IsTaxable', 'PaymentMethod': 'PaymentMethodType',
    'Terms': 'StdDueDays StdDiscountDays DiscountPct DayOfMonthDue DueNextMonthDays DiscountDayOfMonth',
}


def guid(value):
    return '{' + str(UUID(value)).upper() + '}'


def query(kind, key, version, owner, size, iterator=None):
    check(kind in VERIFY or kind in MASTERS)
    check(version in ('8.0', '13.0') and 1 <= size <= 250)
    root = X.Element('QBXML')
    msg = X.SubElement(root, 'QBXMLMsgsRq', onError='stopOnError')
    rq = X.SubElement(msg, kind+'QueryRq', requestID=key)
    if kind == 'Company':
        for tag in ('CompanyName', 'DataExtRet'):
            X.SubElement(rq, 'IncludeRetElement').text = tag
        X.SubElement(rq, 'OwnerID').text = guid(owner)
    elif kind in MASTERS:
        if kind in PAGED:
            rq.set('iterator', 'Continue' if iterator else 'Start')
            if iterator:
                rq.set('iteratorID', guid(iterator))
        else:
            rq.set('metaData', 'MetaDataAndResponse')
        X.SubElement(rq, 'MaxReturned').text = str(size if kind in PAGED else 2001)
        if not iterator:
            X.SubElement(rq, 'ActiveStatus').text = 'All'
        for name in ('ListID Name IsActive EditSequence TimeModified '+FIELDS[kind]).split():
            X.SubElement(rq, 'IncludeRetElement').text = name
    root.addprevious(X.ProcessingInstruction('qbxml', 'version="%s"' % version))
    return X.tostring(root.getroottree(), encoding='UTF-8', xml_declaration=True).decode()


def messages(raw):
    root = parse(raw, True)
    check(root.tag == 'QBXML' and len(root) == 1 and root[0].tag == 'QBXMLMsgsRs')
    return root[0]


def scalar(node, path, required=True):
    for tag in path.split('/'):
        found = node.findall(tag)
        if not found and not required:
            return ''
        check(len(found) == 1)
        node = found[0]
    value = (node.text or '').strip()
    check(not len(node) and 0 < len(value) <= 512)
    return value


def record(kind, node):
    category = MASTERS[kind]
    allowed = set(('ListID Name IsActive EditSequence TimeModified '+FIELDS[kind]).split())
    check(all(e.tag in allowed for e in node) and len({e.tag for e in node}) == len(node))
    tag = node.tag
    if kind == 'Item':
        check(tag in ('Item'+t+'Ret' for t in (
            'Service NonInventory OtherCharge Inventory InventoryAssembly FixedAsset Subtotal '
            'Discount Payment SalesTax SalesTaxGroup Group').split()))
        if tag in ('ItemSalesTaxRet', 'ItemSalesTaxGroupRet'):
            category = 'sales_tax_item' if tag == 'ItemSalesTaxRet' else 'sales_tax_group'
    elif kind == 'Terms':
        check(tag in ('StandardTermsRet', 'DateDrivenTermsRet'))
    else:
        check(tag == kind+'Ret')
    active = scalar(node, 'IsActive')
    check(active in ('true', 'false'))
    info = {'kind': tag, 'projection': 3}
    for field in FIELDS[kind].split()+['TimeModified']:
        if field in ('SalesOrPurchase', 'SalesAndPurchase'):
            continue
        path = field
        if field.endswith('Ref'):
            path += '/FullName' if field == 'CurrencyRef' else '/ListID'
        val = scalar(node, path, False)
        check(node.find(field) is None or val)
        if val:
            info[field] = val
    if kind == 'Item':
        info['income'] = (scalar(node, 'SalesAndPurchase/IncomeAccountRef/ListID', False)
                          or scalar(node, 'SalesOrPurchase/AccountRef/ListID', False))
    return dict(record_type=category, remote_list_id=scalar(node, 'ListID'),
                remote_full_name=info.get('FullName') or scalar(node, 'Name'),
                remote_active=active == 'true', remote_edit_sequence=scalar(node, 'EditSequence'),
                details=info)
