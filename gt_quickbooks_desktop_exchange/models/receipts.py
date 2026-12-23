"""Posted receipts. No full-reconcile traversal and no residual-based allocation."""
from collections import defaultdict

from odoo.exceptions import ValidationError

from .foundation import require
from .preflight import checksum
from ..invoice_xml import money, decimal


def extract(p):
    move, company, customer = p.move_id, p.company_id, p.partner_id.commercial_partner_id
    require(p.payment_type == 'inbound' and p.partner_type == 'customer' and customer
            and p.journal_id.type in ('bank', 'cash') and customer != company.partner_id,
            'unsupported_payment_type - Select an inbound customer receipt.')
    require(p.state != 'draft', 'missing_posted_payment_entry - Post the receipt first.')
    require(p.state in ('paid', 'reconciled') and not move.reversal_move_ids and not move.reversed_entry_id,
            'payment_reversed - Check payment state and reversals.')
    require(move and move.state == 'posted' and move.move_type == 'entry' and move.origin_payment_id == p
            and move.company_id == company and move.journal_id == p.journal_id and move.date == p.date
            and 1901 <= p.date.year <= 2099, 'missing_posted_payment_entry - Verify posted entry and date.')
    currency = company.currency_id
    require(currency.name == 'USD' and money(currency.rounding) == '0.01'
            and p.currency_id == move.currency_id == currency and move.line_ids.currency_id == currency
            and move.line_ids.company_id == company, 'unsupported_currency - Require USD throughout.')
    liquid, ar, other = p._seek_for_lines()
    amount = money(p.amount)
    require(len(liquid) == len(ar) == 1 and not other and decimal(amount) > 0
            and money(liquid.balance) == money(liquid.amount_currency) == amount
            and money(-ar.balance) == money(-ar.amount_currency) == amount
            and not move.line_ids.tax_ids and not move.line_ids.tax_line_id,
            'unsupported_payment_adjustment - Require exactly two matching lines without fees or adjustments.')
    method = p.payment_method_line_id
    require(method.journal_id == p.journal_id and method.payment_type == 'inbound'
            and liquid.account_id == p.outstanding_account_id == method.payment_account_id
            and (liquid.account_id.account_type == 'asset_current' or liquid.account_id == p.journal_id.default_account_id),
            'unsupported_receipt_recognition - Verify the method receipt account.')
    require(ar.account_id.account_type == 'asset_receivable' and ar.account_id == p.destination_account_id
            and ar.partner_id.commercial_partner_id == customer and not ar.matched_credit_ids,
            'invalid_receivable_account - Check customer AR credit.')
    parts = ar.matched_debit_ids
    require(len(parts) <= 500, 'unsupported_payment_adjustment - Too many matches.')
    groups = defaultdict(list)
    for part in parts.sorted('id'):
        line = part.debit_move_id
        inv = line.move_id
        require(part.company_id == company and part.credit_move_id == ar and inv.move_type == 'out_invoice' and inv.state == 'posted'
                and not inv.reversal_move_ids and inv.company_id == company and inv.date <= p.date
                and inv.commercial_partner_id == line.partner_id.commercial_partner_id == customer,
                'incompatible_customer_allocation - Check posted customer invoice, date and reversals.')
        require(line.account_id == ar.account_id and line.balance > 0,
                'incompatible_receivable_accounts - Match the same AR account.')
        require(not part.exchange_move_id and not part.draft_caba_move_vals
                and not inv.tax_cash_basis_created_move_ids
                and all(t.tax_exigibility == 'on_invoice' for t in inv.line_ids.tax_ids)
                and inv.currency_id == line.currency_id == currency and part.amount > 0
                and money(part.amount) == money(part.credit_amount_currency) == money(part.debit_amount_currency),
                'unsupported_payment_adjustment - Check currency, cash basis and exchange entries.')
        groups[inv.id].append([part.id, line.id, money(part.amount)])
    rows = [dict(invoice=i, matches=matches, amount=money(sum(decimal(m[2]) for m in matches)))
            for i, matches in sorted(groups.items())]
    total = sum(decimal(r['amount']) for r in rows)
    require(total <= decimal(amount), 'payment_overallocation - Check partial matches.')
    require(total == decimal(amount) and not ar.amount_residual and not ar.amount_residual_currency,
            'unallocated_payment - Unapplied USD ' + money(decimal(amount) - total))
    require(len(rows) <= 50, 'unsupported_payment_adjustment - Maximum 50 invoices.')
    return dict(payment=p.id, company=company.id, customer=customer.id, partner=p.partner_id.id,
                move=move.id, journal=p.journal_id.id, method=method.id, receipt=liquid.account_id.id,
                liquidity_line=liquid.id, ar=ar.account_id.id, credit=ar.id, currency='USD',
                RefNumber=p.name, TxnDate=str(move.date), TotalAmount=amount, allocations=rows)


