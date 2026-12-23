# Phase 3 test traceability

Each row points to a relevant scenario. Grouped assertions are not independent test passes. The last column identifies narrower coverage or inspection. Read [execution results](PHASE3.md) before interpreting the evidence.

| ID | Requirement | Scenario | Scope |
|---|---|---|---|
| P3-T01 | Valid posted USD customer invoice eligible. | TestInvoices.test_posted | Local scenario |
| P3-T02 | Draft invoice rejected. | TestInvoices.test_eligibility | Local scenario |
| P3-T03 | Cancelled invoice rejected. | TestInvoices.test_structure | Local scenario |
| P3-T04 | Vendor bill rejected. | TestInvoices.test_structure | Local scenario |
| P3-T05 | Customer credit note rejected. | TestInvoices.test_structure | Local scenario |
| P3-T06 | Unsupported currency rejected. | TestInvoiceEdges.test_edge_documents | Local scenario |
| P3-T07 | Cross-company invoice rejected. | TestInvoiceEdges.test_cross_company_selection | Mixed and foreign companies rejected |
| P3-T08 | Missing customer mapping blocks export. | TestInvoices.test_eligibility | Local scenario |
| P3-T09 | Inactive customer mapping blocks export. | TestInvoices.test_master_constraints | Local scenario |
| P3-T10 | Missing product mapping blocks export. | TestInvoices.test_eligibility | Local scenario |
| P3-T11 | Unsupported inventory-effect item rejected. | TestInvoices.test_master_constraints | Local scenario |
| P3-T12 | Invalid receivable account rejected. | TestInvoices.test_master_constraints | Local scenario |
| P3-T13 | Revenue account mismatch rejected. | TestInvoices.test_master_constraints | Local scenario |
| P3-T14 | Unsupported unit conversion rejected. | TestInvoiceEdges.test_edge_documents | Local scenario |
| P3-T15 | Unsupported negative line rejected. | TestInvoices.test_eligibility | Local scenario |
| P3-T16 | Unsupported zero-value invoice rejected. | TestInvoices.test_eligibility | Local scenario |
| P3-T17 | Paid invoice retains original invoice total. | TestInvoices.test_paid | Local scenario |
| P3-T18 | Partially paid invoice retains original total. | TestInvoices.test_paid | Local scenario |
| P3-T19 | Ordinary untaxed invoice amounts preserved. | TestInvoices.test_mixed_exempt | Local scenario |
| P3-T20 | Multiple invoice line totals preserved. | TestInvoices.test_posted | Local scenario |
| P3-T21 | Supported fractional quantity preserved. | TestInvoices.test_posted | Local scenario |
| P3-T22 | Supported ordinary line discount preserved. | TestInvoices.test_posted | Local scenario |
| P3-T23 | Nonrepresentable discount blocked. | TestInvoices.test_eligibility | Local scenario |
| P3-T24 | Unsupported rate precision blocked. | TestInvoices.test_eligibility | Effective rate after discount |
| P3-T25 | Tax-exempt invoice correctly represented. | TestInvoices.test_mixed_exempt | Local scenario |
| P3-T26 | Supported single-rate sales tax correct. | TestInvoices.test_posted | Local scenario |
| P3-T27 | Mixed taxable and exempt lines correct. | TestInvoices.test_mixed_exempt | Local scenario |
| P3-T28 | Unsupported compound tax blocked. | TestInvoices.test_invalid_taxes | Local scenario |
| P3-T29 | Unsupported price-included tax blocked. | TestInvoices.test_invalid_taxes | Local scenario |
| P3-T30 | Unsupported tax-rate combinations blocked. | TestInvoices.test_invalid_taxes | Local scenario |
| P3-T31 | Nonrepresentable tax rounding blocked. | TestInvoices.test_invalid_taxes | Local scenario |
| P3-T32 | Source posted receivable total validated. | TestInvoiceEdges.test_posted_receivable | One-cent receivable discrepancy in rolled-back fixture |
| P3-T33 | Remote original total compared correctly. | TestInvoices.test_http_invoice | Local scenario |
| P3-T34 | Remote outstanding balance not mistaken for original invoice total. | TestInvoices.test_http_invoice | Local scenario |
| P3-T35 | Due date preserved. | TestInvoices.test_http_invoice | Explicit due date in snapshot and readback |
| P3-T36 | Unsupported installment terms rejected. | TestInvoiceEdges.test_edge_documents | Local scenario |
| P3-T37 | No artificial balancing lines created. | check_contract.py | Local scenario |
| P3-T38 | Invoice dated before closing date blocked. | TestInvoices.test_dates | Local scenario |
| P3-T39 | Invoice dated on closing date blocked. | TestInvoices.test_dates | Local scenario |
| P3-T40 | Eligible date after closing date accepted. | TestInvoices.test_dates | Local scenario |
| P3-T41 | Stale closing-date verification blocks dispatch. | TestInvoices.test_dates | Local scenario |
| P3-T42 | Changed closing date invalidates queued export. | TestInvoices.test_changed_remote_period | Live callback simulation and separate protective cutoff test |
| P3-T43 | Invoice before approved exchange start blocked. | TestInvoices.test_cutover | Local scenario |
| P3-T44 | First eligible exchange date handled correctly. | TestInvoices.test_cutover | Local scenario |
| P3-T45 | Unsupported accounting date mismatch blocked. | TestInvoiceEdges.test_edge_documents | Local scenario |
| P3-T46 | Source dates never silently modified. | TestInvoices.test_cutover | Local scenario |
| P3-T47 | Unverified cutover policy blocks financial export. | TestInvoices.test_cutover | Local scenario |
| P3-T48 | Financial snapshot preserves source amounts. | TestInvoices.test_posted | Local scenario |
| P3-T49 | Snapshot preserves approved mapping identities. | TestInvoiceEdges.test_restricted_snapshot | Snapshot map ID, ListID and hash |
| P3-T50 | Source fingerprint deterministic. | TestInvoices.test_posted | Local scenario |
| P3-T51 | Financial source change detected. | TestInvoices.test_integrity_before_add | Local scenario |
| P3-T52 | Relevant mapping change detected. | TestInvoices.test_snapshot_stale | Local scenario |
| P3-T53 | Payment residual change does not incorrectly change the original invoice fingerprint. | TestInvoices.test_paid | Local scenario |
| P3-T54 | Dispatched snapshot cannot be edited. | TestInvoices.test_http_invoice | Manager cannot overwrite snapshot after dispatch |
| P3-T55 | Dispatched snapshot cannot be deleted by ordinary users. | TestInvoices.test_lost | Local scenario |
| P3-T56 | Post-dispatch source divergence creates exception. | TestInvoices.test_source_change | Local scenario |
| P3-T57 | No automatic replacement invoice created after source divergence. | TestInvoices.test_source_change | Local scenario |
| P3-T58 | Repeated export click creates one logical job. | TestInvoices.test_batch_and_access | Local scenario |
| P3-T59 | Concurrent queue insertion prevents duplicates. | TestConcurrency.test_19_enqueue | Shared queue race |
| P3-T60 | Concurrent sessions cannot dispatch the same job. | TestConcurrency.test_protocol_race and TestConcurrency.test_invoice_send_race | Competing authentication and simultaneous dispatch callbacks on separate database workers |
| P3-T61 | Acknowledged invoice cannot be exported again. | TestInvoices.test_http_invoice | Repeated preflight before InvoiceQuery |
| P3-T62 | Verified invoice cannot be exported again. | TestInvoices.test_http_invoice | Local scenario |
| P3-T63 | Uncertain invoice cannot create a new Add job. | TestInvoices.test_lost | Local scenario |
| P3-T64 | Remote reference collision blocks automatic Add. | TestInvoices.test_candidate | Local scenario |
| P3-T65 | Pre-existing remote invoice requires review. | TestInvoices.test_candidate | Local scenario |
| P3-T66 | Ambiguous candidate cannot be auto-linked. | TestInvoices.test_ambiguous | Local scenario |
| P3-T67 | Verified existing transaction binding protected. | TestInvoices.test_review and TestInvoices.test_http_invoice | Reviewed binding and immutable identity |
| P3-T68 | Conflicting remote TxnID cannot be reassigned. | TestFoundation.test_17_remote | Local scenario |
| P3-T69 | Source fingerprint change does not bypass existing financial operation identity. | TestInvoices.test_source_change | Changed source on bound job |
| P3-T70 | Financial writes disabled by default. | TestInvoices.test_posted | Local scenario |
| P3-T71 | Unauthorized write request blocked. | TestInvoices.test_permission_withdrawn | Loss of manager group before dispatch |
| P3-T72 | Wrong company file blocks financial dispatch. | TestInvoices.test_wrong_file | Local scenario |
| P3-T73 | Valid InvoiceAdd XML generated. | check_contract.py | Local scenario |
| P3-T74 | InvoiceAdd element ordering verified. | check_contract.py | Local scenario |
| P3-T75 | Unsupported schema elements excluded. | check_contract.py | Local scenario |
| P3-T76 | Special characters escaped correctly. | check_contract.py | Local scenario |
| P3-T77 | Field length validation enforced. | TestInvoiceEdges.test_edge_documents | Local scenario |
| P3-T78 | Exact request evidence persisted before dispatch. | TestInvoices.test_http_invoice | Local scenario |
| P3-T79 | Financial request correlation validated. | TestInvoices.test_uncorrelated | Local scenario |
| P3-T80 | Valid acknowledgement creates one binding. | TestInvoices.test_http_invoice | Local scenario |
| P3-T81 | Duplicate acknowledgement is idempotent. | TestInvoices.test_http_invoice | Local scenario |
| P3-T82 | Conflicting acknowledgement creates exception. | TestInvoices.test_conflicting_ack | Local scenario |
| P3-T83 | Unknown remote status handled conservatively. | TestInvoices.test_unknown_status | Local scenario |
| P3-T84 | Valid remote rejection not marked successful. | TestInvoices.test_rejection | Local scenario |
| P3-T85 | ReceivePaymentAdd remains disabled. | check_contract.py | Local scenario |
| P3-T86 | InvoiceMod, InvoiceDel and arbitrary write requests remain blocked. | check_contract.py | Local scenario |
| P3-T87 | Stable recovery identifier generated. | TestInvoices.test_http_invoice | Checked across callbacks |
| P3-T88 | Recovery identifier schema constraints enforced. | check_contract.py | Local scenario |
| P3-T89 | Original request evidence remains immutable. | TestInvoices.test_lost | Local scenario |
| P3-T90 | Lost acknowledgement marks operation uncertain. | TestInvoices.test_lost | Local scenario |
| P3-T91 | Timeout does not automatically create a new Add. | TestInvoices.test_timeout | Local scenario |
| P3-T92 | Original recovery identity retained. | TestInvoices.test_lost | Local scenario |
| P3-T93 | Recovery response correlated with original job. | TestInvoices.test_wrong_recovery_id | Conflicting message-set identity rejected without replay |
| P3-T94 | Recovery checksum conflict handled safely. | TestInvoices.test_recovery_conflict | Local scenario |
| P3-T95 | Missing recovery information does not prove remote transaction absence. | TestInvoices.test_lost_search_empty | Local scenario |
| P3-T96 | Unsafe replay after closing-date change blocked. | TestInvoices.test_uncertain_after_changes | Original uncertain job retained after period change |
| P3-T97 | Unsafe replay after source change blocked. | TestInvoices.test_uncertain_after_changes | Draft reset cannot enable a new Add |
| P3-T98 | Remote cleanup does not trigger another Add. | TestInvoices.test_cleanup_failure | Local scenario |
| P3-T99 | Unresolved recovery information is preserved. | TestInvoices.test_lost_search_empty | No matching result after loss |
| P3-T100 | Uncertain operation cannot be manually marked successful without verified evidence. | TestInvoices.test_lost | No direct ORM transition |
| P3-T101 | InvoiceQuery retrieves the bound TxnID. | TestInvoices.test_http_invoice | Local scenario |
| P3-T102 | Matching invoice total verified. | TestInvoices.test_http_invoice | Local scenario |
| P3-T103 | Untaxed subtotal difference detected. | TestInvoices.test_compare | Local scenario |
| P3-T104 | Tax amount difference detected. | TestInvoices.test_compare | Local scenario |
| P3-T105 | Original invoice total difference detected. | TestInvoices.test_difference | Local scenario |
| P3-T106 | Customer identity difference detected. | TestInvoices.test_compare | Local scenario |
| P3-T107 | Transaction date difference detected. | TestInvoices.test_compare | Local scenario |
| P3-T108 | Due-date difference detected. | TestInvoices.test_compare | Local scenario |
| P3-T109 | Missing remote transaction creates exception. | TestInvoices.test_missing_remote | Local scenario |
| P3-T110 | Financial mismatch preserves acknowledged binding. | TestInvoices.test_difference | Local scenario |
| P3-T111 | Verification history remains intact. | TestInvoices.test_external_change | Local scenario |
| P3-T112 | Dependent payment readiness blocked when invoice verification fails. | TestInvoices.test_difference | Local scenario |
| P3-T113 | Unsupported ledger-verification claim is not reported as proven. | TestInvoices.test_http_invoice | Scope inspected in code and UI |
| P3-T114 | Mixed eligible and blocked selection handled. | TestInvoices.test_batch_and_access | Local scenario |
| P3-T115 | Eligible batch control totals accurate. | TestInvoices.test_batch_and_access | Local scenario |
| P3-T116 | Failed invoices excluded from successful totals. | TestInvoices.test_rejection | No accepted or verified revenue |
| P3-T117 | Repeated acknowledgement does not inflate totals. | TestInvoices.test_http_invoice | Local scenario |
| P3-T118 | Batch uncertainty reflected correctly. | TestInvoices.test_lost | Uncertain child and zero verified total |
| P3-T119 | Viewer cannot queue invoices. | TestInvoiceEdges.test_restricted_snapshot | Viewer denied wizard access |
| P3-T120 | Operator cannot enable financial write permission. | TestInvoices.test_authority | Local scenario |
| P3-T121 | Unauthorized source invoice access rejected. | TestInvoices.test_authority | Local scenario |
| P3-T122 | Cross-company batch creation rejected. | TestInvoiceEdges.test_cross_company_selection | Mixed-company wizard queue rejected |
| P3-T123 | Cross-company snapshot access rejected. | TestInvoiceEdges.test_restricted_snapshot | Foreign manager denied snapshot and job access |
| P3-T124 | Cross-company binding access rejected. | TestInvoices.test_http_invoice | Foreign manager denied binding and comparison access |
| P3-T125 | Direct ORM transition bypass rejected. | TestInvoices.test_lost | Local scenario |
| P3-T126 | Unauthorized raw financial request access rejected. | TestInvoices.test_lost | Local scenario |
| P3-T127 | Completed financial audit history protected. | TestInvoices.test_http_invoice | Deletion of completed evidence denied |
| P3-T128 | No unintended Odoo accounting entries created. | TestInvoices.test_http_invoice | Account move count compared before and after the cycle |
| P3-T129 | Financial dispatch cannot bypass company-file verification. | TestInvoices.test_wrong_file | Local scenario |
| P3-T130 | No production fake success mode exists. | TestInvoices.test_invoice_browser | Default-off interlock verified in Chrome and by inspection |
