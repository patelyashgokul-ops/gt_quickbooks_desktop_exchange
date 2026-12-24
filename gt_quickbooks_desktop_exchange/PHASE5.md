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

