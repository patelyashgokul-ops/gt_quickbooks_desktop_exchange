"""US qbXML 13.0 invoice subset. No generic write builder."""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import re

from lxml import etree as X

from .codec import check, scalar, guid


def decimal(value):
    if isinstance(value, str):
        # Decimal also accepts exponents, separators and non-ASCII digits.
        check(re.fullmatch(r'-?[0-9]+(?:\.[0-9]+)?', value))
    try:
        number = Decimal(str(value))
        check(number.is_finite() and number.copy_abs() < 10**10)
        return number
    except InvalidOperation:
        raise ValueError('Invalid decimal') from None


def cents(number):
    return number.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def money(value):
    number = decimal(value)
    check(number == cents(number))
    return format(number, '.2f')


def put(parent, name, value):
    node = X.SubElement(parent, name)
    if name.endswith('Ref'):
        node = X.SubElement(node, 'ListID')
    node.text = value


def request(kind, key, data, operation, recovery, txn=None):
    root = X.Element('QBXML')
    msg = X.SubElement(root, 'QBXMLMsgsRq', onError='stopOnError')
    check(re.fullmatch('[0-9a-f]{23}', recovery))
    if kind == 'Cleanup':
        msg.set('oldMessageSetID', recovery)
        msg.set('onError', 'continueOnError')
    elif kind in ('Before', 'After'):
        rq = X.SubElement(msg, 'InvoiceQueryRq', requestID=key)
        for allocation in data['allocations']:
            put(rq, 'TxnID', allocation['txn'])
        put(rq, 'IncludeLineItems', 'true')
    elif kind == 'Add' and 'allocations' in data:
        from .payment_xml import payment_add
        msg.set('newMessageSetID', recovery)
        payment_add(msg, key, data, operation)
    elif kind == 'Add':
        msg.set('newMessageSetID', recovery)
        add = X.SubElement(X.SubElement(msg, 'InvoiceAddRq', requestID=key), 'InvoiceAdd')
        for tag in ('CustomerRef', 'ARAccountRef', 'TxnDate', 'RefNumber', 'TermsRef',
                    'DueDate', 'ItemSalesTaxRef', 'CustomerSalesTaxCodeRef'):
            if data.get(tag):
                put(add, tag, data[tag])
        put(add, 'ExternalGUID', guid(operation))
        for line in data['lines']:
            node = X.SubElement(add, 'InvoiceLineAdd')
            for tag in ('ItemRef', 'Desc', 'Quantity', 'Rate', 'SalesTaxCodeRef'):
                put(node, tag, line[tag])
    else:
        check(kind in ('Reference', 'CustomerDate', 'Readback', 'Candidate'))
        query = 'ReceivePaymentQueryRq' if 'allocations' in data else 'InvoiceQueryRq'
        rq = X.SubElement(msg, query, requestID=key)
        if kind == 'Reference':
            put(rq, 'RefNumber', data['RefNumber'])
        elif kind == 'CustomerDate':
            put(rq, 'MaxReturned', '51')
            span = X.SubElement(rq, 'TxnDateRangeFilter')
            for tag in ('FromTxnDate', 'ToTxnDate'):
                put(span, tag, data['TxnDate'])
            put(X.SubElement(rq, 'EntityFilter'), 'ListID', data['CustomerRef'])
        else:
            check(txn)
            put(rq, 'TxnID', txn)
        put(rq, 'IncludeLineItems', 'true')
    root.addprevious(X.ProcessingInstruction('qbxml', 'version="13.0"'))
    return X.tostring(root.getroottree(), encoding='UTF-8', xml_declaration=True).decode()


HEADER = ('CustomerRef', 'ARAccountRef', 'TxnDate', 'DueDate', 'RefNumber',
          'CustomerSalesTaxCodeRef', 'ItemSalesTaxRef', 'TermsRef')
TOTALS = ('Subtotal', 'SalesTaxTotal', 'original')


def value(node, name):
    return scalar(node, name + ('/ListID' if name.endswith('Ref') else ''), False)


def compare(node, data):
    actual = {k: value(node, k) for k in (*HEADER, 'TxnID', 'TimeCreated', 'EditSequence',
              'TxnNumber', 'ExternalGUID', 'BalanceRemaining', 'Subtotal', 'SalesTaxTotal')}
    differences = [k for k in HEADER if actual[k] != data.get(k, '')]
    if not actual['EditSequence'] or value(node, 'IsPending') != 'false':
        differences.append('posting')
    if node.find('CurrencyRef') is not None and scalar(node,'CurrencyRef/FullName',False) not in (
            'USD','US Dollar','United States Dollar'):
        differences.append('currency')
    if actual['BalanceRemaining']:
        actual['BalanceRemaining'] = money(actual['BalanceRemaining'])
    if value(node,'IsTaxIncluded')=='true' or value(node,'IsFinanceCharge')=='true':
        differences.append('structure')
    if value(node,'SalesTaxPercentage') and decimal(value(node,'SalesTaxPercentage')) != decimal(data['rate']):
        differences.append('rate')
    if node.xpath('InvoiceLineGroupRet|DiscountLineRet|SalesTaxLineRet|ShippingLineRet'):
        differences.append('structure')
    for key in TOTALS[:2]:
        actual[key] = money(actual[key])
    actual['original'] = money(sum(decimal(actual[k]) for k in TOTALS[:2]))
    for key in TOTALS:
        actual[key+'Delta'] = money(decimal(actual[key])-decimal(data[key]))
        if actual[key] != data[key]:
            differences.append(key)
    lines = node.findall('InvoiceLineRet')
    actual['line_ids'] = [value(row,'TxnLineID') for row in lines]
    if len(set(actual['line_ids'])) != len(lines):
        differences.append('duplicate_line_id')
    if len(lines) != len(data['lines']):
        differences.append('count')
    for i, (row, expected) in enumerate(zip(lines, data['lines']), 1):
        if (value(row, 'UnitOfMeasure') or row.find('OverrideUOMSetRef') is not None
                or not value(row, 'TxnLineID') or row.find('RatePercent') is not None
                or any(value(row, key) != expected[key] for key in ('ItemRef', 'SalesTaxCodeRef'))
                or any(decimal(value(row, key)) != decimal(expected[key])
                       for key in ('Quantity', 'Rate', 'Amount'))):
            differences.append('line %s' % i)
    return dict(actual, differences=differences)

