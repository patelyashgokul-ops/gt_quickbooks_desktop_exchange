# Phase 3 engineering report

**PHASE 3 COMPLETE — READY FOR PHASE 4**

**REAL QUICKBOOKS FINANCIAL INTEROPERABILITY NOT VERIFIED — MANDATORY PUBLICATION GATE REMAINS OPEN**

## Scope and environment

Windows, project Python 3.14.6, PostgreSQL and Odoo 20.0 Community revision 296f75f32e96875088f17b95bc6ae31032cef3b1. The addon directory has no Git worktree. Inspected the previous reports, application code, tests, Odoo accounting models, currency and unit fields, HTTP retry boundary and standard invoice form. Only the existing addon and disposable project .test artifacts were changed. No release package, marketplace HTML or payment functionality.

The development target remains US Enterprise 24.0, USD, QBWC 2.x and qbXML 13.0. No authorized Desktop installation, Web Connector, SDK validator or disposable company was available. The application-level release lock in models/invoices.py defaults to false and has no RPC, context, UI or settings override. Only the test process substitutes the qualification flag. Local validation remains available. Both queue creation and final Add generation require qualification. Manager approval records cutover and permission attestation separately. The QWC identity and permissions are unchanged.

## Implementation and constraints

- [Operator guide and demonstration](INVOICES.md). Positive sales of services or non-inventory items, direct units, one maturity, matching invoice and accounting dates, exact cent rates, effective discounts, exclusive single-rate US tax and exempt items. Posted revenue, AR, tax base and tax journal amounts govern validation. The only supported currency has USD 0.01 rounding. Decimal extensions must be exact. The same taxable base must reproduce both per-line and aggregate tax. No balancing entries or residual-based invoice totals.
- Approved commercial customer, variant, income, receivable, terms, tax code and item mappings are checked against current discovery. The versioned job snapshot stores the financial lines, remote IDs, edit sequences, source totals, dates and policy. SHA-256 covers canonical JSON. The source hash excludes payment status, residual and write timestamps. The snapshot checksum covers mapping and policy changes. One creation key per connection and invoice survives any fingerprint change.
- [Protocol details](PROTOCOL.md). The verified session requests reference and customer/date searches before Add. A manager can investigate and link a positively verified candidate with independent evidence. No automatic adoption or forced export. File identity, closing evidence, start date, manager cutoff, Odoo locks, mappings and the frozen snapshot are checked again under locks. A stable recovery ID, session, exact outbound text and attempt checksum are saved in the request transaction. Add cannot be retried automatically.
- Acknowledgement binds the TxnID. InvoiceQuery compares transaction and customer identity, AR, reference, dates, pending state, item, quantity, rate, amount, tax codes, subtotal and sales tax. The original total equals subtotal plus tax in this subset. Balance is separate. Mismatches retain the binding and comparison history. Totals are grouped by logical job. The cron checks expired sessions and rotates through up to 100 dispatched jobs for divergence. Activities require a responsible user who can read the source and issue.
- Normal users cannot change historical states or read raw XML. Company rules extend to comparisons. Accounting access and application privileges are checked on user actions. The private **_payment_identity()** contract returns the bound TxnID or false. It rechecks source integrity, verified status, connection identity, mapping revision and outstanding issues. Future allocation must also check current customer, AR, remote balance, reconciliation and reversal evidence. No allocation or payment write is available.

- Preflight batches load references for the selected moves and show individual eligibility codes. Readback pins ordered line identities and rejects incomplete search results. The manager must retain the required role and company access. Suspending writes permits authorized readback while holding recovery cleanup. Revalidation of an unchanged, never-sent job keeps its key and repeats remote searches. Uncertain writes remain blocked.

## Changed files

Added invoice_xml.py, models/preflight.py, models/invoices.py, models/financial.py, views/invoices.xml, tests/test_invoices.py, INVOICES.md, P3_TESTS.md and this report. Updated __manifest__.py, codec.py, controllers.py, models/__init__.py, models/discovery.py, models/protocol.py, models/queue.py, models/references.py, security/ir.access.csv, views/exchange.xml, tests/__init__.py, tests/test_concurrency.py, tests/check_contract.py, ACCEPTANCE.md, README.md and PROTOCOL.md.

## Execution evidence

**127 Odoo tests passed, 0 failed, 0 errors and 0 skipped** in the final full run. Every method referenced in the scenario matrix ran. Nine required live scenarios were not run. All protocol replies in automated tests were synthetic.

The [acceptance register](ACCEPTANCE.md) covers AC-01–45. [Scenario traceability](P3_TESTS.md) maps P3-T01–130 to local methods and narrower checks. These references are not a count of separately executed tests.

