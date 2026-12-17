# Demo script (screen recording, max 3:00)

Screen + voice only. One continuous scenario on **testnet**: donate → vote → spend under the proposal → independent audit with the viewing key in a second tool → one failure case → limits. Waiting for blocks (about 25 s each) is cut; every cut is said aloud.

Preparation (before recording):
- `docker compose up --build` is running and synced (`/api/health` shows the tip, `error: null`).
- `infra/fund.json` has an open proposal P1 with a deadline about 15–20 blocks ahead, and the fund has sent its anchor `AQ1|<slug>|PROP|P1|<sha256>`.
- The donor wallet (Zingo, Zodl or `zecd-donor`) holds a little TAZ; the fund wallet (`zecd-fund`) holds enough for the spend.
- A second, independent viewer is ready in another window: a fresh `zecd init --ufvk=... --birthday=...` in its own data directory (or Zkool / another wallet that accepts a UFVK). It must not share anything with the app's watch-only wallet.
- Fallback if testnet is unusable: record the same flow on the regtest stack (`python infra/regtest/run_regtest.py`) and say "private regtest chain" on screen.

| Time | On screen | Narration (EN) | Озвучка (RU) |
|---|---|---|---|
| 0:00–0:15 | Campaign page: raised / spent / balance, the woven strip, "Donors decide" with P1 open | "Charity collections lose trust because nobody sees the spending, and a bank transfer shows the donor's name. Ashyq Qor makes the fund's books public, keeps donors private, and lets donors decide the spending, on Zcash testnet." | «Сборам не доверяют: расходов не видно, а перевод на карту показывает имя. Ашық қор открывает книги фонда, скрывает донора и даёт донорам решать, на что тратить. Всё на testnet Zcash.» |
| 0:15–0:35 | "Get payment link": donor code and vote key first ("Copy both"), then the QR; address, amount and memo `AQ1\|slug\|CODE` under "Enter it by hand" | "A ZIP-321 link: fund address, amount, and a memo with a donor code. The code comes from a vote key made in this browser; the server never sees the key." | «Ссылка ZIP-321: адрес фонда, сумма и memo с кодом донора. Код выведен из ключа голоса, созданного в браузере; сервер ключа не видит.» |
| 0:35–0:55 | Donor wallet: scan, fields prefilled, send; show txid. Cut marker "≈ 1 block later". Page: "Payment received", own row highlighted | "In the wallet everything is prefilled: a shielded payment from the donor's own wallet. One block later the watch-only wallet decrypts it with the viewing key, and the page shows it, without the donor." | «В кошельке всё подставлено: закрытый платёж из своего кошелька. Через блок кошелёк «только просмотр» расшифровывает его ключом просмотра, страница показывает платёж без донора.» |
| 0:55–1:25 | P1 → "Vote" → paste vote key → weight shown → "Yes" → vote QR with memo `VOTE\|P1\|CODE\|yes\|level.key` → pay from wallet. Cut. Yes bar grows | "Now the donor votes on the fund's proposal. The vote is a 0.0001 ZEC shielded payment; its weight is what this code gave before the deadline. Each vote reveals a one-time key, so a copied vote is ignored." | «Теперь донор голосует за предложение фонда. Голос — закрытый платёж 0.0001 ZEC, вес — сколько этот код пожертвовал до дедлайна. Каждый голос раскрывает одноразовый ключ, копию голоса не засчитают.» |
| 1:25–1:50 | Deadline passed: P1 "Approved". Fund wallet sends to the supplier with memo `AQ1\|slug\|OUT\|P1\|receipt 12, dog food`. Cut. Page: spend row with P1 tag; P1 card shows "Payments" | "The fund spends from its own wallet; the spending key is not on our server. The memo names proposal P1, so the page links the spend to the decision, and would flag it if it was not approved or too large." | «Фонд тратит из своего кошелька, ключа траты на сервере нет. Memo называет P1, страница связывает расход с решением и пометит его, если он не одобрен или больше суммы.» |
| 1:50–2:25 | Copy viewing key and birthday from the dark block → second viewer: same donation, vote and spend with memos and amounts. Terminal: `python -m core.governance proposals.json` against that viewer → `P1 [approved]` with the same weights | "You don't have to trust our page. The viewing key is public; in a separate wallet it shows the same donation, the same vote, the same spend. The tally recomputes from those rows alone and matches." | «Нашей странице верить не нужно. Ключ просмотра публичный: в отдельном кошельке видно тот же платёж, тот же голос, тот же расход. Итог голосования пересчитывается только из этих строк и совпадает.» |
| 2:25–2:40 | Failure case: replay the revealed vote (send the same memo again) → listed as "reused key, ignored"; or type a wrong donor code → "not found". Terminal: `pytest -q` green | "A copied vote does not count, and a wrong code finds nothing. Underpayment, foreign memos and reorgs are covered by tests that run offline." | «Скопированный голос не засчитывается, неверный код ничего не находит. Недоплата, чужие memo и реорганизации покрыты тестами, которые идут без сети.» |
| 2:40–3:00 | Text card: what the network enforces vs what you trust; 3 limits | "Limits: testnet only; a published viewing key is permanent, so the fund uses a dedicated account; receipts are the fund's own words, and the vote is a public mandate, not a multisig. Donors stay private, the books stay open." | «Ограничения: только testnet; опубликованный ключ просмотра вечен, поэтому у фонда отдельный счёт; чеки — слова фонда, а голосование — публичный мандат, не мультиподпись. Доноры скрыты, книги открыты.» |

## Shot checklist

Before recording:
- [ ] Close every window with `.env`, tokens, seed phrases, private keys, wallet backup screens.
- [ ] Wallet "show seed" / "export spending key" screens never opened during recording.
- [ ] The donor's vote key shown on screen belongs to a throwaway testnet donation only.
- [ ] No personal phone numbers, e-mails, Telegram usernames or chat lists visible.
- [ ] Browser: no bookmarks bar, no other tabs, no notifications (Do Not Disturb on).
- [ ] Terminal: no environment dumps, no `cat .env`; font size large enough to read.
- [ ] Only the **viewing key** (public by design) and testnet addresses may appear.
- [ ] Testnet label visible in the wallet at least once.

During recording:
- [ ] Show a real txid of the donation, the vote and the spend.
- [ ] Show the memo in both directions (incoming donor code and vote, outgoing receipt with `P1`).
- [ ] The second viewer is visibly a different program or data directory.
- [ ] Say aloud where waiting was cut.
- [ ] Total length ≤ 3:00.

After recording:
- [ ] Watch the whole video once only for leaked secrets or personal data.
- [ ] Put the video link and the txids into README (Status and section 8).
