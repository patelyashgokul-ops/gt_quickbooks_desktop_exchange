# Phase 4 • customer payment exchange

**PHASE 4 COMPLETE — READY FOR PHASE 5** within the documented local scope.

**REAL QUICKBOOKS FINANCIAL INTEROPERABILITY NOT VERIFIED — MANDATORY PUBLICATION GATE REMAINS OPEN**

## Final results

**163 distinct addon tests passed across the full run and one targeted retest. Zero unresolved test failures, zero errors and no skipped addon methods.** The ten Phase 4 Desktop scenarios A—J were not run. The nine earlier invoice device cases also remain outstanding.

The last complete run, p4finish.log, recorded 162 passes and one failure out of 163. All 34 TestPayments methods passed, as did both PostgreSQL payment races. The single failure was TestTransport.test_http. Its temporary logger saw no message even though the HTTP access record was present in the server log. The response can reach the client before the worker finishes logging. The test now waits up to five seconds for the connector access record before detaching its handler. Both the nonempty-log and secret-exclusion assertions remain. No production behavior changed after that run. The isolated rerun in p4http.log passed one of one. The whole suite was not rerun after that test-only fix.

The USD 10,000 demonstration produced a single simulated Add with USD 5,000, 4,000 and 1,000 applied and USD 2,000 open on the third invoice. A separate test matched a real Odoo bank statement to the clearing line after verification and found the original job still had one attempt. All Desktop responses were synthetic.

## Environment and scope

Windows, Python 3.14.6, PostgreSQL and Odoo 20.0 Community revision 296f75f32e96875088f17b95bc6ae31032cef3b1. The addon is outside a Git worktree. All changes are in the existing addon and disposable project .test files. No Odoo, vendor or other addon source was edited. No marketplace HTML or release package was built.

Reviewed the company-file and manager boundaries, SOAP callback paths, session locks and expiry, discovery and mapping projections, the job state machine, attempts, bindings, invoice snapshots and readback, exception resolution and the previous acceptance register. The prior-phase baseline executed 127 addon methods plus two Odoo web tests with zero failures and errors on a new database.

The [administrator guide](PAYMENTS.md) describes eligible payments, exclusions, setup, recovery and a simulated demonstration. The [protocol notes](PROTOCOL.md) explain the Intuit definitions used, element order, recovery limits and unresolved device checks. See [scenario coverage](P4_TESTS.md) and the [45 acceptance criteria](ACCEPTANCE.md).

## Accounting and control design

- Inspected account.payment create, action_post, _seek_for_lines and the outstanding-account computation, move and journal line origins, account.partial.reconcile currency fields, account payment method lines, journal defaults and statement counterparts. Community can fill an outstanding account automatically. An explicitly configured destination is required even if a fallback produces a posted entry. Posted recognition is independent of subsequent bank matching.
- An inbound customer receipt has one positive debit and one AR credit, equal USD amounts and no other lines. Only the credit's direct matched_debit_ids can supply allocations. The debit side must be an eligible invoice receivable. Exact matching amounts and partial IDs are preserved by invoice. No full-reconciliation traversal, residual inference, pro rata distribution, zero tolerance adjustment or bank entry creation occurs.
- One payment job has a private versioned snapshot, source and allocation hashes, mapped ListIDs, edit sequences, policy, accounting references and amounts. Frozen rows preserve partial IDs and amounts independently of their source record lifetime. Unique job and invoice identities constrain allocations. Mapping changes and bank settlement do not create new payment identities. Invoice readiness now compares the approvals and remote details actually used by that invoice. Approving a new payment mapping no longer invalidates unrelated historical invoices.
- Manager receipt authorization, invoice readiness, fresh discovery, file identity and both code interlocks are required for financial dispatch. Approval alone cannot enable writes. Odoo ACLs and company rules apply alongside document access checks. Operators can validate, queue and request verification. Manager review requires evidence. Raw requests and private snapshots are excluded from ordinary access.
- The existing one-run-per-connection database index and connection row lock serialize callbacks. Ordered invoice job locks and durable allocation rows coordinate overlaps across sessions. An earlier uncertain, unverified, divergent or unresolved application prevents a competing Add. A confirmed rejected job contributes no application. A later queued job must read balances again. Odoo's transaction boundary commits the immutable request, attempt, session, recovery identity and checksum before returning financial XML.
- The opening baseline is the verified original amount less verified applications. Local residuals already reflect local reconciliation. Unexplained external cash, credits or cutover adjustments block new applications. No editable opening adjustment exists. A QB user can still change the file between query and Add. This is a distributed race. Rejection, uncertainty, binding and verification are separate outcomes.
- A valid acknowledgement binds one receipt TxnID. Payment readback compares the full allocation map, header and unused amount. The invoice query after it checks the resulting balances. The comparison history preserves any mismatch. Only verified, non-divergent jobs without unresolved issues contribute to verified receipt and application totals. Source changes after dispatch cause investigation without automatic remote modifications.
- A lost response preserves the exact original request. Search and candidate checks are read-only. An uncertain dispatch requires matching external identity, independent evidence and manager confirmation before linking. Verification and cleanup still follow. There is no automatic replay, status-only SDK recovery or automatic correction of a changed frozen operation.

