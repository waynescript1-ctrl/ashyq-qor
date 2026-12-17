# Usability walkthrough: four people, 1440 and 390 px

The demo (MockChain, payments complete by themselves) was walked through in headless Chromium at
1440 px and 390 px as four people. Every moment of confusion is listed with what changed.
Screenshots before and after: [web/shots/ux/](../web/shots/ux/) (`before-*` and `after-*`).

## 1. Donor: a student, or a grandmother in Pavlodar who has never used crypto

| Moment | Confusion | Change |
|---|---|---|
| Home, first screen | A slogan and one sentence; nothing says what to do | One plain line (fundraising for good causes, anyone can check, no names), three numbered steps, links "Check the fund yourself" and "Start a fundraiser"; each card has a Donate button |
| Campaign page | The donate form is below the vote cards: off screen at 1440 px, three screens down at 390 px | "Donate to this fundraiser" and "How to check?" buttons under the title |
| Donate form | "Zcash wallet" is never explained | "What is a Zcash wallet and where do I get one?": a phone app like a banking app without a name, Zingo or Zodl, test coins on testnet |
| Payment screen | QR, a 140-character address, "Memo", code and vote key all at once; the key, shown only once, is last | Code and vote key come first with "Save them now" and "Copy both"; then the QR; address, amount and memo folded under "QR not working? Enter it by hand"; "memo" is "note (memo)" |
| Waiting | No idea how long it takes | "Usually 1–2 minutes; you can close the page and find it by code" |
| Paid | The page rebuilt itself and jumped to the bottom (the dark key block) | The view returns to "Donation received", which links to voting |
| Find my donation | Typing the 16-character key gives "the code is 8 characters" | "That looks like your vote key; here you need the 8-character code" (and the reverse in the vote form) |
| Vote | "until block 3 150 200, 77 bl. left" | "≈ 32 min left (until block 3 150 200)"; "Your vote weighs 0.25 ZEC: what you gave"; "No key? Donate first" link |
| Errors | "Check that the server is running" | "Check your internet and reload; if that doesn't help the fund's server is down, try later" and a Reload button |

## 2. Fund volunteer (animal shelter)

| Moment | Confusion | Change |
|---|---|---|
| Anywhere on the page | Nothing says how a fund gets here, how to propose a spend or post a receipt | New page `#/start` ("For funds" in the footer, "Start a fundraiser" on the home page): open a fundraiser with its own wallet, propose a spend (text pinned on chain), pay with the receipt note `AQ1\|<slug>\|OUT\|P<N>\|<receipt>`, what everyone sees and what nobody sees, why the audit key cannot be taken back; operator commands folded away |
| A campaign with no proposals | The "Donors decide" section vanished | It stays and says what will appear and when, with a Donate link |
| No spends yet | "The fund hasn't spent anything" | "...Every spend will appear here with its receipt" |

## 3. Skeptic or journalist

| Moment | Confusion | Change |
|---|---|---|
| "Check it without trusting us" | Viewing key, UFVK, birthday, SHA-256, zecd in one block; Zkool, which does not take this key | Three steps first (copy the audit key and start block; add it in Zingo or Zodl as view-only; every amount should match); "What is this?" gives the technical name; fingerprint and zecd under "For specialists" |
| Audit page | Report hashes and CLI commands, no starting point | "Check in three steps": download report.csv (opens in Excel), compare with the audit key in a wallet, check a donor's receipt by code; the CLI section is titled "For specialists" |

## 4. New developer

| Moment | Confusion | Change |
|---|---|---|
| README, first screen | A dense paragraph; status before the quick start; no pictures | Three lines (what, who, why Zcash), three phone screenshots, quick start in four commands |
| Repository | No map, no rules | [CONTRIBUTING.md](../CONTRIBUTING.md): folders, checks, conventions (plain words, three languages, strict page, generated numbers) |

## Telegram bot

Shorter first message; the payment message starts with the code and says 1–2 minutes; "audit key"
instead of "viewing key"; a "Check my donation" button instead of "/check"; "Check again" while a
payment is not there yet; an unknown message gets "Sorry, I didn't get that" before the menu.

## Measured on every page

No horizontal scroll at 390 px. Every button, field, toggle and stand-alone link is at least 44 px
tall; small links inside text get an invisible 44 px hit frame. No text below 13.5 px (it was 12 px
on copy buttons and 12.5 px on amounts in tenge, transaction ids and hashes).
