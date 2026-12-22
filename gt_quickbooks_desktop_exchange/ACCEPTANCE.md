# Acceptance register

T numbers refer to Phase 1. See [Phase 2 evidence](PHASE2.md) for test names, commands and limitations. Verification covers the inspected Community revision and synthetic data only.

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
| AC-09 | Customer mapping validation. | Implemented and verified | test_discovery and test_mapping_policy |
| AC-10 | Item mapping validation. | Implemented and verified | test_discovery and test_mapping_policy. Inventory posting excluded |
| AC-11 | Tax mapping validation. | Implemented and verified | test_reference_categories and test_mapping_policy. Financial tax verification deferred |
| AC-12 | Account mapping validation. | Partially implemented | test_discovery rejects Income for AR. Deposit rules need device verification |
| AC-13 | Draft invoice protection. | Partially implemented | Claim state guard only |
| AC-14 | Cancelled invoice protection. | Partially implemented | Claim state guard only |
| AC-15 | Unsupported structure protection. | Partially implemented | T12 and T29 validate model scope only |
| AC-16 | Remote invoice amount verification. | Planned for a later phase | Readback required |
| AC-17 | Remote transaction binding. | Partially implemented | T15–17, T29. Synthetic acknowledgement |
| AC-18 | Invoice duplicate protection. | Partially implemented | T16–19. Local uniqueness only |
| AC-19 | Concurrent queue protection. | Implemented and verified | T19–20, concurrent PostgreSQL workers |
| AC-20 | Invoice-before-payment dependency. | Partially implemented | Payment dependency test. Allocation selection deferred |
| AC-21 | Partial payment allocation. | Planned for a later phase | Reconciliation workflow |
| AC-22 | Multiple payment allocation. | Planned for a later phase | Reconciliation workflow |
| AC-23 | Multiple invoice allocation. | Planned for a later phase | Reconciliation workflow |
| AC-24 | Over-allocation protection. | Planned for a later phase | Reconciliation workflow |
| AC-25 | Unallocated payment protection. | Planned for a later phase | Reconciliation workflow |
| AC-26 | Payment duplicate protection. | Partially implemented | Document key and nullable-safe uniqueness. Payment workflow pending |
| AC-27 | Closed-date protection. | Implemented and verified | test_evidence and test_period_missing. Local checks only |
| AC-28 | Closing date revalidation. | Partially implemented | test_period_missing changes revision. Financial revalidation deferred |
| AC-29 | Failed response integrity. | Partially implemented | test_rejections and test_conflict. Financial responses deferred |
| AC-30 | Communication failure recovery. | Partially implemented | test_interruption, test_error and test_hresult. Reads only |
| AC-31 | Lost acknowledgement recovery. | Partially implemented | T22, T33. Replay blocked. Remote lookup deferred |
| AC-32 | Duplicate acknowledgement handling. | Partially implemented | test_discovery and test_protocol_race. Financial acknowledgements deferred |
| AC-33 | Remote amount differences. | Planned for a later phase | Readback workflow |
| AC-34 | External record changes. | Planned for a later phase | Readback workflow |
| AC-35 | Audit integrity. | Implemented and verified | P1 snapshot, immutability and run event evidence |
| AC-36 | Credential confidentiality. | Implemented and verified | test_http log monitor, test_auth, test_qwc and test_completion |
| AC-37 | Malicious XML rejection. | Implemented and verified | test_xml and test_http. Bounded XML and action allowlist |
| AC-38 | RPC and ORM security. | Partially implemented | P1 access tests and test_discovery approval restrictions. External deployment testing pending |
| AC-39 | Multi-company isolation. | Implemented and verified | test_scope, test_ticket_scope, test_discovery and company record rules |
| AC-40 | Financial batch control totals. | Planned for a later phase | T32 checks job counts only |
| AC-41 | Inventory side-effect prevention. | Partially implemented | test_mapping_policy excludes inventory. Export deferred |
| AC-42 | Unsupported currency protection. | Partially implemented | test_rejections and test_mapping_policy. No financial validation |
| AC-43 | Real Desktop integration testing. | Blocked | Blocked pending genuine Enterprise 24.0 US USD and QBWC |
| AC-44 | Installation and upgrade regression. | Implemented and verified | Phase 1 database upgraded and separate fresh installation. See PHASE2.md |
| AC-45 | Publication readiness. | Planned for a later phase | Requires all later phases and live evidence |
