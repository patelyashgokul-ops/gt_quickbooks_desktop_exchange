# QuickBooks Desktop Exchange

Golok Technology · 20.0.1.0.0 · Odoo 20 Community · OPL-1 · USD 219

Review posted invoices and customer receipts, match payment allocations and investigate uncertain results. Start with [compatibility and troubleshooting](SUPPORT.md), then see [invoices](INVOICES.md), [payments](PAYMENTS.md) and [reconciliation and recovery](OPERATIONS.md).

**Invoice and receipt preflight and simulated verification. Live writes are disabled.** The target is US QuickBooks Desktop Enterprise 24.0 with USD and multicurrency disabled. Genuine interoperability has not been verified. Do not deploy against a customer file. See the [protocol register](PROTOCOL.md).

[Request a demo](mailto:patelyash.gokul@gmail.com?subject=Schedule%20Demo%20-%20QuickBooks%20Desktop%20Exchange) · [Contact support](mailto:patelyash.gokul@gmail.com?subject=Support%20Request%20-%20QuickBooks%20Desktop%20Exchange)

## Installation and administration

1. Put this folder under a configured custom addons path. Restart Odoo, refresh Apps and install QuickBooks Desktop Exchange. Direct dependencies are the Community account and mail modules (both LGPL-3). Password hashing uses passlib from Odoo's environment. No middleware is needed.
2. Assign QuickBooks Viewer, Operator or Manager to internal users. Operators inherit Viewer. Managers inherit Operator. These groups grant no accounting access. Assign the necessary accounting permissions separately for source documents and master data. Restrict exchange membership to users authorized to see transaction identifiers and exception details.
3. In QuickBooks Exchange → Configuration → Connections select the company, name the connection, assign a responsible user and set protective dates. The expected file is a hint. A filename, installation UUID or company name cannot prove file identity.
4. A manager can rotate the password. Copy it from the one-time notification into a password manager and dismiss it. Rotation revokes all sessions. Use HTTPS, disable request and response body logging and never enter secrets in notes or evidence. Lost passwords require rotation. A new connection remains awaiting verification. There is no manual activation. Suspension and archival revoke tickets. A changed expected file suspends the connection. Archives are frozen.
5. Mappings need discovered references, so fresh installations have none. Managers approve a draft with exactly one matching local record and one active reference for the same file. Use shared partners or products where permitted. Archive an approved mapping before replacement. A revision change invalidates unsent validation across that connection. This conservative policy can require revalidation of unaffected jobs.
6. Viewers inspect the queue, attempts, batches and exceptions. Assigned operators can investigate and retry only confirmed unsent work. Managers record a resolution reason and evidence reference before resolving a case. Closing a case leaves job and binding history unchanged. A valid assignment can create a review activity on the source document. Completing an activity leaves verification unchanged.

## Persistence and recovery

The private service methods live on their Odoo models. Public ORM writes are allowlisted. Company restrictions and role grants use this revision's unified ir.access model. Authentication fields and snapshots use Odoo's superuser-only field marker. Passwords are random 32-byte values hashed with salted PBKDF2-SHA512. Random 32-byte tickets are represented by SHA-256 digests, scoped to a connection and company, and expire after 30 minutes or five idle minutes for protocol sessions. The legacy internal test helper issues 15-minute tickets that cannot invoke SOAP.

A job starts in draft. Validation can block it or queue it. The claim checks source evidence, mapping revision, dependency, currency, document status and date before entering in_flight. Unknown or stale remote closing evidence blocks dispatch. A verified remote observation is trusted for at most one hour. A date must be later than both applicable cutoffs and on or after the exchange start. No code changes accounting dates, locks or posted records.

The local Add key hashes connection UUID, operation, source model and database ID. One logical job persists across retries. Locks serialize enqueue and claim within a file. Unique indexes are the final duplicate guard. Invoice jobs add a versioned financial snapshot and retain exact dispatch text separately. A batch succeeds only when every child is verified. Failed, blocked or uncertain children prevent success.

