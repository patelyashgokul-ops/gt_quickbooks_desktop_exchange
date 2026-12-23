# Compatibility register

## Invoice supplement

The register below documents the discovery baseline. For Phase 3 see
[InvoiceAdd](https://developer.intuit.com/app/developer/qbdesktop/docs/api-reference/qbdesktop/invoiceadd),
[InvoiceQuery](https://developer.intuit.com/app/developer/qbdesktop/docs/api-reference/qbdesktop/invoicequery)
and the [SDK guide, chapter 31](https://static.developer.intuit.com/resources/QBSDK_ProGuide.pdf#page=406).
Dynamic pages returned a loading shell. The official SDK Onscreen Reference JSON supplied nesting, order, Desktop string limits and version constraints. Retrieve these files alongside the discovery files in project .test.

```powershell
curl.exe -fsSL --parallel 'https://static.developer.intuit.com/qbSDK-current/common/newosr/qbsdk/json/Invoice{Add,Query}{Rq,Rs}.json' -o 'p3#1#2.json'
```

Only US 13.0 is allowed for invoices. A reference search precedes customer and date search. The second query asks for 51, accepting at most 50. Any candidate blocks creation. Overflows stop the run. Add sends quantity and effective rate without Amount or an income override. References up to 11 printable ASCII characters pass through. Otherwise O plus the decimal move ID is used, retaining the original number locally. ExternalGUID is supported from version 9 and echoed in synthetic returns. It is checked on created invoices, never assumed unique or directly searchable.

The job UUID, database-unique 23-character hexadecimal recovery ID and per-request correlation ID are distinct. Add requires the matching newMessageSetID and zero message-set status. Only explicit 3120 or 3140 Error without a return takes the rejection branch. A missing identity, 9001, warning or interruption cannot authorize replay. Resending the saved Add as a status probe could execute it. Read-only searches preserve uncertainty. Listing 31-4 supplies the empty cleanup request with oldMessageSetID. Only a matching zero-status reply clears local pending cleanup. No global cleanup.

Odoo's HTTP retry boundary in odoo/http/retrying.py commits before returning the controller result. The same transaction persists the session claim, snapshot association, exact UTF-8 text, checksum and attempt. After commit, delivery can still fail. Timeout handling runs on authentication, interruption and scheduled checks. Changes between checking preferences, searching and executing Add remain possible.

The numeric limits are conservative application restrictions. OSR checks cannot establish executable SDK acceptance, Desktop rounding, permission prompts, GUID uniqueness, cleanup echoes or ledger postings. Keep the release interlock closed.

Target for device validation is Windows QBWC 2.x with Enterprise 24.0 US USD. No build or release is certified. Evidence was collected on the developer workstation on 2026-12-22. The SDK web reference is mutable. The local copies in project .test are validation inputs only.

| Official source | Implemented behavior | Still requires device evidence |
|---|---|---|
| [Troubleshooting service WSDL](https://test.developer.intuit.com/QBWC/TroubleshootWebServiceFS/Service.asmx?WSDL), unversioned | Document/literal SOAP 1.1 and 1.2 in http://developer.intuit.com/. tests/check_contract.py validates request and return wrappers using its inline XSD and compares both action bindings. serverVersion, clientVersion, authenticate, connectionError, sendRequestXML, receiveResponseXML, getLastError and closeConnection only. No interactive callbacks in this contract. | Confirm installed build, optional omissions, headers and clientVersion strings. The server does not host a WSDL. |
| [QBWC Programmer’s Guide 2.0](https://static.developer.intuit.com/resources/QBWC_proguide.pdf), chapters 4 and 10 and callback examples | Follow the sample ordering with ticket at index zero and path, empty current file selector, nvu, busy or none at index one. HCP is optional on first send. Its envelope is screened and contents discarded. Dedicated correlated queries supply trusted values. Send errors end with empty result and recorded error. Receive errors give -1. connectionError returns DONE without trying a different company. | Confirm no-work and busy handling, callback order, HCP and scheduling. Historical prose differs on array ordering. |
| Same guide pp. 35–37 | QBFS, Enterprise flag 0x8, stable application GUID and persistent unique FileID. QBWC may create a private Company DataExtRet named FileID. Match both GUIDs and expected company name. No unattended, personal data or disputed IsReadOnly flag requested. | Confirm actual access prompts, metadata creation and removal on a backed-up test file. Omission does not guarantee read-only client permissions. Query allowlist enforces application behavior. Re-authorize deliberately before any future writes. |
| [SDK Onscreen Reference](https://static.developer.intuit.com/qbSDK-current/common/newosr/index.html), current US JSON definitions, [Company](https://developer.intuit.com/app/developer/qbdesktop/docs/api-reference/qbdesktop/companyquery) and [Preferences](https://developer.intuit.com/app/developer/qbdesktop/docs/api-reference/qbdesktop/preferencesquery) | Bootstrap Host at 8.0. Select 13.0 or 8.0 in descending order from the intersection of advertised host versions and connector ceiling. Require explicit US QuickBooks Enterprise product wording and 24.0 or 2024 marker. Keep raw major/minor and supported versions. Company includes OwnerID after projections. AccountingPreferences/ClosingDate and MultiCurrencyPreferences including IsMultiCurrencyOn and HomeCurrencyRef drive checks. | Confirm product string, supported versions, currency display names, missing preferences, sales tax and absent closing date semantics. Missing values do not establish an open period. |
| Same SDK reference, nine QueryRq and QueryRs pairs | Common implementation floor 8.0 covers multi-currency preferences. OwnerID requires 2, return projections and metadata 4, customer/item iterators 5. Customer and Item use Start/Continue, All on Start, bounded MaxReturned and repeated return projections. Account, Terms, PaymentMethod and SalesTaxCode use All with metadata, cap plus one and no iterator. Item covers sales tax items and groups. | Verify iterator termination, name variants, request ID echo, empty results, metadata counts and projection behavior. Limit 250 per iterator page, 2,000 per unpaged list, 2,000 requests per session. Large unpaged lists fail closed. No incremental mode. |
| [SDK guide, status table](https://static.developer.intuit.com/resources/QBSDK_ProGuide.pdf#page=510) | Require statusCode, statusSeverity and statusMessage. Accept 0 Info with valid shape and 1 Info only as empty list. Treat all warnings as review-required pending proof of safe specific cases. Reject remaining codes, mismatched correlation, HRESULT and malformed payload. Do not expose remote status text. | Verify statuses against real empty lists, truncated responses and permission failures. |
| [SDK guide, message-set recovery](https://static.developer.intuit.com/resources/QBSDK_ProGuide.pdf#page=406) | No financial dispatch. A future writer must lock a verified binding, verify file, capabilities, current mapping revision, journal and period, persist the immutable outbound snapshot, operation ID, claim and newMessageSetID before dispatch. Persist acknowledgement and independently read back Invoice or ReceivePayment. Clear recovery state with oldMessageSetID only after durable processing. Unknown outcomes require recovery and review. requestID is correlation only. | Validate recovery support, stored message-set identity and response semantics before write authorization. Never blindly resend a write. |

## Contract reproduction

From project .test retrieve the WSDL as p2.wsdl and the [SDK JSON definitions](https://static.developer.intuit.com/qbSDK-current/common/newosr/qbsdk/json/HostQueryRq.json) using the same names as below. These are public Intuit resources. Keep them out of the distributed addon.

```powershell
curl.exe -fsSL 'https://test.developer.intuit.com/QBWC/TroubleshootWebServiceFS/Service.asmx?WSDL' -o p2.wsdl
curl.exe -fsSL --parallel 'https://static.developer.intuit.com/qbSDK-current/common/newosr/qbsdk/json/{Company,Preferences,Host,Item,Customer,Account,PaymentMethod,Terms,SalesTaxCode}Query{Rq,Rs}.json' -o 'p2#1#2.json'
../.venv/Scripts/python ../custom_addons/gt_quickbooks_desktop_exchange/tests/check_contract.py
```

The OSR checks compare generated names, declared attributes, field ordering and projected names. They also compile restricted request schemas in memory from US SDK definitions, filtering fields by minimum version. For 8.0 and 13.0, test the nine initial queries and the two iterator continuations. Each of the 22 positive checks has a negative control containing an unauthorized write element. These schemas cover the generated subset. They do not replace Intuit's full SDK Validator or genuine client testing.

## Failure handling

The [SDK error tables](https://static.developer.intuit.com/resources/QBSDK_ProGuide.pdf#page=516) inform the connection messages. For 0x80040416 open the intended file or configure its full path. For 0x8004041E resolve competing access before trying again. The callback ends the session without selecting another file. Unknown HRESULT details stay outside the audit data. Company marker failures and in-session path changes raise a high-severity exception and suspend the connection. The session retains only a digest of a supplied path. Missing paths alone never establish identity.

The [SDK iterator rules](https://static.developer.intuit.com/resources/QBSDK_ProGuide.pdf#page=79) govern full refresh. Each nonterminal page has a validated iterator ID. A response must consume exactly the expected number of remaining entries. No Stop request follows a zero count. Interrupted sessions restart with Start.

## Phase 4 • posted customer payments

Intuit sources used for the US subset include [ReceivePaymentAdd](https://developer.intuit.com/app/developer/qbdesktop/docs/api-reference/qbdesktop/receivepaymentadd), [ReceivePaymentQuery](https://developer.intuit.com/app/developer/qbdesktop/docs/api-reference/qbdesktop/receivepaymentquery), [InvoiceQuery](https://developer.intuit.com/app/developer/qbdesktop/docs/api-reference/qbdesktop/invoicequery) and the [Programmer's Guide](https://static.developer.intuit.com/resources/QBSDK_ProGuide.pdf), chapters 16 and 31. The reference pages presented a dynamic shell. The actual field checks use the downloadable [Add request](https://static.developer.intuit.com/qbSDK-current/common/newosr/qbsdk/json/ReceivePaymentAddRq.json), [Add response](https://static.developer.intuit.com/qbSDK-current/common/newosr/qbsdk/json/ReceivePaymentAddRs.json), [Query request](https://static.developer.intuit.com/qbSDK-current/common/newosr/qbsdk/json/ReceivePaymentQueryRq.json) and [Query response](https://static.developer.intuit.com/qbSDK-current/common/newosr/qbsdk/json/ReceivePaymentQueryRs.json). Download to the project .test directory before running tests/check_contract.py alongside the earlier definitions.

```powershell
curl.exe -fsSL --parallel 'https://static.developer.intuit.com/qbSDK-current/common/newosr/qbsdk/json/ReceivePayment{Add,Query}{Rq,Rs}.json' -o 'p4#1#2.json'
```

Payment jobs reuse the financial run slot and the original authentication, session, company and recovery boundaries. The internal names invoices and invoice_job_id are retained for schema compatibility. The job document type selects the serializer. Only the server can issue stages.

| Stage | Request and evidence |
|---|---|
| Reference, CustomerDate | ReceivePaymentQuery by number, then same-day TxnDateRangeFilter and EntityFilter with ListID. Request 51 and refuse more than 50. No iterator continuation in financial mode. Exact known connector payments can be excluded after comparison. |
| Before | InvoiceQuery with the bound TxnIDs and lines. Compare the original invoice and current expected balance. Store one comparison per target in this run. |
| Add | One ReceivePaymentAddRq. CustomerRef, ARAccountRef, TxnDate, RefNumber, TotalAmount, PaymentMethodRef, DepositToAccountRef, ExternalGUID and repeated AppliedToTxnAdd in that order. RefNumber is limited to 20 characters. ExternalGUID requires US 9.0 or higher. Each application specifies TxnID and PaymentAmount. IsAutoApply is an alternative in the schema. Neither boolean value implements explicit applications. |
| Readback, Candidate | ReceivePaymentQuery by exact TxnID with IncludeLineItems. Compare the header, EditSequence presence, external identity for dispatched operations, AppliedToTxnRet invoice IDs, types and Amount, computed unused amount and any returned UnusedPayment. Require exact cents. Reject duplicates, discounts, links, unexplained credit and unsupported structures. |
| After | Reread the invoices and compare the expected post-payment balances. Persist discrepancies without changing the original invoice snapshots. |
| Cleanup | An empty request set with the original oldMessageSetID. Only after successful verification under active authorization. |

Successful Add requires correlated 0 Info, one transaction and the original message-set echo. An empty 3120 or 3140 Error response with valid recovery metadata takes the existing rejection path. Other ambiguous outcomes require investigation. A lost response never triggers replay. The same 23 hex character identifier is retained throughout. Odoo's http/router.py invokes http/retrying.py, which flushes and commits the request transaction before returning the response. No application commit or cross-callback database lock is needed.

Qualification must still validate payment method semantics, account types, omitted zero fields, multi-ID results, response cardinality, external GUID and recovery echoes, permission errors and independent accounting effects. The OSR checks are structural subset checks. No licensed SDK validator or real ledger was available.
