# Phase 5 verification map

Each row covers the indicated P5-T numbers, inclusive. Names refer to Odoo methods under tests/. The mapping identifies relevant assertions, limitations and manual evidence. It does not turn 120 requirements into 120 independent executions. See [the execution report](PHASE5.md) for results. QBWC responses are synthetic throughout.

| P5-T | Evidence and limits |
|---|---|
| 01 | TestOperations.test_retry exercises three authenticated reconciliation sessions, delayed retry and exhaustion. Other discovery restarts remain operator initiated. |
| 02–06 | test_lost, test_lost_overlap, test_status_policy, test_queued_receipt_timing and test_expired check separate queued and uncertain states, one case per job, retained identity and protected exact request. The SQL uniqueness constraint is also exercised by the two-worker recovery path. |
| 07–09 | TestConcurrency.test_abandoned_claim plus project .test/p5restart.py in another Odoo process. test_timeout, test_expired and test_status_policy cover expiration and credential rotation. |
| 10–14 | test_status_policy, test_unknown_status, test_recovery_conflict and test_rejection. Missing state and invalid IDs have classification coverage. A correlated 9005 response tests the interlock. |
| 15–16 | Status-only and controlled replay remain disabled. Genuine success paths NOT RUN. test_replay_prohibited and test_lost check denial. |
| 17–19 | test_uncertain_after_changes, test_change_after_queue, test_gate_change and test_lost_overlap verify cutoff, source and allocation protections. No positive replay path. |
| 20–24 | test_invoice_recovery_review, test_lost_investigation, test_conflicting_ack, test_ambiguous, test_truncated_search and test_lost_search_empty. |
| 25 | test_rejection and test_recheck_unsent. The latter permits only identical undispatched work. No SDK-authorized retry after a sent rejection. |
| 26–28 | test_cleanup_failure, test_lost, test_status_policy, test_http_invoice and tests/check_contract.py. Single-ID cleanup only. Global clearing excluded by builder inspection. |
| 29–30 | test_invoice_recovery_review rejects a late closed ticket. test_invoice_send_race and test_payment_send_race use independent PostgreSQL transactions to race send and then investigation. No simultaneous valid late callback after expiration. |
| 31–34 | test_compare, test_external_change, test_distributor and test_reconciliation_changes separate subtotal, tax, original and open amount. |
| 35–40 | test_comparison_matrix, test_changed_receipt, test_multi and test_distributor compare application sets, altered and unexpected targets, missing expected targets, unused amounts and totals. |
| 41–42 | test_balance_policy covers both USD 10,000 examples. test_queued_receipt_timing and test_reconciliation_changes cover actual queue and HTTP reads. |
| 43–44 | test_cutover_read, test_balance_and_cutover, test_cutover, test_external_balance and test_balance_policy. Incomplete or imported openings are conservatively excluded. No certified legacy allocation import. |
| 45–46 | test_uncertain_payment_baseline, test_lost_overlap, test_expired, test_queued_receipt_timing. |
| 47–48 | test_opposite_and_permissions checks USD +100 and −100, zero net, USD 200 gross, two unresolved exceptions and restricted totals. |
| 49–51 | test_external_change, test_changed_receipt and test_reconciliation_changes including an EditSequence-only change. |
| 52–54 | test_source_change, test_partial and test_no_replacement cover draft reset, unreconciliation and cancellation. See test_lifecycle for posting conditions. |
| 55–58 | test_reconciliation_changes, test_opposite_and_permissions, test_retry and test_stale_and_mapping check retained observations, missing remote, incomplete cycles and stale local balance. |
| 59–60 | test_opposite_and_permissions, test_cross_company_selection, test_reconciliation_changes and test_http_invoice. |
| 61–67 | test_stale_and_mapping, test_period_activity and test_status_policy cover missing mapping, cutoff, priority, occurrence count, invalid assignee, activity creation and deduplication. |
| 68–72 | test_period_activity, test_33_resolve, test_reconciliation_changes and test_status_policy check manager evidence, revalidation, recurrence and retention of the original state. |
| 73–75 | test_restore_and_diagnostics, test_wrong_file, test_missing_marker and test_no_identity_replacement. Re-enrollment preserves the binding and leaves the hold. Independent clone detection not possible with identical markers. |
| 76–81 | test_dashboard_browser, test_dashboard, test_distributor, test_retry and test_status_policy. Counts derive from authorized jobs, never transport attempts. |
| 82–85 | test_opposite_and_permissions, test_dashboard_filters_browser and test_status_policy exercise gross difference, issue counts, accounting dates and all-date uncertainty. |
| 86–90 | test_dashboard and test_dashboard_browser check company scope, no app role, accounting restrictions, card domains, empty states and unavailable amounts. |
| 91–94 | test_distributor, test_opposite_and_permissions, test_batch_and_access, test_volume and test_operator_scope cover financial control totals, batch and report access. |
| 95 | Not applicable. Only native Odoo exports. |
| 96–98 | test_restore_and_diagnostics checks output exclusions. Code inspection confirms a local notification without transmission. |
| 99–100 | test_dashboard_browser checks a 147-character reference at 360px and KPI navigation. test_dashboard_filters_browser switches connections and dates. test_workbench_browser submits resolution and checks result rows and allocation details. |
| 101–105 | test_status_policy, test_replay_prohibited, test_opposite_and_permissions, test_company_scope and test_dashboard. test_native_export_and_request exercises the date wizard and export_data for lines, runs, jobs and batches. It checks financial access and refuses exact XML. Browser file download untested. |
| 106–109 | test_restricted_snapshot, test_security, test_34_protection, test_ordinary_creation and test_status_policy. |
| 110–113 | test_retry, test_expired, test_abandoned_claim, restart check, test_invoice_send_race, test_payment_send_race and test_lost_overlap. |
| 114–116 | test_reconciliation_changes, test_changed_receipt, test_35_no_live and test_replay_prohibited. Requests asserted to be queries. No independent Desktop ledger inspection. |
| 117–118 | p5fresh.log and p5upgrade.log, p5retained.log, .test/p5retain.py and its retained before/after digests. |
| 119 | test_volume measures dashboard plus batch controls on 100 queued posted invoices. test_dense_preflight and test_distributor_refresh cover 50 five-line invoices and 10,000 master records respectively. |
| 120 | Odoo module test tag, including earlier suites. See PHASE5.md. |

