# Unstoppable Wallet: ZIP-321 fixes

A donor who scans our QR in Unstoppable Wallet (Android) pays the right address and amount, but the memo that carries the donor code is dropped, so the donation gets no vote weight. We read the wallet's code (`develop` branch, commit `214feb1d0`), wrote four small patches and ran them in a debug build. Evidence and context: [ECOSYSTEM_FINDINGS.md](ECOSYSTEM_FINDINGS.md#1-unstoppable-wallet-android-drops-the-zip-321-memo).

**Status: the patches are written and tested locally. They are not submitted upstream yet.**

## 1. The memo is filled in

The same `zcash:` link with `memo=...` (our `AQ1|baspana-almaty|QMG4K8YH|for the shelter`), pasted into the send flow.

![Before: the Memo field is empty. After: it holds AQ1|baspana-almaty|QMG4K8YH|for the shelter](img/unstoppable-memo.png)

## 2. A link the wallet cannot honour is refused

The same link with an extra `req-unknown=1`. ZIP 321 says a request with a `req-` parameter the wallet does not understand must be rejected. Before, the wallet paid it anyway; after, it shows "Invalid Address".

![Before: the link is accepted and the parameter ignored. After: Invalid Address](img/unstoppable-req.png)

## What the four patches do

| Patch | Change | Tests |
|---|---|---|
| Read ZIP-321 memo, label and message | decode `memo` as unpadded base64url (at most 512 bytes, shielded recipient only); pass it through the deep-link path; reject unknown `req-` parameters, indexed multi-payment requests and a doubled address | `ZcashPaymentUriTest` 16/16, `AddressUriParserAmountTest` 9/9 |
| Strict amounts | refuse amounts outside the ZIP 321 grammar (`0.123456789`, `1e3`, `+1`, `.5`, more than 21 million) | `ZcashUriAmountTest` 9/9 |
| Repeated parameters | refuse a link that repeats a parameter | `ZcashUriDuplicateParamsTest` 5/5 |
| Remove the unused memo decoder | delete dead code | module builds, 13 test classes pass |

Two further findings (the transparent receive address is never rotated; history shows only the first memo) are written up as issues, also not filed yet.
