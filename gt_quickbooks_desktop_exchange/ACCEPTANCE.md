# Acceptance register

T numbers refer to P1-T01 through P1-T38. Named checks are in tests/test_foundation.py. Verification covers local behavior on the inspected Community revision. No mock result establishes Desktop interoperability.

| ID | Criterion | Status | Evidence or remaining scope |
|---|---|---|---|
| AC-01 | Fresh Community installation. | Implemented and verified | T01, T02, T37 |
| AC-02 | No Enterprise dependency. | Implemented and verified | T01, T02, T36 and dependency manifests |
| AC-03 | Independent company configuration. | Implemented and verified | T03–06, company B configuration |
| AC-04 | Authentication rejection. | Partially implemented | T07–09, T26. Private password checks only |
| AC-05 | Session expiry. | Implemented and verified | T08, T10 and ticket scope |
| AC-06 | Company file mismatch protection. | Partially implemented | T05. Synthetic fingerprint only |
| AC-07 | QBWC configuration. | Planned for a later phase | No QWC file or SOAP route |
| AC-08 | Remote reference discovery. | Planned for a later phase | T11–14 use fixtures only |
| AC-09 | Customer mapping validation. | Implemented and verified | T11–14 |
| AC-10 | Item mapping validation. | Implemented and verified | Reference categories test |
| AC-11 | Tax mapping validation. | Implemented and verified | Reference categories test |
| AC-12 | Account mapping validation. | Partially implemented | Reference categories test. Deposit rules lack dedicated coverage |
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
| AC-27 | Closed-date protection. | Implemented and verified | T31 and closed exception test |
| AC-28 | Closing date revalidation. | Partially implemented | T31, evidence age guard. No live refresh |
| AC-29 | Failed response integrity. | Partially implemented | Rejection test, T24–25. No protocol parser |
| AC-30 | Communication failure recovery. | Partially implemented | T22–23. Confirmed unsent versus unknown |
| AC-31 | Lost acknowledgement recovery. | Partially implemented | T22, T33. Replay blocked. Remote lookup deferred |
| AC-32 | Duplicate acknowledgement handling. | Partially implemented | T16–17, T24. Duplicate response processing pending |
| AC-33 | Remote amount differences. | Planned for a later phase | Readback workflow |
| AC-34 | External record changes. | Planned for a later phase | Readback workflow |
| AC-35 | Audit integrity. | Implemented and verified | T23–25, T34 and mapping snapshot test |
| AC-36 | Credential confidentiality. | Implemented and verified | T07–10. ORM, storage and rotation |
| AC-37 | Malicious XML rejection. | Planned for a later phase | No XML endpoint |
| AC-38 | RPC and ORM security. | Partially implemented | T09, T26, T34, ordinary creation guards. No protocol RPC |
| AC-39 | Multi-company isolation. | Implemented and verified | T13, T27–30, company B and ticket scope |
| AC-40 | Financial batch control totals. | Planned for a later phase | T32 checks job counts only |
| AC-41 | Inventory side-effect prevention. | Planned for a later phase | Item export policy deferred |
| AC-42 | Unsupported currency protection. | Partially implemented | Unsupported remote test. No financial export |
| AC-43 | Real Desktop integration testing. | Blocked | No licensed Desktop test environment confirmed |
| AC-44 | Installation and upgrade regression. | Implemented and verified | T02, T36–38 and same-version upgrade |
| AC-45 | Publication readiness. | Planned for a later phase | Requires all later phases and live evidence |
