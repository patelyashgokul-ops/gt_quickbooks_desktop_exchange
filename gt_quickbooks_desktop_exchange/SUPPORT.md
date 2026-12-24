# Deployment limits and support

**If an invoice or receipt might have reached QuickBooks, stop. Do not enter it manually, send it through another connector, create a replacement connection or retry the Add.** Keep the original operation and all dependent receipts on hold until the original outcome is established.

## Compatibility

| Component | Qualification status |
|---|---|
| Odoo | Community 20.0 only. Local installation and synthetic tests use revision 296f75f32e96875088f17b95bc6ae31032cef3b1 with account and mail. |
| Windows | The customer must provide a licensed QuickBooks Desktop installation, a supported Windows environment, an authorized company and the [official Web Connector](https://developer.intuit.com/app/developer/qbdesktop/docs/get-started/get-started-with-quickbooks-web-connector). QODBC is unnecessary. |
| Desktop | No edition, release, Windows combination or client build verified. The evaluation target is Enterprise 24.0 US, USD only, multicurrency off. Use an authorized disposable company exclusively. |
| Protocol | QBWC 2.x target. Local contract tests cover discovery using qbXML 8.0 and 13.0 and financial messages using US 13.0. Live writes, recovery replay and status probes are locked. Manager approval cannot remove these locks. |

The Windows client starts each conversation. No updates happen while it is stopped. During discovery, the client sends company information, preferences and master references to Odoo. Treat those records, local snapshots, financial descriptions, audit references and backups as confidential. Limit access to the accounting team. No telemetry or automatic support upload is included.

Exclude Online, Mac, POS, other regions and currencies, jobs as invoice customers, purchase and payroll workflows, vendor documents, stock, refunds, credit notes, advances, overpayments, write-offs, complex or cash-basis taxes and general ledger synchronization. No remote edits, deletion, automatic master creation, settlement export, card processing, fund transfers or automatic deposits.

## Diagnose a blocked update

| Symptom | Next action |
|---|---|
| Login rejected or session expired | Match the generated username and saved password to the same connection. Wait for the throttle window to clear. Rotate if lost, then replace the saved password. For an expired session check for uncertain work first. Restart interrupted discovery with a full refresh. |
| Certificate, endpoint or routing failure | Check certificate trust, expiry and hostname from Windows. Compare the QWC AppURL against the dedicated HTTPS origin and callback path in [setup](README.md#configure-windows-discovery). Verify the proxy sends the correct host and scheme to one database. Regenerate the configuration after correcting the origin. |
| Company unavailable or access denied | Open the intended file on the authorized Windows machine. Have its administrator review Integrated Applications permissions. Check the configured path and exact company name. Suspend on any identity discrepancy. |
| Unsupported version or preferences | Record product, country, QBWC build and negotiated version. Verify USD and multicurrency settings. Missing SDK support requires compatibility review. Leave the operation blocked. |
| Missing customer or item | Complete Refresh Masters. Match the top-level customer and exact product variant to active references. Check units, taxability and item income account before manager approval. |
| Tax, account or payment method rejected | Compare the posted AR, revenue, single exclusive rate, tax codes and receipt clearing account with the approved mappings. Archive obsolete pairs and validate replacements. Never substitute a bank account simply to clear an error. |
| Closed date | Check the period workbench, manager cutoff, inclusive start, Odoo locks and evidence age. Refresh preferences. Keep closed documents out of the exchange. Never change posted dates or request the closing password. |
| Waiting for invoice or insufficient balance | Verify every linked invoice by TxnID. Compare its open amount with verified and pending applications. Investigate changed, missing or externally paid invoices before proceeding. |
| Unsupported allocation | Inspect the posted receipt entry and direct AR matches. Every cent must be allocated to eligible invoices for the same customer. Exclude discounts, advances, fees and write-offs. |
| Existing candidate or lost response | Use Recovery Cases and independent registers. Compare customer, date, original totals, destination, allocations and external identity. Require exact transaction readback. An empty search gives no permission to recreate. |
| Checksum conflict or missing recovery state | Preserve the request, digest, identifier and case. Escalate for independent investigation. Never clear global SDK history. |
| Remote difference or local change | Compare historical evidence with both ledgers and request fresh reconciliation. Review reversals, resets, unreconciliation and reallocation with the accountant. The connector makes no corrective posting. |
| Restore, clone or migration | Report the restore immediately, isolate the old copy and suspend exchange. Copies can retain the identity markers. Follow [restore procedures](OPERATIONS.md) before any renewed approvals. |

## Upgrade and removal

Back up the database and filestore consistently and test restoration offline. Suspend the connector, preserve the audit trail and rehearse updates on an isolated copy. A development installation numbered 20.0.5.0.0 needs an explicit module update for this lower-numbered release. Compare mappings, identities, recovery cases and reconciliation records before resuming even read-only work.

**Uninstall removes local connector history, including duplicate-prevention evidence.** It does not undo external postings. Recreating a connection can also separate transactions from their history. Do not use either procedure to fix an error. After reinstallation keep dispatch disabled, reconcile the complete historical period and establish a verified cutover and file identity.

## Contact Golok Technology

A manager can open Connections → Operations → Review support diagnostics. Inspect the on-screen summary and manually copy only necessary, sanitized details. Include addon and Odoo versions, Desktop edition and maintenance release, QBWC build, error code, operation reference, symptoms and redacted screenshots.

Never send passwords, session tickets, private keys, bank or card information, raw XML, company files or unredacted backups.

[Request support](mailto:patelyash.gokul@gmail.com?subject=Support%20Request%20-%20QuickBooks%20Desktop%20Exchange) · [Schedule a demo](mailto:patelyash.gokul@gmail.com?subject=Schedule%20Demo%20-%20QuickBooks%20Desktop%20Exchange) · patelyash.gokul@gmail.com
