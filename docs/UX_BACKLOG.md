# UX backlog

Found by walking the offline demo headless (Chromium, 390x844 and 1440x900, kk/ru/en, dark and light) as a donor, an auditor and a fund organizer. Ordered by how much it costs a real person. Items marked "fixed" are already in the code.

## Open

1. **Voting was walked up to the key form only** (invalid key message and "no key, donate first" path are fine). A full vote needs a confirmed demo donation with a known key; worth a scripted end-to-end run.
2. **The "server stopped answering" wait message is tested by hand only**; the unit tests cover copy, routes and offline.

## Fixed in this pass

- Find my donation: the box cut a pasted vote key at 12 characters, so the hint "this looks like your vote key" never showed. It now takes up to 24.
- After "Get payment link" focus fell to the page body; it now moves to the Donate heading of the new panel.
- The QR image's alt text was the whole payment URI (address, amount, memo read aloud). It is now a short translated sentence in kk, ru and en.
- The Copy buttons all read just "Copy" to a screen reader; they now say what they copy (code, key, link, address, memo).
- Phone header: language buttons fold into one 44 px button with a short list, theme toggle and Audit are 44 px wide, the testnet pill sits under the brand name, and "Ask" now shows next to Audit. Checked at 360, 390 and 430 px in kk, ru and en, both themes: no horizontal scroll, header height unchanged (80 px). The Kazakh and Russian labels at 360 px are tight but do not overlap.
- Ask: gibberish ("zzzqqq blorf", "asdkjh", "lorem ipsum") is already refused by the 0.2 score floor (`core/ask.py`); the 47 % in the first walk was not reproducible on this code. A test now pins it. Held-out numbers unchanged (top-3 91.7 %, refused out-of-scope 96.2 %).
- Waiting for a payment: after three failed polls (no answer or 5xx; a 404 still means "not seen yet") the status says the server is not answering and the code is saved; it returns to "waiting" when the server answers again. Offline is worded separately.
- Unknown routes and unknown proposal ids show a one-line "not found" with a link back.
- Offline and server-down errors differ (`navigator.onLine`).
- Copy failure: "Copied" shows only if the text really reached the clipboard; otherwise the text is selected and the button says to press Ctrl+C or long-press. Tested.
- `P1` chips and transaction-id links have a larger visible box (about 31x24 and 32 px high).
- The Kazakh strings added in this pass (waiting, offline, not found, copy) are machine-drafted and need a native read.


## Checked and fine

No horizontal overflow on any page at 390 or 1440, in any language or theme. No console errors; the only failed request is the intended 404 for an unknown fundraiser. API down, offline and invalid code states all show a message and a retry. Home to a payment QR is three clicks (fundraiser, amount, Get payment link).
