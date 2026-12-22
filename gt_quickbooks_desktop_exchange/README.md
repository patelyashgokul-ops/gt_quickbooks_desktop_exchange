# QuickBooks Desktop Exchange

Golok Technology · 20.0.1.0.0 · Odoo 20 Community · OPL-1 · USD 219

**Phase 1 only. Live QuickBooks exchange is unavailable.** This add-on stores company settings, validated mappings, job evidence, acknowledgements and investigation history. It provides no SOAP route, QWC download, discovery button, export action, cron or inbound financial posting. No Desktop edition has been certified.

[Request a demo](mailto:patelyash.gokul@gmail.com?subject=Schedule%20Demo%20-%20QuickBooks%20Desktop%20Exchange) · [Acceptance register](ACCEPTANCE.md) · [Phase 1 evidence](PHASE1.md)

## Installation and administration

1. Put this folder under a configured custom addons path. Restart Odoo, refresh Apps and install QuickBooks Desktop Exchange. Direct dependencies are the Community account and mail modules (both LGPL-3). Password hashing uses passlib from Odoo's environment. No middleware is needed.
2. Assign QuickBooks Viewer, Operator or Manager to internal users. Operators inherit Viewer. Managers inherit Operator. These groups grant no accounting access. Assign the necessary accounting permissions separately for source documents and master data. Restrict exchange membership to users authorized to see transaction identifiers and exception details.
3. In QuickBooks Exchange → Configuration → Connections select the company, name the connection, assign a responsible user and set protective dates. The expected file is a hint. A filename, installation UUID or company name cannot prove file identity.
4. A manager can rotate the password. Copy it from the one-time notification into a password manager and dismiss it. Rotation revokes all sessions. Use HTTPS, disable request and response body logging and never enter secrets in notes or evidence. Lost passwords require rotation. A new connection remains awaiting verification. There is no manual activation. Suspension and archival revoke tickets. A changed expected file suspends the connection. Archives are frozen.
5. Mappings need discovered references, so fresh installations have none. Managers approve a draft with exactly one matching local record and one active reference for the same file. Use shared partners or products where permitted. Archive an approved mapping before replacement. A revision change invalidates unsent validation across that connection. This conservative policy can require revalidation of unaffected jobs.
6. Viewers inspect the queue, attempts, batches and exceptions. Assigned operators can investigate and retry only confirmed unsent work. Managers record a resolution reason and evidence reference before resolving a case. Closing a case leaves job and binding history unchanged. Assignment uses the exception record itself, with no duplicate mail activities.

## Persistence and recovery

The private service methods live on their Odoo models. Public ORM writes are allowlisted. Company restrictions and role grants use this revision's unified ir.access model. Authentication fields and snapshots use Odoo's superuser-only field marker. Passwords are random 32-byte values hashed with salted PBKDF2-SHA512. Random 32-byte tickets are represented by SHA-256 digests, scoped to a connection and company, and expire after 15 minutes regardless of activity.

A job starts in draft. Validation can block it or queue it. The claim checks source evidence, mapping revision, dependency, currency, document status and date before entering in_flight. Unknown or stale remote closing evidence blocks dispatch. A verified remote observation is trusted for at most one hour. A date must be later than both applicable cutoffs and on or after the exchange start. No code changes accounting dates, locks or posted records.

The local Add key hashes connection UUID, operation, source model and database ID. One logical job persists across retries. Locks serialize enqueue and claim within a file. Unique indexes are the final duplicate guard. The snapshot stores source and file fingerprints and the supplied mapping identities. It is foundation evidence, not a serialized financial request. A batch succeeds only when every child is verified. Failed, blocked or uncertain children prevent success.

An accepted response creates a durable binding to the opaque TxnID for the file and transaction type. A ListID identifies a master record. An invoice number is display data. Acknowledged jobs still require independent readback. Rejections fail. Confirmed unsent requests can be retryable. If an Add might have reached Desktop, a lost response means uncertain. Never reissue an uncertain Add based on requestID, time elapsed or manager approval. Preserve the key and original evidence. Investigate supported message-set recovery and remote lookup before accepting a recovered TxnID. Phase 1 has no uncertain replay path. Local uniqueness cannot guarantee exactly-once delivery.

