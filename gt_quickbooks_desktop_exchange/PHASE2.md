# Phase 2 engineering report

**PHASE 2 COMPLETE — READY FOR PHASE 3**

Local development scope as requested, without installed QuickBooks. Live interoperability remains a separate release gate.

**REAL QUICKBOOKS INTEROPERABILITY NOT VERIFIED — MANDATORY PUBLICATION GATE REMAINS OPEN**

## Scope and evidence

Windows, Odoo 20.0 Community at 296f75f32e96875088f17b95bc6ae31032cef3b1, project Python 3.14.6 and local PostgreSQL. The addon folder has no Git worktree. No core, vendor or sibling source changed. Odoo's mail controller warned about missing optional markdown2. No new runtime dependencies. The codec uses lxml already supplied by Odoo. No Desktop or QBWC installation was found in the checked Windows program entries or standard Intuit folders. No authorized test company or trusted HTTPS test deployment was available.

| Evidence under project .test | Result |
|---|---|
| p2base.log, original Phase 1 installation before registering extensions | 50 passed, 0 failed, 0 errors |
| p2upgrade.log, actual Phase 1 database upgraded | Registry and module loading succeeded |
| p2fresh.log, second disposable database | Fresh installation succeeded during development. No tests requested on that invocation. Subsequent wizard and hardening changes were verified by upgrade |
| p2final.log, earlier upgrade | 74 passed, 0 failed, 0 errors, 0 skipped. Includes 25 protocol methods, three independent-worker cases and foundation tests |
| p2volume.log | 76 passed, 0 failed, 0 errors. Includes mid-scan path mismatch and interrupted volume refresh |
| p2complete.log, final addon upgrade | 78 passed, 0 failed, 0 errors, 0 skipped. Includes both SOAP versions, 84 volume-test pages in 43.99 seconds and a peak of 29 SQL statements per customer page |
| p2upstream.log | 9 passed, 0 failed, 0 errors |
| qbd_validate.py and tests/check_contract.py | Both passed. Python, XML, manifest, ACL checks, WSDL inline XSD, SDK structural checks and 22 version-specific query variants with negative controls |
| Genuine Windows QBWC scenario | 1 scenario NOT RUN. No device results, no certification and no financial tests claimed |

Counts overlap across runs. Intermediate p2http had one error from an obsolete configuration API. p2suite had one failure and eight errors including the test cursor cookie, premature evidence edit and pending SQL state flush. p2retry passed 17 targeted tests. p2expanded had one error assigning a domain to a binary field. The corrected JSON domains passed in p2full and p2final. The 106 requirements below are coverage references, not 106 independent passes.

## Implementation

- Updated __init__.py, __manifest__.py, models/__init__.py, foundation.py, queue.py, references.py, security/ir.access.csv and views/exchange.xml. Added controllers.py, codec.py, models/discovery.py and models/protocol.py. Updated tests/__init__.py, common.py and test_concurrency.py. Added tests/test_protocol.py and tests/check_contract.py. Updated README.md, ACCEPTANCE.md and the project .test static validator. Added this report and PROTOCOL.md.
- [Protocol register](PROTOCOL.md) covers the WSDL, query support, status and recovery policies. [Administrator instructions](README.md) cover deployment, roles, troubleshooting and the future financial boundary. [AC-01 through AC-45](ACCEPTANCE.md) separates local results from outstanding financial and publication work.
- One database per service. Manager-only secret-free QWC. Fixed callback table, no arbitrary model calls. XML limited by bytes, nodes and depth with disabled network and entity processing, no DTD and a narrow qbxml processing instruction. PBKDF2 password verification, persistent bounded throttle buckets, random hashed tickets, credential generation, company checks, absolute and idle timeouts, row locks and unique run/session constraints. Odoo owns HTTP commit and rollback.
- Discovery uses a run, private session cursor and immutable per-request events instead of separate task rows. Each dispatch has a UUID, expected query, event timestamp and payload hash. Every restart creates a new run. Same correlated response returns recorded progress. A conflicting response stops a running scan. Event history omits raw documents. Only projected reference metadata persists. Existing IDs survive rename. Changed rows update individually. New and unchanged records use batches. Absence applies only after completing the corresponding category, never from a partial page. Failed run records cannot support new approvals. Each page reviews affected approvals using batched income account lookups and grouped invalidations. Completed-category absence is processed in batches of 500. An in-session change of the reported file path suspends the connection even after verification. The queue checks current eligibility, mapping revision and closing policy again.
- The guided dialog uses the actual connection record. No wizard credential storage. A manager must review and activate an enrollment. Reverification cannot replace a stored marker. File copies can retain both GUIDs. Verify backup provenance independently. No InvoiceAdd, ReceivePaymentAdd, Mod, Del or other financial operations are reachable.

## Reproduction

PowerShell from C:\PycharmProjects\odoo20. These commands describe completed runs. Use a **new** generated name on each new installation and retain the same name only for its subsequent upgrades. The original baseline used gtqbd_p1_23239625074acaa679ba0b5546eb74ab and the fresh run used gtqbd_p1_827158a8acbc47a68cd592351fc0d48d. Do not reuse business databases.

