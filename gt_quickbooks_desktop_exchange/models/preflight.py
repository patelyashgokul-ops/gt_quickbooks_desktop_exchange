"""Resolve posted entries and approved mappings without changing accounting records."""
import json
from decimal import Decimal

from odoo.exceptions import ValidationError

from ..invoice_xml import cents, decimal, money
from .foundation import digest, require
from .references import TYPES


def checksum(value):
    return digest(json.dumps(value, sort_keys=True, default=str, separators=(',', ':')))


def source(move):
    return checksum([move.id, move.company_id.id, move.move_type, move.state, move.name,
        move.partner_id.id, move.commercial_partner_id.id, move.currency_id.id, move.invoice_date,
        move.date, move.invoice_date_due, move.invoice_payment_term_id.id, move.fiscal_position_id.id,
        move.amount_untaxed, move.amount_tax, move.amount_total,
        [[l.id, l.sequence, l.display_type, l.product_id.id, l.product_uom_id.id, l.name,
          l.quantity, l.price_unit, l.discount, l.price_subtotal, l.account_id.id, l.balance,
          l.amount_currency, l.date_maturity, l.tax_ids.ids, l.tax_line_id.id,
          l.tax_repartition_line_id.id, l.tax_base_amount] for l in move.line_ids.sorted(
              lambda l: (l.sequence, l.id)) if l.display_type not in ('line_note', 'line_section')]])


class Catalogue(dict):
    """Request-local cache. Never carry approvals across connector callbacks."""
    def __init__(self, c, moves):
        from odoo.fields import Domain
        domain = Domain('connection_id', '=', c.id) & Domain('state', '=', 'approved')
        if moves and moves._name == 'account.payment':
            domain &= Domain.OR(Domain(field, 'in', records.ids) for field,records in (
                ('partner_id', moves.partner_id.commercial_partner_id),
                ('account_id', moves.move_id.line_ids.account_id),
                ('method_id', moves.payment_method_line_id)))
        elif moves:
            lines = moves.line_ids
            domain &= Domain.OR(Domain(field, 'in', records.ids) for field,records in (
                ('partner_id', moves.commercial_partner_id), ('account_id', lines.account_id),
                ('product_id', lines.product_id), ('tax_id', lines.tax_ids),
                ('term_id', moves.invoice_payment_term_id)))
        rows = c.env['gt.qbd.mapping'].search(domain)
        super().__init__(((m.mapping_type, m[TYPES[m.mapping_type][0]].id), m) for m in rows)
        refs = rows.remote_record_id
        self.income = {r.remote_list_id:r for r in refs if r.record_type=='account' and r.remote_active}
        codes = {(r.details or {}).get('SalesTaxCodeRef') for r in refs if r.record_type=='item'}
        self.exempt = {r.remote_list_id:r for r in c.env['gt.qbd.remote.record'].search([
            ('connection_id','=',c.id), ('record_type','=','sales_tax_code'),
            ('remote_list_id','in',list(codes-{None})), ('remote_active','=',True)])}
        self.checked = set()


def catalogue(c, moves=None):
    return Catalogue(c, moves)


