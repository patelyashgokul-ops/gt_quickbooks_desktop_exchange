"""ReceivePayment US 13.0, explicit invoice applications only."""
from lxml import etree as X

from .codec import check, guid, scalar
from .invoice_xml import put, decimal, money, value

HEADER = ('CustomerRef', 'ARAccountRef', 'TxnDate', 'RefNumber', 'TotalAmount',
          'PaymentMethodRef', 'DepositToAccountRef')


def payment_add(msg, key, data, operation):
    add = X.SubElement(X.SubElement(msg, 'ReceivePaymentAddRq', requestID=key), 'ReceivePaymentAdd')
    for tag in HEADER:
        text = data[tag]
        check(text and len(text) <= (20 if tag == 'RefNumber' else 36))
        put(add, tag, text)
    put(add, 'ExternalGUID', guid(operation))
    amounts = {}
    for line in data['allocations']:
        txn, amount = line['txn'], line['amount']
        check(txn and len(txn) <= 36 and txn not in amounts and money(amount) == amount and decimal(amount) > 0)
        amounts[txn] = decimal(amount)
        node = X.SubElement(add, 'AppliedToTxnAdd')
        put(node, 'TxnID', txn)
        put(node, 'PaymentAmount', amount)
    check(amounts and money(sum(amounts.values())) == data['TotalAmount'])


def compare(node, data):
    actual = {k: value(node, k) for k in (*HEADER, 'TxnID', 'EditSequence', 'ExternalGUID')}
    total = decimal(actual['TotalAmount'])
    actual['original'] = actual['TotalAmount'] = money(total)
    actual['originalDelta'] = money(total - decimal(data['TotalAmount']))
    differences = [k for k in HEADER if actual[k] != data[k]]
    if not actual['EditSequence']:
        differences.append('EditSequence')
    if node.find('CurrencyRef') is not None or value(node, 'ExchangeRate') or node.find('CreditCardTxnInfo') is not None:
        differences.append('unsupported')
    expected = {line['txn']: line['amount'] for line in data['allocations']}
    amounts = {}
    for line in node.findall('AppliedToTxnRet'):
        txn = scalar(line, 'TxnID')
        if (txn in amounts or scalar(line, 'TxnType') != 'Invoice'
                or line.xpath('LinkedTxn|DiscountAmount|DiscountAccountRef|DiscountClassRef|TxnLineDetail')):
            differences.append('application_structure')
        amounts[txn] = money(scalar(line, 'Amount'))
    applied = sum(map(decimal, amounts.values()))
    unused = money(value(node, 'UnusedPayment') or total - applied)
    if amounts != expected or applied != total or decimal(unused) or decimal(value(node, 'UnusedCredits') or 0):
        differences.append('allocations')
    actual.update(applied=money(applied), unused=unused, allocations=amounts, differences=differences,
                  deltas={k: money(decimal(amounts.get(k, 0)) - decimal(expected.get(k, 0)))
                          for k in sorted(set(amounts) | set(expected))})
    return actual
