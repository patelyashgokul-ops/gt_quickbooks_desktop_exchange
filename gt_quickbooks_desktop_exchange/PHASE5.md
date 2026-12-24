# Phase 5 verification report

**REAL QUICKBOOKS FINANCIAL INTEROPERABILITY NOT VERIFIED — MANDATORY PUBLICATION GATE REMAINS OPEN**

This is a qualification build. Keep both financial write locks in place. The local evidence below covers Odoo and simulated connector responses. No production company was used. No Phase 6 assets or release package were produced.

## Environment and change inventory

Windows, Python 3.14.6, PostgreSQL 18.4, Chrome 159.0.8154.113 and Odoo 20.0 Community at 296f75f32e96875088f17b95bc6ae31032cef3b1. Inspected the local Community ORM and security infrastructure, accounting and reconciliation models, mail activities, web client, test runner and browser support. The add-on directory has no independent git revision. The comparison baseline is the project .test/p5prior copy. Phase 4 passed 163 add-on and two web tests before changes.

The single add-on now declares 20.0.5.0.0 with account and mail. No Odoo core, vendor or external service changes.

| Area | Added | Modified |
|---|---|---|
| Root | OPERATIONS.md, P5_TESTS.md, PHASE5.md | __manifest__.py, README.md, ACCEPTANCE.md |
| models/ | recovery.py, reconciliation.py, issues.py, dashboard.py | __init__.py, foundation.py, discovery.py, protocol.py, queue.py, financial.py, invoices.py, payments.py |
| Security and views | views/operations.xml | security/ir.access.csv, views/exchange.xml, views/invoices.xml |
| static/src/ | dashboard.js, dashboard.xml, dashboard.scss | |
| tests/ | test_operations.py | __init__.py, test_concurrency.py, test_payments.py |

## Delivery uncertainty and financial controls

A locked job and unique recovery case retain the original operation, exact request, request digest, attempt, set identity and observations. Session loss or expiry after dispatch creates uncertainty. Maintenance in a second process identified one abandoned dispatch and confirmed seven case and attempt pairs after two passes. Repeated maintenance created no duplicate case. Two independent workers also exercised competing invoice and receipt sends and investigations. Late closed-ticket responses cannot establish success.

