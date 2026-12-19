# Paws of Almaty

An open fund made with `python -m tools newfund` (Ashyq Qor, docs/ADOPT.md). Slug `paws-almaty`, network **testnet** (TAZ, test coins with no value), preset **simple**: a simple open fund: donations in, receipts out, no voting.

## Қалай қайырымдылық жасауға болады (kk)

Қордың бетін немесе ботын ашып, «Алматы мысықтары» таңдаңыз да, QR-ды кез келген қорғалған Zcash әмиянынан төлеңіз. Memo-да жаңа донор коды болады, мысалы `AQ1|paws-almaty|7KQ2M9XD|`. Беттегі кодты және құпия дауыс кілтін сақтаңыз: код төлеміңізді ашық кітаптан табады, кілтпен дауыс бересіз.

### Кітапты қалай тексеруге болады

Қор қарау кілтін жариялайды. Оны өз әмияныңызға (тек қарау) импорттасаңыз, әр қайырымдылық пен әр шығынды memo-сымен көресіз; немесе төмендегі тексеру командасын іске қосыңыз. Бұл кілтпен ақша жұмсауға болмайды.

## Как пожертвовать (ru)

Откройте страницу или бота фонда, выберите «Кошки Алматы» и оплатите QR из любого кошелька Zcash с защищёнными адресами. В memo будет новый код донора, например `AQ1|paws-almaty|7KQ2M9XD|`. Сохраните код и секретный ключ голосования со страницы: по коду вы найдёте свой платёж в открытых книгах, ключом голосуете.

### Как проверить книги

Фонд публикует ключ просмотра. Импортируйте его в свой кошелёк (только просмотр), и вы увидите каждое пожертвование и каждую трату с memo; или запустите команду проверки ниже. Тратить этим ключом нельзя.

## How to give (en)

Open the fund's page or bot, choose "Paws of Almaty" and pay the QR from any shielded Zcash wallet. The memo carries a fresh donor code, for example `AQ1|paws-almaty|7KQ2M9XD|`. Keep the code and the secret vote key the page shows: the code finds your gift in the public books, the key lets you vote.

### How to check the books

The fund publishes its viewing key. Import it into your own wallet (watch-only) and you see every donation and every spend with its memo; or run the audit command below. Nobody can spend with this key.

## For the fund's keeper

1. Make the wallet on your own machine and publish only its viewing key: `VIEWING_KEY.md`.
2. Point the app at this folder's `fund.json` (`FUND_FILE`); `address: auto` gives the campaign a fresh address of the watch-only wallet. Run setup: `infra/README.md`.
3. Every payment out carries a receipt memo, for example `AQ1|paws-almaty|OUT|invoice 12, what was bought`. Write no names of private people there.

## Check it yourself

From a clone of the Ashyq Qor repository, with this folder next to it. The audit starts a throwaway watch-only wallet from the published key; it needs a light server, not the fund's server.

```bash
python -m core.audit verify --ufvk fund.ufvk.txt --birthday $(cat fund.birthday.txt) --fund fund.json
python -m tools export paws-almaty --format zip --ufvk fund.ufvk.txt --birthday $(cat fund.birthday.txt) --fund fund.json
```

## Limits (honest)

- Amounts, memos and timing are public to everyone with the viewing key; donor addresses are not.
- In a small fund the amount and the time of a gift can point to the person who gave it.
- Votes are pseudonymous and weighted by money; one person with several codes counts as several voters.
- Testnet: the coins have no value. Move to mainnet with a new wallet, never the testnet seed.