## Reproduction of the sample distributor

Run TestOperations.test_distributor on a new disposable database with the module test tag. The shared InvoiceSetup and ReceiptSetup establish the synthetic company identity, approved accounting mappings and payment method. The separate test_discovery, test_protocol_race and financial_race fixtures exercise actual protocol enrollment and discovery. The distributor test does not import a real company or run live discovery.

Invoice A uses a USD 10,000 base at 8%. Invoice B uses USD 3,888.89 at 8%, rounded to USD 4,200. The test posts actual invoices and receipts. Direct partial matches apply USD 6,000 to A, then USD 4,800 to A and USD 200 to B. The connector exchanges synthetic acknowledgements, checks exact applications and resulting balances and clears the individual IDs in the simulation. Repeated preflight identifies existing bindings. Four read-only connector cycles verify the two invoices and two payments. Assertions require four bindings, four attempts, USD 15,000 invoiced, USD 11,000 applied, USD 4,000 remaining and two verified documents of each type. The tests roll back accounting fixtures except for explicitly isolated concurrency data.

Faults A–G correspond respectively to test_invoice_recovery_review, test_lost_investigation, test_changed_receipt, test_change_after_queue, test_wrong_file, test_abandoned_claim with the second-process check, and test_partial. A clean process exit with an expired committed dispatch simulates loss after the response boundary. No actual workstation or network was disconnected.