## Changed files

New production files are payment_xml.py, models/receipts.py, models/payments.py, models/payment_flow.py and views/payments.xml. Updated __manifest__.py, invoice_xml.py, models/__init__.py, models/discovery.py, models/financial.py, models/foundation.py, models/invoices.py, models/preflight.py, models/queue.py, models/references.py, security/ir.access.csv, views/exchange.xml and views/invoices.xml.

Added tests/test_payments.py, PAYMENTS.md, P4_TESTS.md and this report. Updated tests/__init__.py, tests/test_invoices.py, tests/test_concurrency.py, tests/test_protocol.py, tests/check_contract.py, README.md, PROTOCOL.md and ACCEPTANCE.md.

## Reproduction and data retention

PowerShell from the project root. The IDs identify disposable test databases only. Use new names for a new run. The previous Phase 3 source was loaded before development for the baseline. Reproducing that baseline requires that revision. The concurrency tests commit synthetic fixtures. Never use an existing business database.

```powershell
$m='gt_quickbooks_desktop_exchange'
$env:QBD_DISPOSABLE='gtqbd_p1_72123da27b8f4280980bc514e8e977ab'
$a=@('odoo-20.0/odoo-bin','-c','odoo-20.0/odoo.conf','-d',$env:QBD_DISPOSABLE,
     '--stop-after-init','--without-demo','--max-cron-threads=0','--http-port=18212')
.venv/Scripts/python @a -i $m "--test-tags=/$m" --logfile=.test/p4base.log
.venv/Scripts/python @a -u $m "--test-tags=/${m}:TestPayments" --logfile=.test/p4first.log
.venv/Scripts/python @a "--test-tags=/${m}:TestPayments" --logfile=.test/p4second.log
.venv/Scripts/python @a -u $m "--test-tags=/$m" --logfile=.test/p4finish.log
.venv/Scripts/python .test/p4validate.py
.venv/Scripts/python custom_addons/gt_quickbooks_desktop_exchange/tests/check_contract.py
$env:QBD_DISPOSABLE='gtqbd_p1_b2123da27b8f4280980bc514e8e977ab'
$a[4]=$env:QBD_DISPOSABLE
$a[-1]='--http-port=18216'
.venv/Scripts/python @a -i $m --no-http --logfile=.test/p4new.log
$env:QBD_DISPOSABLE='gtqbd_p1_82123da27b8f4280980bc514e8e977ab'
$a[4]=$env:QBD_DISPOSABLE
$a[-1]='--http-port=18213'
.venv/Scripts/python @a "--test-tags=/${m}:TestTransport.test_http" --logfile=.test/p4http.log
```

The local .test/p4migration.py helper copied the documented Phase 3 disposable template gtqbd_p1_52e4322ab9a74b618022e381c351afd6 to a new database. The old template contained no binding. The seed operation added one explicitly synthetic invoice binding to the clone to exercise retention. It provides no remote evidence. The before/after checks compared IDs and digests of connection identity, job UUID/state/key/snapshot, audit payload hashes, mapping state and reference, and invoice binding identity. All 7 connections, 7 jobs including 4 snapshots, 161 events, 4 mappings and 1 synthetic binding matched following upgrade from 20.0.3.0.0 to 20.0.4.0.0.

