# Phase 4 scenario register

The IDs below refer to the development prompt. Each row lists grouped assertions or the narrower shared mechanism that was exercised. Numbers are requirements, not counts of test executions. See [execution record](PHASE4.md). TestPayments uses real Community journal entries, partial reconciliations, payment actions, ACLs, HTTP controllers and database state. The test process substitutes only the release interlocks and the remote client. TestConcurrency uses committed fixtures exclusively in an explicitly named disposable database.

| P4-T | Evidence and limitations |
|---|---|
| 01–09 | test_source, test_lifecycle, test_no_replacement, test_mapping_and_authority. Includes cancellation, unsupported direction and partner, company partner, explicit missing move and Community fallback. A separate reversed journal pair is guarded in extract but not constructed independently. |
| 10–13 | test_adjustment_and_currency, test_company_scope, test_lifecycle and test_bank_settlement. Zero draft rejected. No statement-only entry point. A posted zero-value receipt was not manufactured. |
| 14–18 | test_mapping_and_authority, test_disallowed_destinations and test_adjustment_and_currency. Checks approval, method and account semantics, currencies and a three-line fee entry. |
| 19–23 | test_source, test_bank_settlement, test_partial, test_sequential, test_multi and test_demonstration. Direct allocation, full receipt, partial settlement, three receipts and multi-invoice settlement. |
| 24–26 | test_direct_matches creates two real partials against the same debit and credit. test_sequential checks independent receipts on one invoice. test_bank_settlement separately reconciles the liquidity side with a statement. |
| 27–32 | test_source, test_direct_matches, test_mixed and test_comparison_matrix. Tests malformed amounts on rolled-back partials and serializer precision. |
| 33–36 | test_remote_original_preserved, test_disallowed_destinations and test_direct_matches. Invoice type and debit direction guards exclude credit notes. A direct payment credit to credit-note credit is not a valid Community partial. Draft cash-basis evidence is tested. No end-to-end cash-basis posting. |
| 37–43 | test_source and test_dependency_matrix. Missing invoice, acknowledged but pending, uncertain, mismatch, divergence and a second missing target followed by invoice verification. |
| 44–47 | test_partial, test_balance_and_cutover, test_external_balance and test_remote_original_preserved. Earlier cash in Odoo is distinct from external Desktop activity. |
| 48–51 | test_payment_send_race, test_lost_overlap, test_sequential and test_rejection. The worker race has two overlapping receipts and two workers competing for the same session. It does not simulate an external Desktop user. |
| 52–60 | test_date_policy, test_cutoff_changed, test_mapping_and_authority, test_demonstration and shared invoice date tests. The historical case is blocked. |
| 61–62 | test_candidate, test_lost_investigation and invoice test_ambiguous. A single potential payment blocks automatic Add. The multi-candidate decision guard is shared. |
| 63–70 | test_partial, test_demonstration, test_direct_matches, test_mapping_and_authority, test_gate_change, test_no_replacement and test_bank_settlement. |
| 71–77 | test_mixed, test_payment_enqueue_race, test_lost_overlap, test_no_replacement, test_conflicting_ack and test_security. One source key persists through changes. |
| 78–80 | test_security, test_source, test_mapping_and_authority, test_operator_scope and test_wrong_file. The production flags remain false. |
| 81–91 | tests/check_contract.py, test_demonstration, test_comparison_matrix, test_bank_settlement and test_payment_send_race. Intuit US OSR order, exact references and applications, no auto-apply, credits or discounts. |
| 92–95 | acknowledge helper, test_partial, test_conflicting_ack and tests/check_contract.py. No public XML writer. |
| 96–107 | test_expired, test_lost_overlap, test_lost_investigation, test_recovery_conflict, test_candidate, test_gate_change and test_cutoff_changed. No replay path exists. The lost-response case is resolved by exact read-only investigation. No status-only SDK recovery is claimed. |
| 108–120 | test_demonstration, test_comparison_matrix and test_mismatch. Header identity, amount, allocation set, swapped amounts, unexpected IDs, unused credit, linked transactions and discounts. |
| 121–125 | test_mismatch, test_missing_readback, test_demonstration, test_partial and test_lost_investigation. Binding, original invoice hash, allocation evidence and fresh post-payment balances. |
| 126–130 | test_mixed, test_demonstration, test_partial, test_expired and test_mismatch. Counts use jobs and bindings. Duplicate callbacks reuse the first result. |
| 131–139 | test_operator_scope, test_security, test_company_scope, test_source, test_candidate and earlier foundation security tests. Includes unauthorized accounting reads, company scope, mixed IDs, protected evidence, ORM and manager restrictions. Private forged allocation checks use company constraints and frozen row identity. |
| 140–144 | test_demonstration checks move count and the outbound allowlist. test_bank_settlement checks no second job. Shared protocol checks and full suite cover regression. Source inspection confirms there is no payment processor, deposit writer or production success switch. |

## External qualification

All ten mandatory Desktop tests A–J are **NOT RUN**. These cover full, partial, successive and multi-invoice receipts, duplicate submission, interruption after posting, a changed cutoff, external mutation, independent ledger inspection and bank settlement. Earlier Phase 3 device scenarios also remain open. Record edition, build, QBWC version, negotiated SDK version, preferences, accounting policy, sanitized IDs, return codes and independent posting evidence before enabling any live writes.