An accepted response creates a durable binding to the opaque TxnID for the file and transaction type. A ListID identifies a master record. An invoice number is display data. Acknowledged jobs still require independent readback. Rejections fail. Confirmed unsent requests can be retryable. If an Add might have reached Desktop, a lost response means uncertain. Never reissue an uncertain Add based on requestID, time elapsed or manager approval. Preserve the key and original evidence. Investigate supported message-set recovery and remote lookup before accepting a recovered TxnID. Dispatched financial replay is disabled. Local uniqueness cannot guarantee exactly-once delivery.

Completed attempts and acknowledged bindings are retained indefinitely. No application role can delete history. Protect backups and restrict database administration. Privileged database changes or uninstall can destroy audit evidence.

## Accounting interfaces checked in this source

- A customer invoice is account.move with move_type out_invoice and state posted. Draft and cancel are ineligible. Inspect line_ids and account_id.account_type asset_receivable on account.move.line.
- Customer receipts use account.payment with partner_type customer and payment_type inbound. States are draft, paid, reconciled, canceled and rejected. The journal_id and payment_method_line_id identify the journal and method. The optional move_id links to a journal entry. A paid state alone proves no allocation.
- Follow matched_debit_ids and matched_credit_ids to account.partial.reconcile debit_move_id and credit_move_id. Reconcile amount is in company currency. Check debit_amount_currency and credit_amount_currency against the corresponding sides. Receipt preflight verifies the payment move and each invoice line, reversals and outstanding amounts.
- Compare currency_id with company_id.currency_id and use res.currency.rounding and compare_amounts. No foreign currency workflow exists. account.account uses company_ids. Journals and taxes use company_id. product.product delegates to the template and partners and products may be shared.
- res.company._get_user_fiscal_lock_date(journal) combines fiscal, hard and applicable journal locks. Tax locks are separate. Preserve standard access checks and lock enforcement. This add-on does no accounting posting. Accounting roles such as account.group_account_invoice, account.group_account_readonly and account.group_account_manager remain independent of exchange roles.

## Use without QuickBooks installed

Install the Odoo addon on the server even when that machine has no QuickBooks software. Managers can configure companies, generate credentials and download QWC files. Live discovery requires a Windows client connected to an authorized company. Work remains queued until a client connects.

For a local demonstration without a Windows client, use the disposable database procedure below. The Odoo tests run the SOAP client against the actual local HTTP route, demonstrate enrollment and mapping workflows and exercise 10,000 synthetic customers. Test data is isolated from business databases. No simulator, test-only HTTP bypass or sample company is enabled on a normal deployment.

## Configure Windows discovery

