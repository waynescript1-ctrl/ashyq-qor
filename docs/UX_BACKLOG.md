# UX backlog

Found by walking the offline demo headless (Chromium, 390x844 and 1440x900, kk/ru/en, dark and light) as a donor, an auditor and a fund organizer. Only open items are listed here; what was fixed is in the git history and pinned by tests.

## Open

1. **Voting in the browser was walked only up to the key form** (invalid key message and "no key, donate first" path are fine). The same path is now scripted at the API level, as the page calls it: donate with a browser-made code, confirm, vote, be counted, change the vote with the next level (`tests/test_vote_flow.py`). A browser walk of the last steps is still to do.
2. **The "server stopped answering" wait message is tested by hand only**; the unit tests cover copy, routes and offline.

## Needs a native read

- The Kazakh strings for waiting, offline, not found and copy are machine-drafted and need a native speaker's read. The phone header labels in kk and ru at 360 px are tight but do not overlap.

## Checked and fine

No horizontal overflow on any page at 390 or 1440, in any language or theme. No console errors; the only failed request is the intended 404 for an unknown fundraiser. API down, offline and invalid code states all show a message and a retry. Home to a payment QR is three clicks (fundraiser, amount, Get payment link).
