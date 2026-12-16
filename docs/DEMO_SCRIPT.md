# Demo script (screen recording, max 3:00)

Screen + voice only. One continuous scenario on **testnet**: request → pay → appears → spend → donor finds own code → independent check → failure case → limits. Waiting for block confirmation is cut; the cut is said aloud.

Preparation: a campaign already exists; the fund wallet already holds a few TAZ; one spend transaction may be pre-sent if block time is long (say so on screen).

| Time | On screen | Narration (EN) | Озвучка (RU) |
|---|---|---|---|
| 0:00–0:15 | Title line: "Ashyq Qor: public books, private donors". Campaign page with raised / spent / balance | "Charity collections lose trust because nobody sees the spending. And a bank transfer shows the donor's name. Ashyq Qor makes the fund public and the donor private, on Zcash." | «Сборам не доверяют: расходов не видно. А перевод на карту показывает имя донора. Ашық қор делает фонд открытым, а донора скрытым — на Zcash.» |
| 0:15–0:35 | Telegram bot: open campaign, tap "Donate", enter amount. Bot replies with QR, donor code, and address / amount / memo as text | "The bot creates a ZIP-321 payment link: fund address, amount, and a memo with a random donor code. No name, no account." | «Бот делает ссылку на оплату по ZIP-321: адрес фонда, сумма и memo со случайным кодом донора. Ни имени, ни аккаунта.» |
| 0:35–0:55 | Donor wallet (testnet): scan / paste link; amount and memo prefilled; send. Show txid | "In the wallet everything is prefilled. This is a shielded testnet transaction from the donor's own wallet. Our server never touches the donor's keys." | «В кошельке всё подставлено. Это закрытая транзакция в testnet из кошелька донора. Сервер ключей донора не видит.» |
| 0:55–1:15 | Cut marker "≈ N min later, mined". Bot message "Donation received". Page: new row in "Incoming" with amount and donor code; totals updated | "After the block is mined, the watch-only wallet decrypts the note with the fund's viewing key. The bot confirms, and the page shows the donation to everyone, without the donor." | «После блока кошелёк «только просмотр» расшифровывает перевод ключом просмотра. Бот подтверждает, страница показывает пожертвование всем, без донора.» |
| 1:15–1:40 | Fund wallet: spend to a recipient with memo `AQ1\|slug\|OUT\|receipt 12, dog food`. Page: row in "Spent", balance decreased | "The fund spends from its own wallet; the spending key is not on our server. The receipt memo is public, so the balance is raised minus spent, row by row." | «Фонд тратит из своего кошелька, ключа траты на сервере нет. Memo-чек публичен: остаток — это собрано минус потрачено, построчно.» |
| 1:40–1:55 | Page: type donor code in search → own row highlighted. Type a wrong code → "not found" | "The donor checks their own donation by code. A wrong code finds nothing." | «Донор находит свой платёж по коду. Неверный код ничего не находит.» |
| 1:55–2:20 | Copy published viewing key (show fingerprint) → import into an independent wallet/tool → same transactions listed | "You don't have to trust our page. The viewing key is published; import it anywhere and you get the same list from the chain." | «Нашей странице верить не нужно. Ключ просмотра опубликован: импортируйте его где угодно и получите тот же список из блокчейна.» |
| 2:20–2:40 | Failure handling: stop the chain source (or show health endpoint with stale `last_sync`) → page shows "sync delayed", no crash; restart → catches up, no duplicate rows. Terminal: `pytest -q` green | "If the node is down, the page says so instead of showing wrong numbers, and re-sync never duplicates a transaction. Tests run on a mock chain without network." | «Если узел недоступен, страница так и пишет, а не врёт цифрами, и повторная синхронизация не дублирует операции. Тесты идут на тестовой цепочке без сети.» |
| 2:40–3:00 | Text card: Zcash used (shielded, memos, viewing key, ZIP-321) + 3 limits | "Limits: testnet only; the viewing key is permanent and shows all the fund's transactions; spend receipts are the fund's own words. Donors stay private, the books stay open." | «Ограничения: только testnet; ключ просмотра выдаётся навсегда и показывает все операции фонда; чеки расходов — слова самого фонда. Доноры скрыты, книги открыты.» |

TODO: replace the failure step with whatever failure case is actually implemented (wrong amount, empty memo, foreign memo, node down).

## Shot checklist

Before recording:
- [ ] Close every window with `.env`, tokens, seed phrases, private keys, wallet backup screens.
- [ ] Wallet "show seed" / "export spending key" screens never opened during recording.
- [ ] Bot token not visible (BotFather chat closed, terminal history cleared).
- [ ] No personal phone numbers, e-mails, Telegram usernames or chat lists visible; use a clean Telegram account or crop.
- [ ] Browser: no bookmarks bar, no other tabs, no notifications (Do Not Disturb on).
- [ ] Terminal: no environment dumps, no `cat .env`; font size large enough to read.
- [ ] Only the **viewing key** (public by design) and testnet addresses may appear.
- [ ] Testnet label visible in the wallet at least once.

During recording:
- [ ] Show a real txid of the donation and of the spend.
- [ ] Show the memo in both directions (incoming donor code, outgoing receipt).
- [ ] Say aloud where waiting was cut.
- [ ] Total length ≤ 3:00.

After recording:
- [ ] Watch the whole video once only for leaked secrets or personal data.
- [ ] Put the video link and txids into README section 8.