| Project .test log | Result |
|---|---|
| p3close.log | Final full run, 127 distinct test methods passed including Chrome, invoice and prior-phase regressions. Odoo reported 305.61 seconds in module statistics. No missing filestore errors. |
| p3restored.log | Chrome preflight passed on the repaired clone. Three additional missing filestore objects were logged and then restored from the source using their content hashes. |
| p3cleanfinal.log | Clean install loaded both views and the registry. Optional markdown2 unavailable. |
| p3upgradefinal.log, p3retention.txt | Repeated the seeded Phase 2 upgrade. All 12 connection identities, 14 jobs with states and keys, 175 events with hashes and the approved customer mapping survived. |
| p3finish.log | Four passed covering simulated HTTP, cleanup failure, safe unsent revalidation and suspended writes during readback. |
| p3browser.log, p3loadtest.log | Chrome preflight and dispatch interlock passed. Preflight on 50 posted invoices with 250 lines returned 50 eligible results totaling USD 27,000 with fewer than 500 SQL statements. This measures local preflight only. |
| p3suite.log | 113 passed in 166.04 seconds. Includes foundation, SOAP, 10,000-customer discovery and invoice scenarios. |
| p3race3.log | One additional test passed. Two PostgreSQL workers competed for the same verified session's Add. Only one attempt and request were recorded. Closing the session left the job uncertain. |
| p3clean.log | Fresh installation succeeded including security, both view files and cron. Only an optional markdown2 warning. |
| p3base.log | Original installation run reported 0 failures and 1 error in 80 tests. Windows aborted the HTTP negative-routing response. The controller now drains the bounded body before rejecting the routing argument. |
| p3migration.log, p3views.log | Upgraded disposable copies of the actual 20.0.2.0.0 schema to 20.0.3.0.0. The original copy had no approved mappings. A separate copy contained one synthetic approved mapping seeded before upgrade. Compared 12 connection identities, 14 job identities and states, 175 event IDs and hashes, and the seeded approval with its original local and remote IDs. No differences in these fields. |
| p3verified.log | 106 tests, 0 failures, 0 errors including the earlier HTTP test, concurrency and discovery. |
| p3more.log, p3edges2.log | 33 invoice tests and two accounting edge tests passed. These overlap with other runs. |
| p3validate.py, tests/check_contract.py | Python, XML, manifest and company rules passed. WSDL, 22 discovery variants, five invoice variants, recovery ID negatives and prohibited operation checks passed against downloaded OSR definitions and local subset rules. |
| Device scenarios A–I | 9 NOT RUN. No ledger, inventory, COGS or genuine remote posting evidence. |

The intermediate p3qualification.log recorded 1 failure and 0 errors in 126 tests. Its Phase 2 database clone lacked the matching filestore. Odoo served empty JS and CSS bundles and Chrome could not load the invoice action. Eleven missing files were restored from the source test filestore after checking the content hashes. For a cloned database include its filestore when running browser tests.

Intermediate failures are retained. p3target exposed the signed sales tax base. p3retry used an outdated database schema. p3full and p3expanded exposed activity access context, missing comparison data and incomplete descriptions in fixtures. p3check exposed duplicate test tax names and candidate freshness. p3edges needed an explicit absence of default terms. p3final stopped during asset generation without a result. The first dispatch race used an inactive system approver and was correctly blocked. The corrected test uses an active manager and disables signup mail. Subsequent runs supersede these logs.

PowerShell execution record from the project root follows. For reproduction replace the recorded database names with new disposable copies. Retain each name only for its own upgrades. The concurrency harness commits synthetic fixtures. The baseline used the Phase 2 source. The migration also used a PostgreSQL template copy of the earlier disposable database. The additional race is now included when running the entire suite.

```powershell
$m='gt_quickbooks_desktop_exchange'
$env:QBD_DISPOSABLE='gtqbd_p1_'+[guid]::NewGuid().ToString('N')
$argsQbd=@('odoo-20.0/odoo-bin','-c','odoo-20.0/odoo.conf','-d',$env:QBD_DISPOSABLE,
  '--stop-after-init','--without-demo','--max-cron-threads=0','--http-port=18162')
.venv/Scripts/python @argsQbd -i $m "--test-tags=/$m" --logfile=.test/p3base.log
.venv/Scripts/python @argsQbd -u $m "--test-tags=/$m" --logfile=.test/p3full.log
.venv/Scripts/python @argsQbd "--test-tags=/${m}:TestInvoices" --logfile=.test/p3more.log
# Replace the database argument with the Phase 2 template copy and use port 18164.
$env:QBD_DISPOSABLE='gtqbd_p1_72e4322ab9a74b618022e381c351afd8'
$argsQbd[4]=$env:QBD_DISPOSABLE
$argsQbd[-1]='--http-port=18164'
.venv/Scripts/python @argsQbd -u $m "--test-tags=/$m" --logfile=.test/p3suite.log
# Separate seeded copy, port 18166.
$env:QBD_DISPOSABLE='gtqbd_p1_82e4322ab9a74b618022e381c351afd9'
$argsQbd[4]=$env:QBD_DISPOSABLE
$argsQbd[-1]='--http-port=18166'
.venv/Scripts/python @argsQbd -u $m --no-http --logfile=.test/p3migration.log
.venv/Scripts/python @argsQbd "--test-tags=/${m}:TestInvoiceEdges" --logfile=.test/p3edges2.log
.venv/Scripts/python @argsQbd "--test-tags=/${m}:TestConcurrency.test_invoice_send_race" --logfile=.test/p3race3.log
$env:QBD_DISPOSABLE='gtqbd_p1_'+[guid]::NewGuid().ToString('N')
$argsQbd[4]=$env:QBD_DISPOSABLE
$argsQbd[-1]='--http-port=18167'
.venv/Scripts/python @argsQbd -i $m --no-http --logfile=.test/p3clean.log
.venv/Scripts/python .test/p3validate.py
.venv/Scripts/python custom_addons/gt_quickbooks_desktop_exchange/tests/check_contract.py
```

