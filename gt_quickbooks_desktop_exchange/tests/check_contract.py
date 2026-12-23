"""Run directly with the project .test SDK downloads. No Odoo registry needed."""
import json
import sys
from pathlib import Path
from uuid import uuid4

from lxml import etree as X

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import codec

base = Path(__file__).resolve().parents[3] / '.test'
wsdl = X.parse(str(base/'p2.wsdl'))
schema = X.XMLSchema(X.fromstring(X.tostring(wsdl.find('.//{*}schema'))))
for op, args in codec.OPS.items():
    node = X.Element('{%s}%s' % (codec.NS, op))
    for arg in args.split():
        X.SubElement(node, '{%s}%s' % (codec.NS, arg)).text = '1'
    schema.assertValid(node)
    for soap in codec.SOAP.values():
        data = codec.encode(soap, op, ['ticket','none'] if op == 'authenticate' else 1)
        schema.assertValid(X.fromstring(data)[0][0])
        assert wsdl.xpath('count(//*[@soapAction=$a])', a=codec.NS+op) == 2
print('8 operations, both SOAP bindings and WSDL payload schemas passed')


def names(obj):
    if isinstance(obj, dict):
        if 'xmlName' in obj:
            yield obj['xmlName']
        for v in obj.values():
            yield from names(v)
    if isinstance(obj, list):
        for item in obj:
            yield from names(item)


for kind in codec.VERIFY + list(codec.MASTERS):
    rq, rs = [list(names(json.loads((base/f'p2{kind}{suffix}.json').read_bytes())))
              for suffix in ('Rq','Rs')]
    for iterator in ([None, str(uuid4())] if kind in codec.PAGED else [None]):
        node = X.fromstring(codec.query(kind,'1','8.0',str(uuid4()),100,iterator).encode())[0][0]
        assert node.tag == rq[0] and rs[0] == kind+'QueryRs'
        assert set(node.attrib)-{'requestID'} <= set(rq)
        indices = [rq.index(child.tag) for child in node]
        assert indices == sorted(indices)
        for child in node.findall('IncludeRetElement'):
            assert child.text in rs, (kind,child.text)
print('9 SDK query names, attributes, element ordering and return projections passed')




def supported(definition, version):
    return ((definition.get('supports') or {}).get('US', True)
            and float(definition.get('minVerUS') or 0) <= float(version))


def flatten(definition, version):
    for child in definition.get('elements') or []:
        if not child or not supported(child, version):
            continue
        if child['xmlName'] in ('OR', 'nothing'):
            yield from flatten(child, version)
        else:
            yield child


def request_schema(kind, version):
    """Compile the subset used for full scans from Intuit OSR definitions."""
    rq, rs = [json.loads((base/f'p2{kind}{suffix}.json').read_bytes()) for suffix in ('Rq', 'Rs')]
    xs = '{http://www.w3.org/2001/XMLSchema}'
    root = X.Element(xs+'schema', nsmap={'xs': xs[1:-1]})

    def aggregate(parent, name):
        return X.SubElement(X.SubElement(parent, xs+'element', name=name), xs+'complexType')

    content = aggregate(root, 'QBXML')
    message = aggregate(X.SubElement(content, xs+'sequence'), 'QBXMLMsgsRq')
    query = aggregate(X.SubElement(message, xs+'sequence'), rq['xmlName'])
    X.SubElement(message, xs+'attribute', name='onError', use='required', fixed='stopOnError')
    seq = X.SubElement(query, xs+'sequence')
    for attr in rq.get('attributes') or []:
        if supported(attr, version):
            X.SubElement(query, xs+'attribute', name=attr['xmlName'], type='xs:string')
    X.SubElement(query, xs+'attribute', name='requestID', type='xs:string', use='required')
    projections = {child['xmlName'] for ret in flatten(rs, version) if ret['xmlName'].endswith('Ret')
                   for child in flatten(ret, version)}
    for field in flatten(rq, version):
        name = field['xmlName']
        if name not in ('MaxReturned', 'ActiveStatus', 'IncludeRetElement', 'OwnerID'):
            continue
        member = X.SubElement(seq, xs+'element', name=name,
            minOccurs='1' if field.get('required') else '0',
            maxOccurs='unbounded' if str(field.get('count')).endswith('n') else '1')
        if name == 'IncludeRetElement' and projections:
            restriction = X.SubElement(X.SubElement(member, xs+'simpleType'), xs+'restriction', base='xs:string')
            for option in sorted(projections):
                X.SubElement(restriction, xs+'enumeration', value=option)
        else:
            member.set('type', 'xs:positiveInteger' if name == 'MaxReturned' else 'xs:string')
    return X.XMLSchema(root)