def inspect(c, p, maps):
    require(p.company_id == c.company_id and c._authorized_payment(),
            'unsupported_receipt_recognition - Refresh and approve receipt cutover.')
    data = extract(p)
    data['source'] = checksum(data)
    require(data['RefNumber'] and data['RefNumber'].isascii() and data['RefNumber'].isprintable()
            and len(data['RefNumber']) <= 20, 'unsupported_payment_type - Check payment number (20 ASCII characters).')
    c._check_date(p.date)
    used = {}
    for field, kind, tag, code in (
        ('customer', 'customer', 'CustomerRef', 'missing_customer_mapping'),
        ('ar', 'receivable_account', 'ARAccountRef', 'invalid_receivable_account'),
        ('method', 'payment_method', 'PaymentMethodRef', 'invalid_payment_method'),
        ('receipt', 'deposit_account', 'DepositToAccountRef', 'invalid_deposit_destination')):
        mapping = maps.get((kind, data[field]))
        require(mapping, code + ' - Approve ' + kind)
        try:
            mapping._validate_config()
            mapping._compatible()
        except ValidationError as exc:
            raise ValidationError(code + ' - ' + str(exc)) from exc
        ref = mapping.remote_record_id
        require(ref.details.get('projection') == 3 and ref.remote_edit_sequence and
                ref.seen_run_id.state == 'completed' and ref.seen_run_id.connection_id == c and
                len(ref.remote_list_id) <= 36, code + ' - Refresh reference discovery.')
        if field == 'method':
            require(ref.details.get('PaymentMethodType') in (
                'Cash','Check','Other','ECheck','DebitCard','AmericanExpress','Discover','MasterCard','OtherCreditCard','Visa'),
                code + ' - Unsupported receipt method.')
        data[tag] = ref.remote_list_id
        used[str(mapping.id)] = [kind, ref.id, ref.remote_list_id, ref.remote_edit_sequence, ref.details]
    for row in data['allocations']:
        inv = p.env['account.move'].browse(row['invoice'])
        inv.check_access('read')
        job = inv.qbd_jobs.filtered(lambda j: j.connection_id == c)
        require(job and job.binding_id, 'missing_invoice_binding - Export ' + inv.name)
        txn = job._payment_identity()
        require(txn, 'invoice_verification_failed - Verify ' + inv.name)
        require(not c._boundary() or inv.date > c._boundary(), 'closed_payment_period - Closed invoice period.')
        frozen = job.sudo().snapshot_payload
        require(frozen['CustomerRef'] == data['CustomerRef'] and frozen['ARAccountRef'] == data['ARAccountRef'],
                'incompatible_customer_allocation - Review customer and AR on ' + inv.name)
        row.update(txn=txn, dependency=job.id, binding=job.binding_id.id, original=frozen['original'])
    data.update(version=1, protocol='13.0', policy='posted', file=c.verified_company_identity,
                mappings=used, revision=c.mapping_revision, original=data['TotalAmount'],
                start=str(c.exchange_start_date), cutoff=str(c._boundary()), allocation_hash=checksum(data['allocations']))
    return data
