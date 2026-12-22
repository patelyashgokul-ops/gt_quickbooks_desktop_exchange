# Acceptance register

T numbers refer to Phase 1. See [Phase 2 evidence](PHASE2.md) for test names, commands and limitations. Verification covers the inspected Community revision and synthetic data only. [Phase 3 report](PHASE3.md) records actual executions. References to methods indicate coverage, not live certification.

| ID | Criterion | Status | Evidence or remaining scope |
|---|---|---|---|
| AC-01 | Fresh Community installation. | Implemented and verified | T01, T02, T37 |
| AC-02 | No Enterprise dependency. | Implemented and verified | T01, T02, T36 and dependency manifests |
| AC-03 | Independent company configuration. | Implemented and verified | Independent file setup, tenant and company tests |
| AC-04 | Authentication rejection. | Implemented and verified | test_auth, test_limit and test_suspended |
| AC-05 | Session expiry. | Implemented and verified | test_expired, test_scope and legacy ticket scope |
| AC-06 | Company file mismatch protection. | Partially implemented | test_wrong_file, test_missing_marker, test_file_changed_mid_scan and test_no_identity_replacement. Clones can retain markers |
| AC-07 | QBWC configuration. | Partially implemented | test_qwc, test_invalid_origin. Client import pending |
| AC-08 | Remote reference discovery. | Partially implemented | test_http, test_discovery, test_distributor_refresh and test_interruption. Real list behavior pending |
| AC-09 | Customer mapping validation. | Partially implemented | Commercial partner and current discovery projection. See test_master_constraints. |
| AC-10 | Item mapping validation. | Partially implemented | Variant, income, unit and item taxability checks. See test_master_constraints. |
| AC-11 | Tax mapping validation. | Partially implemented | test_invalid_taxes, test_mixed_exempt and test_posted cover the strict US subset. |
| AC-12 | Account mapping validation. | Partially implemented | test_master_constraints checks income and AR. Actual ledger inspection is pending. |
| AC-13 | Draft invoice protection. | Implemented and verified | test_eligibility and test_posted |
| AC-14 | Cancelled invoice protection. | Implemented and verified | test_structure |
| AC-15 | Unsupported structure protection. | Partially implemented | test_structure, test_invalid_taxes and test_master_constraints. Additional exotic cases remain. |
| AC-16 | Remote invoice amount verification. | Partially implemented | test_http_invoice, test_difference and test_compare. Live evidence pending. |
| AC-17 | Remote transaction binding. | Partially implemented | test_http_invoice and test_review. Independent device checks pending. |
| AC-18 | Invoice duplicate protection. | Partially implemented | test_candidate, test_lost, test_http_invoice and local unique constraints. |
| AC-19 | Concurrent queue protection. | Implemented and verified | T19–20, concurrent PostgreSQL workers |
| AC-20 | Invoice-before-payment dependency. | Partially implemented | _payment_identity, test_difference and test_external_change. No allocation. |
| AC-21 | Partial payment allocation. | Planned for a later phase | Reconciliation workflow |
| AC-22 | Multiple payment allocation. | Planned for a later phase | Reconciliation workflow |
| AC-23 | Multiple invoice allocation. | Planned for a later phase | Reconciliation workflow |
| AC-24 | Over-allocation protection. | Planned for a later phase | Reconciliation workflow |
| AC-25 | Unallocated payment protection. | Planned for a later phase | Reconciliation workflow |
| AC-26 | Payment duplicate protection. | Partially implemented | Document key and nullable-safe uniqueness. Payment workflow pending |
| AC-27 | Closed-date protection. | Implemented and verified | test_dates and test_change_after_queue |
| AC-28 | Closing date revalidation. | Partially implemented | test_change_after_queue, test_period_missing and test_dates. Desktop race remains. |
| AC-29 | Failed response integrity. | Partially implemented | test_rejection and test_unknown_status. Other errors stay uncertain. |
| AC-30 | Communication failure recovery. | Partially implemented | test_lost, test_timeout and test_interruption. Device interruption pending. |
| AC-31 | Lost acknowledgement recovery. | Partially implemented | test_lost and test_recovery_conflict. No automatic replay. |
| AC-32 | Duplicate acknowledgement handling. | Partially implemented | test_http_invoice and test_conflicting_ack. Limited to active session. |
| AC-33 | Remote amount differences. | Partially implemented | test_difference and test_compare. USD only. |
| AC-34 | External record changes. | Partially implemented | test_external_change and test_missing_remote. Operator-requested readback only. |
| AC-35 | Audit integrity. | Implemented and verified | Foundation guards, test_lost and test_source_change. Protected job, attempt and comparison history. |
| AC-36 | Credential confidentiality. | Implemented and verified | test_http monitors authentication logs. Financial XML restricted in test_lost. |
| AC-37 | Malicious XML rejection. | Implemented and verified | test_xml, callback allowlist and tests/check_contract.py |
| AC-38 | RPC and ORM security. | Partially implemented | test_authority and test_batch_and_access. Full deployment review pending. |
| AC-39 | Multi-company isolation. | Partially implemented | test_scope, test_batch_and_access and per-company record rules. Restricted accounting combinations require further testing. |
| AC-40 | Financial batch control totals. | Partially implemented | test_batch_and_access, test_http_invoice and test_difference. Partial exceptions and large batches need broader coverage. |
| AC-41 | Inventory side-effect prevention. | Partially implemented | test_master_constraints blocks inventory items. Live inventory and COGS inspection pending. |
| AC-42 | Unsupported currency protection. | Partially implemented | USD cent checks in preflight and existing test_rejections. Currency variants need broader coverage. |
| AC-43 | Real Desktop integration testing. | Blocked | Blocked pending genuine Enterprise 24.0 US USD and QBWC |
| AC-44 | Installation and upgrade regression. | Implemented and verified | See PHASE3.md for retained records, synthetic approval and installation evidence. |
| AC-45 | Publication readiness. | Planned for a later phase | Requires all later phases and live evidence |