checked = 0
for version in ('8.0', '13.0'):
    for kind in codec.VERIFY + list(codec.MASTERS):
        validator = request_schema(kind, version)
        for iterator in ([None, str(uuid4())] if kind in codec.PAGED else [None]):
            payload = codec.query(kind, str(uuid4()), version, str(uuid4()), 250, iterator)
            tree = codec.parse(payload, True)
            validator.assertValid(tree)
            assert tree.getprevious().text == f'version="{version}"'
            request = tree[0][0]
            if kind in codec.PAGED:
                assert request.get('iterator') == ('Continue' if iterator else 'Start')
                assert bool(iterator) == ('iteratorID' in request.attrib)
            if kind in codec.MASTERS:
                assert request.findtext('ActiveStatus') == (None if iterator else 'All')
            X.SubElement(request, 'InvoiceAddRq')
            assert not validator.validate(tree)
            checked += 1
print(checked, 'US request variants and negative controls passed OSR-derived subset schemas')
# Invoice module uses relative imports. Load the two pure codecs without importing Odoo.
import types
pkg = types.ModuleType('contract')
pkg.__path__ = [str(Path(__file__).resolve().parents[1])]
sys.modules['contract'] = pkg
from contract import invoice_xml


def validate_members(node, definition):
    assert node.tag == definition['xmlName']
    members = list(flatten(definition, '13.0'))
    names13 = [m['xmlName'] for m in members]
    indices = [names13.index(n.tag) for n in node]
    assert indices == sorted(indices)
    for child, index in zip(node, indices):
        member = members[index]
        if member.get('maxDT'):
            assert len(child.text or '') <= int(member['maxDT'])
        if len(child):
            validate_members(child, member)


sample = dict(CustomerRef='C', ARAccountRef='A', TxnDate='2026-01-01', RefNumber='O123',
              TermsRef='T', DueDate='2026-02-01', ItemSalesTaxRef='TX', CustomerSalesTaxCodeRef='T',
              lines=[dict(ItemRef='I', Desc='Part & labor', Quantity='1.5', Rate='2.00', SalesTaxCodeRef='T')]*2)
for stage in ('Reference','CustomerDate','Add','Readback','Candidate'):
    name = 'Add' if stage=='Add' else 'Query'
    definition = json.loads((base/f'p3{name}Rq.json').read_bytes())
    result = json.loads((base/f'p3{name}Rs.json').read_bytes())
    assert set(invoice_xml.HEADER + ('TxnID','ExternalGUID','Subtotal','SalesTaxTotal','BalanceRemaining',
               'InvoiceLineRet','TxnLineID','Quantity','Rate','Amount')) <= set(names(result))
    data = invoice_xml.request(stage,'1',sample,str(uuid4()),'a'*23,'TXN')
    rq = codec.parse(data,True)[0][0]
    validate_members(rq,definition)
    assert 'TotalAmount' not in data
    if stage == 'Add':
        assert len(rq.findall('InvoiceAdd/InvoiceLineAdd')) == 2
        assert not rq.findall('.//Amount')
        assert 'Part &amp; labor' in data
for forbidden in ('InvoiceMod', 'InvoiceDel','ReceivePaymentAdd','Other'):
    try:
        invoice_xml.request(forbidden,'1',sample,str(uuid4()),'a'*23)
    except ValueError:
        continue
    raise AssertionError(forbidden)
for token in ('a'*24,'a'*22,'a:'+'1'*21,'a/'+'1'*21,'a\\'+'1'*21,str(uuid4())):
    try:
        invoice_xml.request('Add','1',sample,str(uuid4()),token)
    except ValueError:
        continue
    raise AssertionError('Unsafe recovery identifier')
print('Five US 13.0 invoice requests and response field sets checked against OSR')


from contract import payment_xml

receipt = dict(sample, TotalAmount='10000.00', PaymentMethodRef='Check', DepositToAccountRef='Bank',
               allocations=[dict(txn=str(i), amount=amount) for i, amount in
                            enumerate(('5000.00','4000.00','1000.00'))])
for stage in ('Reference','CustomerDate','Add','Readback','Candidate','Before','After'):
    name = 'Add' if stage == 'Add' else 'Query'
    prefix = 'p3' if stage in ('Before','After') else 'p4'
    definition = json.loads((base/f'{prefix}{name}Rq.json').read_bytes())
    result = json.loads((base/f'{prefix}{name}Rs.json').read_bytes())
    if prefix == 'p4':
        assert set(payment_xml.HEADER + ('TxnID','ExternalGUID','AppliedToTxnRet','Amount','UnusedPayment',
                                        'UnusedCredits','TxnType','EditSequence')) <= set(names(result))
    data = invoice_xml.request(stage,'1',receipt,str(uuid4()),'a'*23,'TXN')
    rq = codec.parse(data, True)[0][0]
    validate_members(rq, definition)
    if stage == 'Add':
        assert len(rq.findall('ReceivePaymentAdd/AppliedToTxnAdd')) == 3
        assert not any(k in data for k in ('IsAutoApply','Discount','SetCredit','CreditCard','Memo'))
print('Seven payment workflow requests checked against Intuit US OSR definitions')