```powershell
.venv/Scripts/python .test/p4migration.py clone
.venv/Scripts/python .test/p4migration.py seed
.venv/Scripts/python .test/p4migration.py before
$env:QBD_DISPOSABLE='gtqbd_p1_92123da27b8f4280980bc514e8e977ab'
$a[4]=$env:QBD_DISPOSABLE
$a[-1]='--http-port=18214'
.venv/Scripts/python @a --no-http -u $m --logfile=.test/p4upgrade.log
.venv/Scripts/python .test/p4migration.py after
```

## Limits and handoff

Bounded batches of 500 payments, 500 matches and 50 targets per receipt. Cutover assumes explained balances. Closed historical targets are held even for a current payment. Other legacy opening allocations, reassignment, corrections, card processing, deposits, FX and compound payment adjustments remain outside scope. Local validation reasons appear in the wizard and audit events. Persistent payment exceptions attach to queued operations. The preflight uses a text report and the job contains the navigable allocation table. A browser walkthrough of every new payment screen and a high-volume payment benchmark were not performed.

For Phase 5 the stable interfaces are the existing job and binding, allocation_ids with invoice_job_id, immutable snapshot hashes, comparison stages Before, Add, Readback and After, issue_ids, recovery and attempt evidence, and the source divergence check. Preserve the original logical operation and unresolved reservations in any future recovery or reporting work. No Phase 5 work was started.

## Verification record

The final clean installation completed in p4new.log. The registry loaded all 75 modules. p4upgrade.log and the before/after comparison cover the Phase 3 clone. The Python, XML, manifest, company-rule and ACL checks passed. The contract checker passed both SOAP bindings and eight WSDL operations, the earlier discovery and invoice variants and seven payment workflow requests against the US OSR definitions. The optional markdown2 dependency was unavailable.

Intermediate runs retained in the project .test directory are diagnostic evidence only. p4first exposed timestamp precision in the balance gate. Odoo's creation timestamp can include fractional seconds while the freshness clock has whole seconds. The check now compares at whole-second precision. p4second passed ten payment tests. p4suite and p4race exposed an inactive test approver. The fixture now uses an active manager. p4full exposed an invoice-specific validation message regression and a mistaken assumption that an empty payment method account always produces no entry. The invoice wording was restored and the lifecycle fixture now checks both the real Community fallback and an explicitly missing entry. p4final had already loaded the earlier lifecycle fixture. The corrected six-test run p4edge passed. A host reset interrupted p4close and p4install. Neither is counted. The fresh installation and full suite were restarted separately.

### Local exit evidence

| Gate | Scope |
|---|---|
| P4-01 | Prior-phase baseline and joint regression, plus retained identities on the upgraded clone. |
| P4-02–05 | Posted receipt eligibility, two direct matches, partial and successive receipts, and the three-invoice demonstration. |
| P4-06–07 | Dependency matrix, fresh invoice queries, two-worker database races and a lost acknowledgement blocking competing allocations. |
| P4-08–09 | Receipt account and method validation, posted precision, unsupported adjustments, explicit payment applications and Intuit OSR structural checks. |
| P4-10–11 | Unique jobs, repeated callbacks, conflicting identities, recovery ID checks, interruption, manager review and restored verification. |
| P4-12 | Simulated payment and invoice readback, amount and allocation comparisons, missing records and historical evidence. |
| P4-13 | Cutover, changed cutoff, blocked historical invoice and candidate checks. |
| P4-14 | Roles, accounting access, foreign company selections, immutable evidence and raw field restrictions. |
| P4-15 | Administrator guide, protocol notes, scenario register and AC-01 through AC-45. |

The local scope cannot establish genuine payment posting, tax or revenue effects, AR reduction, deposit destination, or the absence of duplicate Desktop transactions. No independent QuickBooks ledger evidence exists. Desktop A–J and the earlier invoice device checks remain release blockers.

