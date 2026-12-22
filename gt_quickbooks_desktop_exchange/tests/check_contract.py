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