Final verification commands used separate disposable databases. The upgrade used a seeded copy of the Phase 2 template. The full suite used a test database with its own filestore.

```powershell
$env:QBD_DISPOSABLE='gtqbd_p1_a3e4322ab9a74b618022e381c351afdb'
$argsQbd[4]=$env:QBD_DISPOSABLE
$argsQbd[-1]='--http-port=18177'
.venv/Scripts/python @argsQbd -i $m --no-http --logfile=.test/p3cleanfinal.log
$env:QBD_DISPOSABLE='gtqbd_p1_fef85e35cebe4eb38868c47d847b191f'
.venv/Scripts/python odoo-20.0/odoo-bin -c odoo-20.0/odoo.conf -d $env:QBD_DISPOSABLE --stop-after-init --without-demo --max-cron-threads=0 --no-http -u $m --logfile=.test/p3upgradefinal.log
$env:QBD_DISPOSABLE='gtqbd_p1_72e4322ab9a74b618022e381c351afd8'
$argsQbd[4]=$env:QBD_DISPOSABLE
$argsQbd[-1]='--http-port=18172'
.venv/Scripts/python @argsQbd -u $m "--test-tags=/${m}:TestInvoices.test_invoice_browser" --logfile=.test/p3restored.log
$env:QBD_DISPOSABLE='gtqbd_p1_52e4322ab9a74b618022e381c351afd6'
$argsQbd[4]=$env:QBD_DISPOSABLE
$argsQbd[-1]='--http-port=18152'
.venv/Scripts/python @argsQbd -u $m "--test-tags=/$m" --logfile=.test/p3close.log
```

## Local exit checks

| Gate | Evidence within the supported subset |
|---|---|
| P3-01 | Foundation, discovery, queue, HTTP and concurrency regressions, plus installation and migration. |
| P3-02 | Posted invoice, blocked structures, operator permissions, Chrome preflight and mixed selections. |
| P3-03 | Posted receivable discrepancy of one cent, mixed exempt lines, invalid taxes and exact extensions. |
| P3-04 | Frozen snapshot, source divergence and mapping changes before Add. |
| P3-05 | Cutover, manager date changes and refreshed remote closing date. |
| P3-06 | Simulated HTTP, request ordering, file identity, revoked authorization and competing dispatch workers. |
| P3-07 | Candidate conflicts, truncated searches, binding conflicts, line identity and duplicate callbacks. |
| P3-08 | Lost response, timeout, recovery ID conflict and failed cleanup. |
| P3-09 | Simulated Add and Query, amount differences, missing transactions and changed lines. Income account verification relies on the mapped item. |
| P3-10 | Restricted snapshots, foreign companies, protected history and raw XML access. |
| P3-11 | Administrator instructions, protocol sources, 45 acceptance criteria and 130 scenario references. |
| P3-12 | Verified identity lookup and refusal on differences. Payment export remains outside this phase. |

## Remaining gates

Local tests exercise the core of P3-01–12. Release approval remains withheld. Status handling, numeric limits, customer pricing, tax defaults, exact recovery echoes and readback completeness require validation with the licensed SDK and Desktop. OSR structural checks are narrower than SDK schema validation. Device permission setup needs confirmation. Tax groups, UOM conversions, non-ASCII descriptions, compound taxes, installments and global discounts are blocked. There is no general status-only SDK recovery or automatic replay. A failed cleanup remains a review item. Candidate decisions require accounting evidence. Only unchanged, never-sent blocked jobs can be revalidated.

Device test register (all NOT RUN)

| Scenario | Outstanding check on a disposable authorized US company |
|---|---|
| A | One untaxed USD 1,000 invoice with the expected customer and items. |
| B | USD 1,000 plus USD 80 tax, total USD 1,080. |
| C | Multiple lines with a supported fractional quantity. |
| D | Repeat export after acknowledgement leaves a single invoice. |
| E | Interrupt acknowledgement, verify uncertainty and reconcile without replay. |
| F | Changed closing date prevents dispatch. |
| G | Existing candidate blocks automatic creation. |
| H | Inspect AR, revenue, tax liability, inventory and COGS. |
| I | Detect an authorized external change through InvoiceQuery. |

Record the actual Desktop release, QBWC and qbXML versions and sanitized evidence for each device run. Some scenarios use grouped assertions or inspection as indicated in the traceability matrix. The tests use a simulated connector and cannot establish actual ledger posting, inventory or COGS effects. Verify the deployment safeguards, SDK behavior and all nine device scenarios before enabling writes or publishing.
