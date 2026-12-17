# UX backlog

Found by walking the offline demo headless (Chromium, 390x844 and 1440x900, kk/ru/en, dark and light) as a donor, an auditor and a fund organizer. Ordered by how much it costs a real person. Items marked "fixed" are already in the code.

## Open

1. **Phone header: three controls are under 44 px wide.** The language buttons are 34 px, the theme toggle 36 px, and the "Audit" link is 41 px in English. Height is 44 px, so only the width misses. The header already has zero spare width at 390 px (brand, testnet pill, Audit, 3 languages, theme), so widening everything wraps it. Needs a design decision: one language button that opens a short list, or the testnet pill moved under the brand.
2. **Phone header has no "Ask" link** (hidden at 480 px and below for the same width reason). It is reachable from the footer on every page, which is two scrolls from the top. Folds into item 1: a language menu frees room for it.
3. **Waiting for a payment does not say when the server stops answering.** The page polls every 4 s and swallows errors, so if the API goes away while a donor is on the "waiting" step the message stays "waiting" forever. Show "can't reach the server, your code is saved, retry later" after a few failed polls.
4. **Ask: nonsense input still gets an answer at about 47 % match.** "zzzqqq blorf" returns the donor-code answer. A floor on the match score, or a visible "weak match" line before the answer, would be more honest. This is a change in `core/ask.py`, with its held-out sets to re-measure.
5. **Unknown routes fail quietly.** `#/nonsense` shows the home page and `#/c/<slug>/vote/999` shows the fundraiser with no mention that the proposal does not exist. A one-line notice would help someone with a broken link.
6. **Offline and "server down" look the same.** Both say "Couldn't load the data ... fund's server is down". `navigator.onLine` can tell them apart.
7. **Inline links in tables are small** (transaction ids 16-21 px high, `P1` chips 26x20). Each has a larger invisible hit frame, so taps work, but the visible target is tiny for keyboard focus rings. Low priority.
8. **Copy failure is silent.** If both the clipboard API and the fallback fail, the button still says "Copied". Needs a tested fallback path.
9. **Voting was walked up to the key form only** (invalid key message and "no key, donate first" path are fine). A full vote needs a confirmed demo donation with a known key; worth a scripted end-to-end run.

## Fixed in this pass

- Find my donation: the box cut a pasted vote key at 12 characters, so the hint "this looks like your vote key" never showed. It now takes up to 24.
- After "Get payment link" focus fell to the page body; it now moves to the Donate heading of the new panel.
- The QR image's alt text was the whole payment URI (address, amount, memo read aloud). It is now a short translated sentence in kk, ru and en.
- The Copy buttons all read just "Copy" to a screen reader; they now say what they copy (code, key, link, address, memo).

## Checked and fine

No horizontal overflow on any page at 390 or 1440, in any language or theme. No console errors; the only failed request is the intended 404 for an unknown fundraiser. API down, offline and invalid code states all show a message and a retry. Home to a payment QR is three clicks (fundraiser, amount, Get payment link).
