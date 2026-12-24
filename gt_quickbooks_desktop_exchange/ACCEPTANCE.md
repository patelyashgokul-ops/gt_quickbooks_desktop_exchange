# Acceptance register

For Phase 5 see [test traceability](P5_TESTS.md) and [execution results](PHASE5.md). T numbers below refer to Phase 1. See [Phase 2 evidence](PHASE2.md) for test names, commands and limitations. Verification covers the inspected Community revision and synthetic data only. [Phase 3 report](PHASE3.md) records actual executions. References to methods indicate coverage, not live certification. See [Phase 4 evidence](PHASE4.md) for receipt test coverage. Verified status applies only to the documented local subset, including simulated QBWC. AC-43 remains blocked.

| ID | Criterion | Status | Evidence or remaining scope |
|---|---|---|---|
| AC-01 | Fresh Community installation. | Implemented and verified | T01, T02, T37 |
| AC-02 | No Enterprise dependency. | Implemented and verified | T01, T02, T36 and dependency manifests |
| AC-03 | Independent company configuration. | Implemented and verified | Independent file setup, tenant and company tests |
| AC-04 | Authentication rejection. | Implemented and verified | test_auth, test_limit and test_suspended |
| AC-05 | Session expiry. | Implemented and verified | test_expired, test_scope and legacy ticket scope |
| AC-06 | Company file mismatch protection. | Partially implemented | test_wrong_file, test_missing_marker, test_file_changed_mid_scan and test_no_identity_replacement. Report restore freezes writes. Clones can retain markers |
| AC-07 | QBWC configuration. | Partially implemented | test_qwc, test_invalid_origin. Client import pending |
| AC-08 | Remote reference discovery. | Partially implemented | test_http, test_discovery, test_distributor_refresh and test_interruption. Real list behavior pending |
| AC-09 | Customer mapping validation. | Implemented and verified | Commercial partner and current discovery projection. See test_master_constraints. |
| AC-10 | Item mapping validation. | Implemented and verified | Variant, income, unit and item taxability checks. See test_master_constraints. |
| AC-11 | Tax mapping validation. | Implemented and verified | test_invalid_taxes, test_mixed_exempt and test_posted cover the strict US subset. |
| AC-12 | Account mapping validation. | Implemented and verified | test_master_constraints checks income and AR. Actual ledger inspection is pending. |
| AC-13 | Draft invoice protection. | Implemented and verified | test_eligibility and test_posted |
| AC-14 | Cancelled invoice protection. | Implemented and verified | test_structure |
| AC-15 | Unsupported structure protection. | Implemented and verified | test_structure, test_invalid_taxes and test_master_constraints. Additional exotic cases remain. |
| AC-16 | Remote invoice amount verification. | Implemented and verified | test_http_invoice, test_mismatch, test_comparison_matrix, test_difference and test_compare. Live evidence pending. |
| AC-17 | Remote transaction binding. | Implemented and verified | test_http_invoice and test_review. Independent device checks pending. |
| AC-18 | Invoice duplicate protection. | Implemented and verified | test_candidate, test_lost, test_http_invoice and local unique constraints. |
| AC-19 | Concurrent queue protection. | Implemented and verified | test_19_enqueue, test_payment_enqueue_race, test_protocol_race, test_invoice_send_race and test_payment_send_race use independent PostgreSQL workers. |
| AC-20 | Invoice-before-payment dependency. | Partially implemented | test_source, test_dependency_matrix and test_multi. Historical cutover cases are restricted. |
| AC-21 | Partial payment allocation. | Implemented and verified | test_partial verifies exact receipt and open amount. |
| AC-22 | Multiple payment allocation. | Implemented and verified | test_sequential verifies three successive receipts. |
| AC-23 | Multiple invoice allocation. | Implemented and verified | test_demonstration verifies USD 10,000 across three invoices. |
| AC-24 | Over-allocation protection. | Implemented and verified | test_balance_and_cutover, test_external_balance and test_lost_overlap. Desktop race remains. |
| AC-25 | Unallocated payment protection. | Implemented and verified | test_source and test_mixed. |
| AC-26 | Payment duplicate protection. | Partially implemented | test_mixed, test_lost_overlap, test_partial and SQL operation key. Live duplicate review remains unverified. |
| AC-27 | Closed-date protection. | Implemented and verified | test_dates, test_date_policy and test_change_after_queue |
| AC-28 | Closing date revalidation. | Implemented and verified | test_cutoff_changed, test_changed_remote_period and test_change_after_queue verify the Desktop cutoff and manager cutoff. |
| AC-29 | Failed response integrity. | Implemented and verified | test_rejection and test_unknown_status. Other errors stay uncertain. |
| AC-30 | Communication failure recovery. | Partially implemented | test_lost, test_timeout, test_interruption and the two-process test_abandoned_claim check. Device interruption pending. |
| AC-31 | Lost acknowledgement recovery. | Partially implemented | test_invoice_recovery_review, test_lost_investigation, test_lost_overlap, test_lost and test_recovery_conflict. No automatic replay. |
| AC-32 | Duplicate acknowledgement handling. | Implemented and verified | test_http_invoice, test_partial and test_conflicting_ack. Limited to active session. |
| AC-33 | Remote amount differences. | Implemented and verified | test_mismatch, test_comparison_matrix, test_difference and test_compare. USD only. |
| AC-34 | External record changes. | Implemented and verified | test_external_balance, test_missing_readback, test_external_change and test_missing_remote. Operator-requested readback and reconciliation. See test_changed_receipt and test_reconciliation_changes. |
| AC-35 | Audit integrity. | Implemented and verified | Foundation guards, test_lost and test_source_change. Protected job, attempt and comparison history. |
| AC-36 | Credential confidentiality. | Implemented and verified | test_http monitors authentication logs. Financial XML restricted in test_lost. |
| AC-37 | Malicious XML rejection. | Implemented and verified | test_xml, callback allowlist and tests/check_contract.py |
| AC-38 | RPC and ORM security. | Implemented and verified | test_native_export_and_request, test_restricted_snapshot, test_authority, test_permission_withdrawn and test_http_invoice. Operator UI in Chrome. |
| AC-39 | Multi-company isolation. | Implemented and verified | test_company_scope, test_operator_scope, test_cross_company_selection, test_restricted_snapshot and test_http_invoice deny foreign batches, snapshots and bindings. |
| AC-40 | Financial batch control totals. | Implemented and verified | test_demonstration, test_mixed, test_batch_and_access, test_rejection, test_lost and test_difference compare counts, expected, accepted, verified and delta totals. |
| AC-41 | Inventory side-effect prevention. | Implemented and verified | test_master_constraints blocks inventory items. Live inventory and COGS inspection pending. |
| AC-42 | Unsupported currency protection. | Implemented and verified | test_adjustment_and_currency and test_edge_documents reject EUR and test_rejections covers remote currency. |
| AC-43 | Real Desktop integration testing. | Blocked | Blocked pending genuine Enterprise 24.0 US USD and QBWC |
| AC-44 | Installation and upgrade regression. | Implemented and verified | See PHASE3.md, PHASE4.md and PHASE5.md for retention checks and synthetic binding. |
| AC-45 | Publication readiness. | Planned for final phase | Requires final verification, publication materials and live evidence |