```powershell
$env:QBD_DISPOSABLE = 'gtqbd_p1_' + [guid]::NewGuid().ToString('N')
$m = 'gt_quickbooks_desktop_exchange'
$common = @('odoo-20.0/odoo-bin','-c','odoo-20.0/odoo.conf','-d',$env:QBD_DISPOSABLE,
 '--stop-after-init','--without-demo','--max-cron-threads=0','--http-port=18159')
# Baseline used Phase 1 source
.venv/Scripts/python @common "--test-tags=/$m" --logfile=.test/p2base.log -i $m
# With Phase 2 code, same generated database
.venv/Scripts/python @common --no-http --logfile=.test/p2upgrade.log -u $m
.venv/Scripts/python @common "--test-tags=/$m" --logfile=.test/p2complete.log -u $m
.venv/Scripts/python @common --test-tags=/product:TestProductBarcode,/account:TestAccountPaymentMethodLine.test_move_register_payment_view --logfile=.test/p2upstream.log
.venv/Scripts/python .test/qbd_validate.py
.venv/Scripts/python custom_addons/gt_quickbooks_desktop_exchange/tests/check_contract.py
# Separate fresh database
$env:QBD_DISPOSABLE = 'gtqbd_p1_' + [guid]::NewGuid().ToString('N')
$common[4] = $env:QBD_DISPOSABLE
.venv/Scripts/python @common --no-http --logfile=.test/p2fresh.log -i $m
```

## Synthetic demonstration and test map

Run the final suite above. TestTransport.test_http created a connection, performed SOAP 1.1 verification, confirmed enrollment and completed all six list queries over SOAP 1.2. It verified six synthetic references, 29 successful POSTs and a rejected database override. TestProtocol.test_qwc generated configuration bytes separately. test_discovery exercised the eight-record paged fixture, manager customer and service approval, unsuitable AR rejection, repeat refresh, rename and invalidation. test_interruption restarted the scan and test_no_identity_replacement blocked a different marker after enrollment. These are separate reproducible test cases. No Windows installation, download through a browser or live file operation was simulated as genuine evidence.

The separate test_distributor_refresh in p2volume.log processed 10,000 synthetic customer references in 40 pages of 250. It interrupted a second refresh after four pages, confirmed all references were active, then restarted from the beginning. The complete restart produced zero new rows, 900 updates and 9,100 unchanged records because 100 renames had already been applied. The 84 customer pages took 32.83 seconds including fixture workflow, with at most 29 SQL statements measured per customer page. These are local ORM and codec measurements. They exclude QuickBooks and network latency.

All methods below are Odoo-discovered. Names omit test_ and default to TestProtocol. F denotes TestFoundation, H TestTransport and C TestConcurrency. Grouped IDs share scenarios.

| P2-T | Methods |
|---|---|
| 01–04 | H.http, xml, check_contract.py |
| 05–10 | auth, suspended, limit |
| 11–15 | expired, suspended, auth, C.protocol_race, scope, F.ticket_scope |
| 16–20 | order, rejections, discovery, conflict |
| 21–28 | interruption, rejections, warning_and_file_diagnostics, hresult, completion, C.protocol_race, xml, expired |
| 29–38 | xml, discovery through the real query parser |
| 39–42 | H.http, completion, invalid_origin, qwc |
| 43–48 | qwc, duplicate_marker |
| 49–53 | completion, wrong_file, file_changed_mid_scan, missing_marker, no_identity_replacement, duplicate_marker |
| 54–59 | rejections, completion, auth, discovery |
| 60–65 | discovery, H.http |
| 66–70 | discovery, interruption, bad_iterator |
| 71–75 | discovery, interruption |
| 76–79 | C.protocol_race, scope, discovery, interruption |
| 80–84 | discovery, mapping_policy |
| 85–90 | mapping_policy, F.12_category where applicable, F.13_scope and F.14_unique |
| 91–95 | discovery, F.mapping_snapshot, F.23_snapshot |
| 96–100 | completion, evidence, period_missing |
| 101–106 | F.31_cutoff, evidence, period_missing, rejections |

## Remaining gates and deviations

P2-01 through P2-10 passed within the requested local development scope. Evidence covers the final addon upgrade in p2complete.log, static and protocol checks, and the documentation above. AC-43 remains blocked. Phase 3 development has not started.

- The official SDK executable and real-device tests are outside the requested local scope. Version-filtered subset schemas cannot certify Desktop compatibility. QWC permission behavior, exact Enterprise release indicators, warnings, empty pages and iterator termination need validation against a genuine client. All company and accounting fixtures were synthetic. Single-database routing was tested locally, not through a production multi-tenant reverse proxy.
- Warning data is withheld pending verified status-specific rules. No automated fallback, arbitrary file selection or silent migration. Missing currency evidence and unsupported capabilities can block otherwise valid files. Missing closing evidence blocks date eligibility. Unsupported job, payment destination, terms and tax structures are intentionally excluded.
- The volume scenario exercised 10,000 customers with no approved mappings. Higher volume, densely mapped datasets and individual deployment response times remain unbenchmarked. No automated retention purge of audit evidence. Authentication rejection for unknown users has anonymous throttle state only. Diagnostic labels and investigation categories are less granular than the complete requested taxonomy.
- Test coverage is scenario-based. In particular the routing test rejects an override on a single database, duplicate enrollment tests the unique marker constraint, and ambiguity is covered by explicit selection and duplicate approval guards. Full cross-tenant infrastructure, ambiguous human choices and all real SDK variants remain unverified.