Completed attempts and acknowledged bindings are retained indefinitely. No application role can delete history. Protect backups and restrict database administration. Privileged database changes or uninstall can destroy audit evidence.

## Accounting interfaces checked in this source

- A customer invoice is account.move with move_type out_invoice and state posted. Draft and cancel are ineligible. Inspect line_ids and account_id.account_type asset_receivable on account.move.line.
- Customer receipts use account.payment with partner_type customer and payment_type inbound. States are draft, paid, reconciled, canceled and rejected. The journal_id and payment_method_line_id identify the journal and method. The optional move_id links to a journal entry. A paid state alone proves no allocation.
- Follow matched_debit_ids and matched_credit_ids to account.partial.reconcile debit_move_id and credit_move_id. Reconcile amount is in company currency. Check debit_amount_currency and credit_amount_currency against the corresponding sides. Future allocation must verify the payment move and each invoice line, reversals and outstanding amounts.
- Compare currency_id with company_id.currency_id and use res.currency.rounding and compare_amounts. No foreign currency workflow exists. account.account uses company_ids. Journals and taxes use company_id. product.product delegates to the template and partners and products may be shared.
- res.company._get_user_fiscal_lock_date(journal) combines fiscal, hard and applicable journal locks. Tax locks are separate. Preserve standard access checks and lock enforcement. This add-on does no accounting posting. Accounting roles such as account.group_account_invoice, account.group_account_readonly and account.group_account_manager remain independent of exchange roles.

## Phase 2 contract

Target Windows QBWC over HTTPS, official qbXML and a US USD Enterprise 24.0 disposable file. Verify the current WSDL, qbXML schema, file identity evidence, closing-date capabilities and supported recovery identifiers before implementing the adapter. Official starting points are [Web Connector](https://developer.intuit.com/app/developer/qbdesktop/docs/get-started/get-started-with-quickbooks-web-connector), [InvoiceAdd](https://developer.intuit.com/app/developer/qbdesktop/docs/api-reference/qbdesktop/invoiceadd) and [ReceivePaymentAdd](https://developer.intuit.com/app/developer/qbdesktop/docs/api-reference/qbdesktop/receivepaymentadd).

Odoo defines route in odoo/http/routing_map.py and user, public, none and bearer authentication in base/models/ir_http.py. Future routing must independently authenticate QBWC, constrain database selection, bound and harden XML parsing and redact transport logs. Bind authenticated discovery to a stable, independently verified file fingerprint. A mismatch returns false and records suspension. Commit that outcome. Never replace the stored fingerprint. Normalize verified product facts before calling _verify_identity. Only a trusted adapter may activate or issue tickets. If the SDK lacks closing-date evidence, retain fail-closed behavior until a verified manager workflow exists.

Persist actual immutable request evidence and commit a claim before sending anything in a later phase. Extend the fingerprint for full document, tax and allocation semantics. Pass all applicable mappings to _enqueue. Resolve stale in-flight work conservatively. Only pass proven_unsent after establishing that no write reached Desktop. Handle conflicting identities with a savepoint and duplicate_conflict exception. Separate acceptance from readback and financial verification. No automatic remote editing, deletion or master creation.

## Testing

On this workstation run `pwsh -File .test/qbd_run.ps1` from the Odoo project root. The launcher uses the existing configuration, a unique fresh database, no demo data, an install, an upgrade and selected upstream regressions. The PostgreSQL role needs database creation permission. Logs and static validation live in the project-root .test directory. The launcher retains the disposable database. Never target business data.

Odoo discovers tests under tests/. The committed concurrency fixtures require a database starting ``gtqbd_p1_`` with QBD_DISPOSABLE set to its exact name. Each race uses two backend processes and synchronized worker threads. Synthetic posted invoices exist only in disposable tests. Test helpers simulate discovery and responses without contacting QuickBooks.