def inspect(c, move, mappings):
    require(move.exists() and move.company_id == c.company_id and move.move_type == 'out_invoice'
            and move.state == 'posted', 'DOCUMENT - Select a posted customer invoice in this company.')
    require(move.currency_id == c.company_id.currency_id and move.currency_id.name == 'USD'
            and decimal(move.currency_id.rounding) == Decimal('.01'), 'USD - Require cent accounting.')
    require(move.invoice_date == move.date and move.invoice_date_due and
            1901 <= move.date.year and move.date <= move.invoice_date_due and move.invoice_date_due.year <= 2099,
            'DATES - Check accounting date and due date.')
    c._check_date(move.date)
    require(c._authorized_invoice(), 'AUTH - Refresh references and approve permissions and cutover.')
    require(c.sales_tax, 'TAX - Sales tax preferences required.')
    used = {}

    def mapped(kind, local):
        mapping = mappings.get((kind, local.id))
        require(mapping, 'MAPPING - Approve %s for %s.' % (kind, local.display_name or 'missing source'))
        if mapping.id not in mappings.checked:
            mapping._validate_config()
            mapping._compatible(accounts=mappings.income)
            mappings.checked.add(mapping.id)
        r = mapping.remote_record_id
        require(r.details.get('projection') == 3 and r.remote_edit_sequence and
                r.seen_run_id.state == 'completed' and r.seen_run_id.connection_id == c and
                len(r.remote_list_id) <= 36, 'REFRESH - Repeat master discovery.')
        used[str(mapping.id)] = [kind, local.id, r.remote_list_id, r.remote_edit_sequence, r.details]
        return r

    entries = move.line_ids
    require(all(l.company_id == c.company_id and l.currency_id == move.currency_id
                and l.display_type in ('product','payment_term','tax','line_section','line_note')
                and (l.display_type not in ('line_section','line_note') or not l.balance)
                for l in entries) and not move.invoice_cash_rounding_id, 'STRUCTURE - Unsupported entries.')
    ar = entries.filtered(lambda l: l.display_type == 'payment_term')
    require(len(ar) == 1 and ar.date_maturity == move.invoice_date_due and
            money(ar.balance) == money(move.amount_total) and move.amount_total > 0,
            'AR - Require one matching positive receivable at maturity.')
    customer = mapped('customer', move.commercial_partner_id)
    profile = customer.details
    require(not profile.get('PriceLevelRef'), 'PRICE - Customer price levels unsupported.')
    term = move.invoice_payment_term_id
    terms = mapped('payment_term', term).remote_list_id if term else ''
    require(profile.get('TermsRef', '') == terms, 'TERMS - Customer defaults differ.')
    lines = []
    taxable = exempt = tax_total = Decimal(0)
    tax_item = tax_code = non_code = ''
    rate = Decimal(0)
    products = entries.filtered(lambda l: l.display_type == 'product').sorted(lambda l: (l.sequence, l.id))
    require(0 < len(products) <= 100, 'LINES - Require 1 to 100 product lines.')
    missing = set()
    for kind, records in [('item', products.product_id), ('revenue_account', products.account_id),
                          ('receivable_account', ar.account_id), ('tax_code', products.tax_ids),
                          ('tax_item', products.tax_ids.filtered(lambda t:t.amount))]:
        for record in records:
            if (kind,record.id) not in mappings:
                missing.add('%s (%s)' % (kind, record.display_name))
    require(not missing, 'MAPPING - Approve '+', '.join(sorted(missing)))
    taxes = products.tax_ids.filtered(lambda t: t.amount)
    require(len(taxes) <= 1, 'TAX - Multiple rates unsupported.')
    for line in products:
        item = mapped('item', line.product_id)
        income = mapped('revenue_account', line.account_id)
        require(item.details['income'] == income.remote_list_id, 'INCOME - Item account differs.')
        require(line.product_uom_id == line.product_id.uom_id == c.env.ref('uom.product_uom_unit')
                and not item.details.get('UnitOfMeasureSetRef'), 'UNIT - Use direct units only.')
        qty, price, discount = map(decimal, (line.quantity, line.price_unit, line.discount))
        effective = price * (100-discount) / 100
        amount = decimal(money(line.price_subtotal))
        require(0 <= discount < 100 and qty > 0 and effective > 0 and amount > 0
                and qty == qty.quantize(Decimal('.00001')) and effective == cents(effective)
                and qty * effective == amount and money(-line.balance) == money(amount),
                'PRECISION - Require positive exact extensions and cent rates.')
        desc = line.name or ''
        require(0 < len(desc) <= 4095 and desc.isascii() and all(
            ch.isprintable() or ch == '\n' for ch in desc), 'DESCRIPTION - Use up to 4095 ASCII characters.')
        tax = line.tax_ids
        require(len(tax) <= 1, 'TAX - Compound taxes unsupported.')
        if tax:
            parts = tax.invoice_repartition_line_ids.filtered(lambda p: p.repartition_type == 'tax')
            require(len(parts) == 1 and decimal(parts.factor_percent) == 100 and
                    not tax.include_base_amount and tax.tax_exigibility == 'on_invoice',
                    'TAX - Unsupported repartition or timing.')
            code = mapped('tax_code', tax).remote_list_id
        else:
            code = item.details.get('SalesTaxCodeRef')
            ref = mappings.exempt.get(code)
            require(code and ref and (ref.details or {}).get('IsTaxable') == 'false' and
                    ref.remote_edit_sequence and ref.seen_run_id.connection_id == c and
                    c._fresh(ref.last_verified_at) and ref.seen_run_id.state == 'completed',
                    'EXEMPT - Verify non-taxable item code.')
        require(code == item.details.get('SalesTaxCodeRef'), 'TAX - Item taxability differs.')
        if tax and tax.amount:
            remote = mapped('tax_item', tax)
            rate = decimal(tax.amount)
            require(rate == decimal(remote.details['TaxRate']) and rate > 0, 'TAX - Rate differs.')
            tax_item, tax_code = remote.remote_list_id, code
            taxable += amount
            tax_total += cents(amount*rate/100)
        else:
            non_code = code
            exempt += amount
        lines.append(dict(id=line.id, product=line.product_id.id, unit=line.product_uom_id.id,
            price=str(price), discount=str(discount), account=line.account_id.id, income=income.remote_list_id,
            tax=tax.id, ItemRef=item.remote_list_id, Desc=desc, Quantity=format(qty,'f'),
            Rate=money(effective), Amount=money(amount), SalesTaxCodeRef=code))
    journal = entries.filtered(lambda l: l.display_type == 'tax')
    require((not taxes or (len(journal) == 1 and journal.tax_line_id == taxes and
             journal.tax_repartition_line_id in taxes.invoice_repartition_line_ids and
             money(-journal.tax_base_amount) == money(taxable))) and
            all(l.tax_line_id in products.tax_ids for l in journal) and
            tax_total == cents(taxable*rate/100) == decimal(money(move.amount_tax)) ==
            sum(-decimal(money(l.balance)) for l in journal) and
            taxable+exempt == decimal(money(move.amount_untaxed)) and
            taxable+exempt+tax_total == decimal(money(move.amount_total)),
            'TOTALS - Posted tax base, tax or totals differ.')
    require(profile.get('SalesTaxCodeRef') == (tax_code or non_code) and
            profile.get('ItemSalesTaxRef','') == tax_item, 'CUSTOMER - Tax defaults differ.')
    number = move.name
    require(number and number != '/', 'NUMBER - Missing invoice number.')
    reference = number if number.isascii() and number.isprintable() and number.strip()==number and len(number)<=11 else 'O'+str(move.id)
    return dict(invoice_version=1, version='13.0', source=source(move), file=c.verified_company_identity,
        company=c.company_id.id, connection=c.id, move=move.id, invoice_date=str(move.invoice_date),
        accounting_date=str(move.date), ar_account=ar.account_id.id, rate=str(rate),
        protective=str(c.configured_closing_date), tax_policy='US exclusive single rate',
        revision=c.mapping_revision, cutoff=str(c.detected_closing_date), start=str(c.exchange_start_date),
        number=number, currency=move.currency_id.id, partner=move.commercial_partner_id.id,
        CustomerRef=customer.remote_list_id, ARAccountRef=mapped('receivable_account', ar.account_id).remote_list_id,
        TxnDate=str(move.date), DueDate=str(move.invoice_date_due), RefNumber=reference,
        TermsRef=terms, ItemSalesTaxRef=tax_item, CustomerSalesTaxCodeRef=tax_code or non_code,
        taxable=money(taxable), exempt=money(exempt), Subtotal=money(move.amount_untaxed),
        SalesTaxTotal=money(move.amount_tax), original=money(move.amount_total), mappings=used, lines=lines)

