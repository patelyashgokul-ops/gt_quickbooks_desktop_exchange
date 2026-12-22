# Phase 1 engineering report

**PHASE 1 COMPLETE — READY FOR PHASE 2**

All 38 mandatory Phase 1 checks passed. None failed or went unrun. This decision covers the local foundation only.

| Run | Passed | Failed or errored | Evidence in project-root .test |
|---|---:|---:|---|
| Fresh installation | 49 | 0 | qbd_fresh.log, 47 add-on cases plus Odoo web checks |
| Final upgrade | 48 | 0 | qbd_final.log, including the rendered demo link |
| Selected upstream regression | 9 | 0 | qbd_regression.log, eight product barcode cases and one account payment view |
| Static validation | 1 | 0 | qbd_static.log |

These runs overlap. P1-T02 is the successful fresh installation, T36 the separate static check and T38 the targeted upstream regression. The other 35 numbered checks have matching test methods. T19 and T20 verify separate PostgreSQL backends and one committed winner per race. The fresh run began before the final access selector, archive buttons and demo description changes. The final upgrade exercised the current files. Regression coverage is a sample, not a certification of every installed addon. The reusable PowerShell wrapper was syntax checked. Its underlying commands were run separately.

The [acceptance register](ACCEPTANCE.md) classifies 13 criteria as implemented and verified, 17 as partial, 14 as planned and one as blocked (AC-43). Phase 1 has no outstanding test blocker. Live financial workflows and publication remain out of scope.

## Environment

The target directory was empty and outside a Git worktree. The project root is C:\PycharmProjects\odoo20. The configured custom addon path is custom_addons\gt_quickbooks_desktop_exchange under that root. The Community checkout is odoo-20.0 at 296f75f32e96875088f17b95bc6ae31032cef3b1. The executable is odoo-20.0\odoo-bin and reports Odoo Server 20.0. The project virtual environment runs Python 3.14.6. The separate system Python was not used. Windows 11 Pro build 26300 runs PostgreSQL 18 on localhost port 5432. Existing odoo-20.0\odoo.conf provides credentials and addon paths.

No core, sibling addon or vendor files were edited. Git status in the source tree showed changes outside this work in debian/odoo.conf and odoo/addons/base/models/ir_attachment.py and an untracked odoo.log. The tests establish results on that checkout. The standard mail attachment controller warned that optional markdown2 was unavailable.

## Files and controls

- __init__.py, __manifest__.py, COPYRIGHT and LICENSE define the application. README.md, ACCEPTANCE.md and PHASE1.md document configuration, contracts, scope and verification.
- models/__init__.py loads foundation.py, references.py and queue.py. The nine gt.qbd models are connection, session, remote.record, mapping, binding, batch, job, attempt and exception. Three abstract bases centralize access, company and document checks.
- security/groups.xml and security/ir.access.csv define viewer, operator and manager inheritance, per-model grants and global company restrictions. Sessions have no business grants. Unified ir.access replaces the earlier split ACL and rule files in this checkout. No group grants deletion. Protected writes and finalization also have ORM guards.
- views/exchange.xml provides native forms, lists, searches, menus and role-specific actions. Approval, suspension, credential rotation and investigation operate locally. The demo link is a mailto in the module description. No dashboard, fake health, connector route, packaging, release archive or custom app artwork was added.
- tests/__init__.py, common.py, test_foundation.py and test_concurrency.py provide Odoo-discovered cases. Project-root .test/qbd_run.ps1 and .test/qbd_validate.py are reusable launch and validation tools. No credentials were copied into these files.
- Database safeguards include unique UUIDs, usernames, verified file fingerprints, ticket hashes, a partial unique writer index, typed ListIDs, active mapping keys, job keys, per-job attempt numbers, a binding document XOR check, unique local invoice and payment references per connection and unique TxnIDs per connection and type.
- Private model services replace separate service classes. UUIDs avoid a sequence dependency. Connection locks serialize competing work per file. Contenders can receive LockError and must re-read committed state. This favors consistency over parallel throughput. Job locks protect transitions. A verified dependency is required before queueing dependent work. Fingerprint and mapping changes block the claim. Uncertain work cannot be retried. The original snapshot and completed attempts survive resolution. See README.md for credential controls, accounting source review and the Phase 2 adapter contract.

## Test evidence

Commands below use PowerShell from the project root. Only generated databases were used. Concurrency commits synthetic data in those databases. Production models never post accounting documents.

```powershell
$module = 'gt_quickbooks_desktop_exchange'
$common = @('odoo-20.0/odoo-bin','-c','odoo-20.0/odoo.conf','--stop-after-init','--no-http','--without-demo','--max-cron-threads=0')
.venv/Scripts/python .test/qbd_validate.py
$env:QBD_DISPOSABLE = 'gtqbd_p1_1797934605218'
.venv/Scripts/python @common -d $env:QBD_DISPOSABLE -i $module "--test-tags=/$module" --http-port=18157 --logfile=.test/qbd_fresh.log
$env:QBD_DISPOSABLE = 'gtqbd_p1_1797933669679'
.venv/Scripts/python @common -d $env:QBD_DISPOSABLE -u $module "--test-tags=/$module" --http-port=18158 --logfile=.test/qbd_final.log
.venv/Scripts/python @common -d $env:QBD_DISPOSABLE --test-tags=/product:TestProductBarcode,/account:TestAccountPaymentMethodLine.test_move_register_payment_view --http-port=18157 --logfile=.test/qbd_regression.log
```

For new runs use the launcher to generate a new database name. The command history above describes the evidence databases. The initial legacy ACL file failed on this revision. A US chart fixture was skipped for missing localization and was replaced with generic_coa in USD. Early threaded trials stalled during registry initialization or cleanup. The final harness initializes and closes both transactions on the runner thread, synchronizes workers and checks unique backend PIDs and committed results. Earlier incomplete trials are excluded from passing counts.

## Publication gates

Windows is available. Support for this OS build with the target edition is unverified. No QuickBooks or Web Connector installation was found in the checked Windows uninstall entries or standard Intuit directories. A licensed Enterprise 24.0 installation, US USD disposable company file, integration authorization, backup and restore plan and HTTPS test deployment were not established. Official Intuit reference URLs are recorded in README.md. Their dynamic content was unavailable to the reader. Current WSDL and qbXML schema verification remains a prerequisite for protocol work. No live exchange occurred. Real Desktop testing remains mandatory for Phase 6.