Reviewed the cached [Intuit SDK Programmer’s Guide](https://static.developer.intuit.com/resources/QBSDK_ProGuide.pdf), chapter 31 and table 31-1, alongside the WSDL and US OSR material in [protocol notes](PROTOCOL.md). The live guide could not be retrieved during this check. The SDK describes looking up prior state using matching old and new identifiers. A new-ID submission can execute. A retained checksum or absent stored response cannot establish safe replay. Identifiers are limited to 23 characters and exclude colon and path separators. Contract checks cover eight operations, both SOAP bindings, nine queries, 22 US variants and negative controls, five invoice requests and seven payment requests. These checks cannot establish client behavior.

| SDK set result | Policy |
|---|---|
| 0 | Inspect the transaction status separately. Require identity and financial readback. |
| 600 during cleanup | Record missing cleanup state separately. No new Add. |
| 9001 | Preserve checksum conflict for investigation. |
| 9002 | Missing response leaves outcome unknown. |
| 9004 | Invalid identifier needs investigation. |
| 9005 | Suspend financial writes for storage review. |
| Other or malformed | Fail closed and preserve evidence. |

No status-only recovery or replay of a dispatched financial Add is enabled. This includes sent rejections. Cleanup targets one ID. Managers can recheck identical never-sent work after correction. Candidate searches are read-only. An empty, partial or ambiguous result cannot authorize a replacement. A lost acknowledgement needs corroboration including ExternalGUID, evidence review and exact TxnID verification. A receipt requires application and invoice balance verification. An unresolved operation may remain blocked indefinitely.

Restore reporting and storage failure impose holds. Re-enrollment preserves historical bindings. Require refreshed masters, investigation of outstanding jobs, fresh reconciliation, supported resolution and renewed approvals. Identical file markers may survive cloning. Administrator reporting is essential.

## Reconciliation, exceptions and reporting

A selected set or date and connection wizard queues up to 200 documents. Each authenticated read cycle checks one exact ID. Read failures have bounded delays of 5 and 25 minutes and three attempts in total. Exhausted work stays incomplete. Separate observations carry timestamps. They cannot prove an atomic state of Desktop. Reconciliation never writes to either ledger.

Compare original subtotal, tax and total separately from remaining balance. Compare receipts by exact invoice allocation set and amounts, unapplied amount and financial attributes. Changed edit sequence alone does not establish monetary change. Missing remote records, changed originals or applications, stale observations, local resets, reversals and unreconciliation require review. Source fingerprint checks and operator-requested reads complement each other.

Verified original less unique verified applications gives the expected managed open amount. A queued USD 2,000 against USD 10,000 with USD 6,000 verified explains a local USD 2,000 versus Desktop USD 4,000 gap. Observed USD 3,500 leaves USD −500 unexplained. Uncertain receipts and legacy opening balances without dispatch evidence cannot establish agreement. No editable legacy allocation baseline is supplied.

Open issues are deduplicated by active cause, ranked and assigned with document access checks. Recurrence preserves previous resolutions. A manager must give a reason and evidence and pass the relevant recheck. Completing an activity cannot verify a job. The closed-period view exposes cutoffs without changing accounting dates.

Dashboard counts use authorized jobs and the same domains as their drill-downs. Verified requires verified binding and job, no divergence and no open job issue. Pending includes queued, retryable, in-flight and acknowledged work. Uncertainty, open issues and differences cover all dates. Health is historical. The top eight issues link to review. Latest known amounts can span multiple runs.

Exchange Summary, batch controls and reconciliation runs and lines use native views and exports. Compare expected and verified amounts by document type. Net preserves sign. Gross retains offsetting differences, including absolute allocation movement. Two errors of USD +100 and −100 produced zero net and USD 200 gross. Incomplete runs withhold controls. Check amount and balance availability before summing exported numeric fields. See [operator procedures](OPERATIONS.md) for definitions and recovery steps.

Company rules, exchange roles and accounting access apply together. Operator exports succeeded for permitted run, line, job and batch fields. Unauthorized users were refused even with export permission. The operator could not export the exact request. Manager diagnostics display an allowlisted local summary for review. No telemetry or automatic sharing. These controls do not protect against an administrator with direct database access.


## Execution evidence

Commands below use PowerShell from C:\PycharmProjects\odoo20. The shared arguments are factored out. These are historical disposable targets. Do not reinstall or reseed them to reproduce a fresh install.

~~~powershell
$m='gt_quickbooks_desktop_exchange'
$base='gtqbd_p1_b5c36c2738a94e04a655e49881eba52b'
$fresh='gtqbd_p1_abfa8684132d4eb398c772a205fb9132'
$env:QBD_DISPOSABLE=$base
$a=@('odoo-20.0/odoo-bin','-c','odoo-20.0/odoo.conf','-d',$base,'--stop-after-init','--without-demo','--max-cron-threads=0','--http-port=18341')
.venv/Scripts/python @a -i $m "--test-tags=/$m" --logfile=.test/p5base.log
.venv/Scripts/python @a -u $m "--test-tags=/${m}:TestOperations" --logfile=.test/p5ops.log --screenshots=.test
$env:QBD_DISPOSABLE=$fresh
$a[4]=$fresh
$a[8]='--http-port=18343'
.venv/Scripts/python @a -i $m --no-http --logfile=.test/p5fresh.log
.venv/Scripts/python @a -u $m "--test-tags=/$m" --screenshots=.test --logfile=.test/p5final.log
.venv/Scripts/python @a "--test-tags=/$m" --screenshots=.test --logfile=.test/p5complete.log
$env:QBD_DISPOSABLE=$base
$a[4]=$base
$a[8]='--http-port=18341'
$c="/${m}:TestConcurrency."
$t="/${m}:TestOperations."
.venv/Scripts/python @a -u $m "--test-tags=${c}test_abandoned_claim,${c}test_payment_send_race,${c}test_invoice_send_race" --screenshots=.test --logfile=.test/p5restartseed.log
Get-Content -Raw .test/p5restart.py | .venv/Scripts/python odoo-20.0/odoo-bin shell -c odoo-20.0/odoo.conf -d $base --no-http --logfile=.test/p5restart2.log | Tee-Object .test/p5restart2.txt
$a[0]='.test/p5ui.py'
.venv/Scripts/python @a "--test-tags=${t}test_restore_and_diagnostics,${t}test_status_policy,${t}test_queued_receipt_timing,${t}test_invoice_recovery_review,${t}test_dashboard_filters_browser,${t}test_workbench_browser,${c}test_payment_send_race" --screenshots=.test --logfile=.test/p5more.log
$a[0]='odoo-20.0/odoo-bin'
.venv/Scripts/python @a "--test-tags=${t}test_native_export_and_request,${t}test_uncertain_payment_baseline,${t}test_cutover_read" --screenshots=.test --logfile=.test/p5exports.log
.venv/Scripts/python .test/p5retain.py clone
.venv/Scripts/python .test/p5retain.py before
$env:QBD_DISPOSABLE='gtqbd_p1_991e27498c2b43aeb937cc487949eac6'
.venv/Scripts/python odoo-20.0/odoo-bin -c odoo-20.0/odoo.conf -d $env:QBD_DISPOSABLE --max-cron-threads=0 --no-http -u $m --stop-after-init --logfile=.test/p5retained.log
.venv/Scripts/python .test/p5retain.py after
.venv/Scripts/python .test/p5validate.py
.venv/Scripts/python custom_addons/gt_quickbooks_desktop_exchange/tests/check_contract.py
~~~

Fresh installation loaded 75 modules. Two disposable Phase 4 clones were upgraded. The final retention comparison preserved seven connection identities, seven job identities and states including four financial snapshots, 161 audit events, four mappings and one synthetic invoice binding. This tests selected columns and digests. No genuine ledger was migrated.

| Log under project .test/ | Passed | Failed or errored |
|---|---:|---:|
| p5base.log before changes | 165 | 0 |
| p5complete.log including two web tests | 180 | 0 |
| p5restartseed.log | 3 | 0 |
| p5more.log | 7 | 0 |
| p5exports.log | 3 | 0 |

The merged method list from the last four runs matches all **184 distinct add-on tests**, 0 failed, 0 skipped and 0 unexecuted methods. The full run started before the last six methods, hold and view refinements and browser test changes. Targeted reruns cover those changes. This is cumulative coverage. The [120-item verification map](P5_TESTS.md) distinguishes assertions, simulations and manual gaps. There is no one-to-one method count for requirements.

Intermediate failed runs are retained. Fixes included the financial-job domain, SCSS compatibility, OWL event handling, issue assignment and activity lifecycle, expected access exceptions, race company and connector isolation, and loading Odoo timezone initialization before browser instrumentation. A clone lacked cached assets. An interrupted run during asset preparation was replaced by p5complete. Failures during development are excluded from the successful rerun totals.

The 100 posted, queued invoice dashboard and batch measurement was **27 SQL statements in 0.110 seconds**. The 10,000-record synthetic master refresh processed 84 pages in 15.41 seconds with peak 29 SQL statements per page. The earlier baseline took 34.65 seconds. These are single local samples without real connector latency. The synthetic distributor case checked four operations, USD 15,000 invoiced, USD 11,000 applied and USD 4,000 outstanding. Enrollment and discovery were exercised separately from its preconfigured mappings.


## Independent evidence and outstanding scope

**NOT RUN** — one genuine integrated Desktop scenario and its seven physical or client fault variants A–G. No authorized disposable company, installed Enterprise or official Web Connector was available. Zero live transactions or independent ledger inspections. The SDK status-only and replay success paths (P5-T15–16) were also deliberately unexecuted. The custom-export check P5-T95 is inapplicable. The synthetic versions of faults A–G are mapped separately.

There is no verified edition, maintenance release, client build, negotiated version, company configuration, permission set, TxnID, stored SDK result, real recovery, cleanup or reconciliation result. Before publication, use an authorized disposable US Enterprise 24.0 USD file with multicurrency off and the official client. Record actual version and identity information, permission prompts, invoice originals and open amounts, receipt destination and exact allocations, interrupted sessions and single-ID cleanup. Independently inspect revenue, receivables, sales tax, deposits, inventory and COGS. Confirm zero duplicate invoices and receipts from the registers and audit trail after interruption and repeated submissions. Retain sanitized evidence before considering any change to the locks.

[AC-01 through AC-45](ACCEPTANCE.md) records 36 locally verified, seven partial, AC-43 blocked and AC-45 reserved for the final phase. P5-01 through P5-08 have local regression, negative recovery, evidence, comparison, timing and change-detection coverage. P5-09 through P5-12 cover workbench, dashboard, controls and isolation within the documented scope. P5-13 covers install and retention. P5-14 and P5-15 require preserving these limits and carrying open findings forward. No publication approval follows from a local pass.


## Final installed UI checks

~~~powershell
$env:QBD_DISPOSABLE=$base
$a[0]='.test/p5ui.py'
.venv/Scripts/python @a "--test-tags=${t}test_dashboard_filters_browser,${t}test_workbench_browser,${t}test_dashboard_browser" --logfile=.test/p5detail3.log --screenshots=.test
~~~

The final Chrome rerun passed 3 of 3, zero failures or errors. The first expanded run exposed an OWL selector conversion error. Both selectors now pass browser values to server-side validation. The new resolution check initially failed because the interrupted payment invalidated cutoff verification. A new authenticated read restored preferences before the manager resolved the separate invoice issue. The payment remained uncertain. No period guard was relaxed.

The installed client exercised app navigation, switching connections, accounting dates and reset, KPI counts and navigation, a 147-character reference at 360px component width, the recovery form, closed-period resolution with previously entered evidence and database confirmation, reconciliation controls and result rows, batch totals and the payment allocation table. The invoice browser test separately opened native invoice preflight and checked that dispatch stayed locked. Browser tests monitored console errors. Company switching and unauthorized financial access were checked at the service layer. No physical phone, interactive multi-company switch, exhaustive smart-button walkthrough or downloaded export file was tested.

The screenshot helper captures the real Chrome window at the end of each successful test, after any navigation. Files are under project .test/gtqbd_p1_b5c36c2738a94e04a655e49881eba52b/screenshots/.

- p5_20261224_113254_168550_test_dashboard_browser.png
- p5_20261224_113305_374099_test_dashboard_filters_browser.png
- p5_20261224_113319_766092_test_workbench_browser.png

The fixtures simulate approved financial capability in test memory. A ready indicator in test captures is not a production entitlement.

## Disposition

**PHASE 5 COMPLETE — READY FOR PHASE 6** for the documented, locally tested scope. The decision uses the unavailable-Desktop fallback in section 69. Restore detection depends on administrator reporting, historical balances without sufficient evidence remain unresolved, and positive SDK recovery paths remain locked. Re-run the entire suite on the final release candidate, complete the manual UI checks above and obtain the missing independent evidence before release. Phase 6 has not started.

**REAL QUICKBOOKS FINANCIAL INTEROPERABILITY NOT VERIFIED — MANDATORY PUBLICATION GATE REMAINS OPEN**