1. Use one Odoo process configuration per dedicated hostname with exactly one database specified by db_name. Use an anchored dbfilter matching that database and disable list_db. Block database management routes at the edge. The controller rejects ambiguous db_name settings, query strings, browser session cookies and origins that differ from gt_qbd.origin. Set that string in System Parameters, for example `https://connector.example.com` without path, port or trailing slash. The QWC advertises `/gt_quickbooks_desktop_exchange/qbwc` on this origin.
2. Terminate HTTPS with a trusted certificate for that host. Restrict backend access to your proxy, enable proxy mode behind it and replace Host and forwarded host, scheme and client IP headers. Reject other hosts. Do not log XML bodies, response bodies or credentials, including in APM or debug logs. Enforce a 4 MiB request limit, 2 MiB decoded qbXML limit and bounded proxy timeouts, initially 60 seconds. Rate limit at the edge. Application throttles allow ten attempts per minute per source and username bucket. HTTP loopback requires Odoo test mode. Never enable test mode in production.
3. Install the [official Windows Web Connector](https://developer.intuit.com/app/developer/qbdesktop/docs/get-started/get-started-with-quickbooks-web-connector). Back up a disposable US USD test file and verify restore procedures. In Guided setup save the exact QuickBooks company name. Leave the optional path blank for the currently open file. Rotate credentials and download the QWC. Phase 1 unenrolled connections with legacy OwnerIDs need rotation. Previously verified legacy identities require a reviewed migration. Never edit identifiers in SQL.
4. Open the intended file as administrator, add the QWC and grant minimum integrated application access. Avoid unattended and sensitive personal data permissions. Enter the one-time password. QBWC can write its FileID extension during enrollment. The module only sends queries. A copy or restore can keep the same markers. **Suspend before copying, restoring, moving or migrating.** Isolate the old file, investigate the path, name and backup provenance, then explicitly reverify. Never transfer bindings to a different file. A changed enrolled name requires controlled review.
5. Queue verification and run Update Selected. Five minutes is a suggested client schedule. Work waits while QBWC is closed. Reopen setup and review product, name and currency before confirming. Authentication alone grants no mapping readiness. If the SDK omits the home currency, verify USD manually in the intended file. Record an evidence reference and either the observed closing date or explicit absence under Accounting Preferences. Confirm and repeat verification within one hour. Missing multicurrency status, enabled multicurrency and foreign currency fail closed. A returned closing date takes precedence over manual evidence. No closing password is requested. Missing evidence blocks date validation. The strictest configured, observed, company lock and exchange-start restriction applies.
6. Select Refresh Masters and run another update. Review Master Discovery Runs and Remote References. The assistant filters local options by existing active mappings and remote options by connection and category. Operators draft explicit pairs. Managers check details and approve. Archive before replacement. Top-level customers, service and non-inventory items with active income accounts, ordinary bank and AR accounts, simple percentage sales tax items and matching taxability codes are candidates. Exclude jobs, groups, inventory, special accounts except the reviewed outstanding receipts mapping to Undeposited Funds, complex taxes and date-driven or discounted terms. Check inbound journal and method semantics manually. Standard terms require matching days. No payment processing occurs.

## Troubleshooting

- Waiting means the client has not claimed queued work. No work requires a new verification or refresh. Check the hostname, certificate chain, single database configuration and QBWC schedule.
- For authentication failure check the generated username and password, wait out the throttle, then rotate and update QBWC if necessary. Rotation and suspension revoke sessions.
- For permission or file errors check the open company, Windows path and integrated application permission. For a mismatch or unsupported edition stop and inspect the exception, product, region and markers before re-verification. Never point the client to an arbitrary alternate company.
- For interrupted or expired runs request a new full scan. Reduce the page size for large records. If an unpaged list exceeds the limit, keep the run failed. No iterator crosses a session. Check invalid mappings against reference activity, verification age, income account and currency. Resolve missing preferences with evidence or leave the period blocked.

## Financial contract

See [invoice controls](INVOICES.md) and [recovery protocol](PROTOCOL.md). Receipt allocations check the job's private payment identity service and independently validate reconciliation, currency, customer, account and available balances. A binding alone does not authorize allocation. There is no live payment export, remote editing, deletion or automatic master creation.

## Testing

On an isolated test server use a new disposable database only. From the project root with the Odoo virtual environment active and the custom addons path configured, run in PowerShell

~~~powershell
$env:QBD_DISPOSABLE = 'gtqbd_p1_' + [guid]::NewGuid().ToString('N')
python odoo-20.0/odoo-bin -c odoo-20.0/odoo.conf -d $env:QBD_DISPOSABLE -i gt_quickbooks_desktop_exchange --without-demo --max-cron-threads=0 --http-interface=127.0.0.1 --test-tags=/gt_quickbooks_desktop_exchange --stop-after-init
~~~

Use an unused port and a local Chrome installation. These tests create committed synthetic records. Keep this instance inaccessible to the public.

Odoo discovers tests under tests/. The committed concurrency fixtures require a database starting ``gtqbd_p1_`` with QBD_DISPOSABLE set to its exact name. Each race uses two backend processes and synchronized worker threads. Synthetic posted invoices exist only in disposable tests. Test helpers simulate discovery and responses without contacting QuickBooks.

