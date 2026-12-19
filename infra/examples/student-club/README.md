# Robotics club

An open fund made with `python -m tools newfund` (Ashyq Qor, docs/ADOPT.md). Slug `robotics-club`, network **testnet** (TAZ, test coins with no value), preset **club**: a club: members pay dues and vote on each spend (weight = dues paid), quorum 50%.

## Қалай қайырымдылық жасауға болады (kk)

Қордың бетін немесе ботын ашып, «Robotics club» таңдаңыз да, QR-ды кез келген қорғалған Zcash әмиянынан төлеңіз. Memo-да жаңа донор коды болады, мысалы `AQ1|robotics-club|7KQ2M9XD|`. Беттегі кодты және құпия дауыс кілтін сақтаңыз: код төлеміңізді ашық кітаптан табады, кілтпен дауыс бересіз.

### Қалай дауыс беруге болады

Қор ұсыныс жариялағанда, оның картасын ашып, дауыс кілтін енгізіп, дауыс QR-ын төлеңіз (0.0001 монета). Салмағыңыз — кодыңыздың осы жиынға мерзімге дейін берген сомасы. Мерзімге дейін дауысты өзгертуге болады, соңғысы саналады. Дауыстар донор кодымен бірге бәріне көрінеді, олар құпия емес.

### Кітапты қалай тексеруге болады

Қор қарау кілтін жариялайды. Оны өз әмияныңызға (тек қарау) импорттасаңыз, әр қайырымдылық пен әр шығынды memo-сымен көресіз; немесе төмендегі тексеру командасын іске қосыңыз. Бұл кілтпен ақша жұмсауға болмайды.

## Как пожертвовать (ru)

Откройте страницу или бота фонда, выберите «Robotics club» и оплатите QR из любого кошелька Zcash с защищёнными адресами. В memo будет новый код донора, например `AQ1|robotics-club|7KQ2M9XD|`. Сохраните код и секретный ключ голосования со страницы: по коду вы найдёте свой платёж в открытых книгах, ключом голосуете.

### Как голосовать

Когда фонд публикует предложение, откройте его карточку, введите ключ голосования и оплатите QR голоса (0.0001 монеты). Ваш вес — сколько ваш код дал этому сбору до дедлайна. Голос можно менять до дедлайна, считается последний. Голоса видны всем вместе с кодом донора, они не тайные.

### Как проверить книги

Фонд публикует ключ просмотра. Импортируйте его в свой кошелёк (только просмотр), и вы увидите каждое пожертвование и каждую трату с memo; или запустите команду проверки ниже. Тратить этим ключом нельзя.

## How to give (en)

Open the fund's page or bot, choose "Robotics club" and pay the QR from any shielded Zcash wallet. The memo carries a fresh donor code, for example `AQ1|robotics-club|7KQ2M9XD|`. Keep the code and the secret vote key the page shows: the code finds your gift in the public books, the key lets you vote.

### How to vote

When the fund publishes a proposal, open its card on the page, type your vote key and pay the vote QR (0.0001 of a coin). Your weight is what your code gave to this campaign before the deadline. You can change your vote until the deadline; the last one counts. Votes are public with their donor code, not secret.

### How to check the books

The fund publishes its viewing key. Import it into your own wallet (watch-only) and you see every donation and every spend with its memo; or run the audit command below. Nobody can spend with this key.

## For the fund's keeper

1. Make the wallet on your own machine and publish only its viewing key: `VIEWING_KEY.md`.
2. Point the app at this folder's `fund.json` (`FUND_FILE`); `address: auto` gives the campaign a fresh address of the watch-only wallet. Run setup: `infra/README.md`.
3. Every payment out carries a receipt memo, for example `AQ1|robotics-club|OUT|invoice 12, what was bought`. Write no names of private people there.

## Rules of this preset

- Voting time: 72 hours, turned into a deadline block height when you publish a draft: `python infra/live.py propose --draft 1 --hours 72`. The draft's text is pinned on chain by its SHA-256, so a later edit shows as `anchor_mismatch`.
- Quorum: 50% of the eligible weight must vote (`quorum_bps: 5000`), otherwise the result is `no_quorum`.
- Weight is money: what a donor code gave to this campaign before the deadline.
- Pay only after the result is final (deadline + 10 blocks), with the proposal in the memo: `AQ1|robotics-club|OUT|P1|invoice 12`. An early, unapproved or too large payment is flagged in public.
- `disclosure_kk/ru/en`: write any tie between the people deciding and the recipient; empty shows as "none declared". It is part of the pinned text.
- Not in this preset (not built): a separate review period before voting, a veto by key holders, secret ballots. One spending key signs; a payment against the vote is flagged, not blocked.

## Check it yourself

From a clone of the Ashyq Qor repository, with this folder next to it. The audit starts a throwaway watch-only wallet from the published key; it needs a light server, not the fund's server.

```bash
python -m core.audit verify --ufvk fund.ufvk.txt --birthday $(cat fund.birthday.txt) --fund fund.json
python -m tools export robotics-club --format zip --ufvk fund.ufvk.txt --birthday $(cat fund.birthday.txt) --fund fund.json
```

## Limits (honest)

- Amounts, memos and timing are public to everyone with the viewing key; donor addresses are not.
- In a small fund the amount and the time of a gift can point to the person who gave it.
- Votes are pseudonymous and weighted by money; one person with several codes counts as several voters.
- Testnet: the coins have no value. Move to mainnet with a new wallet, never the testnet seed.
