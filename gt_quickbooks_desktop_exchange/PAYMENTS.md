# Customer receipts • administrator guide

**Live financial dispatch is disabled.** Local preflight and the automated demonstration are available. The initial qualification target is QuickBooks Desktop Enterprise US 24.0, USD, multicurrency off and qbXML 13.0. Use a disposable company for qualification. Never point a test at a customer file.

This application exports accounting records. It does not collect money, initiate transfers, charge cards, synchronize bank deposits or automatically correct past transactions. It never chooses which invoices to pay. No card data, gateway secrets or free-text payment memo belong in the document number.

## Configure the company

1. Follow [connection setup](README.md) and [invoice preparation](INVOICES.md). Verify the company file, refresh masters, check closing evidence, assign a responsible accountant and approve invoice access. The exchange start date is inclusive. Closing dates are exclusive. The latest applicable local or remote restriction wins.
2. Match the commercial customer and receivable account to the same ListIDs used by the verified invoices. Approve the inbound method line for its journal under Payment Mapping. Cash requires a cash journal. For a bank journal, select the verified check, electronic check, card classification or explicitly reviewed Other method for a transfer. The classification records how the customer paid. It authorizes no processing.
3. Under Account Mapping approve the actual debit account. Direct bank or cash receipts require the journal default liquidity account and an ordinary USD Bank destination. A reconcilable outstanding receipts asset requires a verified OtherCurrentAsset with special type UndepositedFunds. Never substitute a bank balance for unsettled receipts. Configure the method's payment account first. The connector cannot export payments without a posted entry.
4. Confirm the intended cutover, QuickBooks permissions and receipt accounts. A manager can approve posted receipts separately on the connection or suspend them. Approval attests to the configuration. The release interlocks still prevent live queueing and dispatch. Reapprove after changes to owner, cutover or credentials. Review any change in mappings before continuing.

## Record and validate

Register a customer receipt through Odoo Accounting. The policy recognizes a posted receipt, including an approved outstanding receipt. Bank settlement can occur later. Match the clearing side against the actual bank statement in Odoo and handle deposits separately in Desktop. A payment status transition alone cannot create another export.

The source needs a positive USD amount, matching payment and posting dates, and two equal opposing journal lines. Each partial match must connect the payment AR credit directly to a posted invoice AR debit for that customer and account. Company and both transaction amounts must agree exactly in cents. Multiple direct matches to the same invoice are added together. The full reconciliation group, invoice balance and bank settlement are never used to infer allocations.

| Example | Explicit application | Remaining balance |
|---|---|---|
| USD 400 received on USD 1,000 | 400 | 600 |
| Three receipts on USD 1,000 | 300, then 500, then 200 | 700, then 200, then 0 |
| USD 10,000 on three invoices | 5,000 + 4,000 + 1,000 | 0, 0 and 2,000 |

Each payment must be fully allocated. Investigate advances, excess cash, fees, write-offs, credit notes, currency differences, early payment discounts, cash basis tax, withholding and settlement batches outside this workflow. Vendor payments, outbound payments, internal transfers, reversals and statement-only receipts are unsupported. Do not change legitimate accounting entries to pass validation.

Open **QuickBooks Exchange → Exchange → Customer Payments**. Choose **QuickBooks preflight** on a payment or select several from one company and use the list action. Review the source journal entry, approved references, allocation amounts and exceptions. Export missing invoices separately. Refresh an expired invoice comparison with **Verify by TxnID** from its history. Local eligibility always leaves duplicate and current balance checks pending.

In a qualified deployment **Queue eligible receipts** repeats validation and includes only eligible records. Review exclusions and totals on the batch. Each payment has one job. Each job has a table of invoice applications and a history of comparisons. A zero displayed while awaiting verification is not evidence of a remote posting. Check verification status and the dated comparisons. The initial subset allows up to 50 invoices and 500 direct matches per receipt. Payment numbers must be printable ASCII up to 20 characters.

## Connector processing and investigation

- Each authenticated run verifies the file and preferences. It searches payments by number and by customer on the payment date. A possible existing receipt stops creation. Results above 50 or incomplete responses require investigation. These bounded checks cannot establish absence outside their scope. Reconcile both ledgers before setting the cutover.
- A manager with accounting access can request a candidate query by exact TxnID. Review customer, dates, references, destinations, invoice IDs and amounts. Obtain independent evidence such as a remittance and accounting register reference. Link only a verified identity, document an unrelated candidate or leave the case open. Resolving an exception never confirms a posting.
- The connector reads all target invoices by TxnID immediately before Add. It compares original amounts and line identities, then compares Desktop balances to original totals less verified connector applications. It has no facility for arbitrary opening credits. Unexplained differences, closed historical invoices and unverified legacy allocations block dispatch. A later payment waits for earlier overlapping work. An external Desktop edit between query and posting is still possible.
- Acknowledgement creates a permanent payment binding. Exact payment readback checks the complete invoice-to-amount map and unused payment. A second invoice read checks remaining balances. Review discrepancies even when the payment total is correct. The connector cannot attribute every balance difference to this payment.
- If acknowledgement is lost, keep the operation uncertain. Use **Find existing transactions**, investigate each result and verify the original external GUID. An empty search cannot establish failure. Preserve the original recovery ID. After an evidence-backed link, resolve documented issues and request payment verification. No blind replay, automatic reversal or manual success override is available.
- For an unsent block, resolve the cause, record the evidence and use **Recheck unsent operation** only when the original snapshot is still valid. If the snapshot changed, stop and investigate. A cancelled, reversed or reassigned receipt keeps its historical evidence. The scheduled financial check flags divergence. Reconcile manually before allowing further dependent work.

## Reproducible simulated demonstration

Run TestPayments.test_demonstration using the disposable test setup in [the engineering report](PHASE4.md). Industrial Supplies Customer has three posted invoices corresponding to INV-001 through INV-003. Odoo assigns the actual numbers. The test uses 8% tax on USD 4,629.63, 3,703.70 and 2,777.78 to reach the exact gross amounts in the table above. It exports and verifies all three through simulated HTTP callbacks, registers a single receipt, reconciles it, checks the three allocations, verifies the returned payment and reads the remaining balances. It checks duplicate prevention, an unapplied receipt and a closed date. No Desktop or official Web Connector process participates in this demonstration.
