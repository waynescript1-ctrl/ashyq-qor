# Privacy · Құпиялық · Конфиденциальность

[Қазақша](#қазақша) · [Русский](#русский) · [English](#english)

The same facts in three languages. Each claim points to the code that makes it true; if the
code and this page disagree, the code wins and this page has a bug.
Per actor (public, donor, auditor, operator, Overpay, light server), what is not protected, and the
test behind each claim: [docs/THREAT_MODEL.md](docs/THREAT_MODEL.md#who-sees-what).

---

## Қазақша

### Төлем «көпшілікте» қаншалықты жасырылады

Донор тек жазбадағы 8 таңбалы кодпен көрінеді. Донор аз болса, уақыты мен сомасы арқылы төлемді адамға байлауға болады. Төлем панелі ашық кітаптан (`core/crowd.py`) шамамен есептейді: соңғы 30 күндегі әртүрлі донор кодтарының саны және сомасы ±20 % ішіндегі басқа төлемдер. Басқа деректер қолданылмайды. 3 және одан көп ұқсас төлем болса, «араласады» делінеді, әйтпесе «көзге түсуі мүмкін» делінеді. Бұл төлемді анонимді етпейді: бақылаушы уақытты, сыртқы мәліметті де біле алады. Жаңа донор кодын бір басумен алуға болады.

### Не қайда сақталады

| Қайда | Не | Кім көреді | Қанша уақыт |
|---|---|---|---|
| Zcash блокчейні (жабық төлем) | Сома, memo: `AQ1\|жинақ\|донор коды\|мәтін`, дауыс memo-лары, уақыт (блок биіктігі) | Тек қордың қарау кілті бар адам, ал кілт әдейі жарияланған, яғни **кез келген адам**. Жіберушінің мекенжайы, аты, әмияны көрінбейді | **Мәңгі.** Блокчейннен ештеңе өшірілмейді, сондықтан memo мәтініне атыңызды, телефоныңызды жазбаңыз |
| Қор серверінің SQLite базасы (`data/`) | Тізбектен оқылған жолдар (жоғарыдағыдай); төлем сұраулары: донор коды, жинақ, сома, memo, уақыт | Сервер операторы | Оператор `data/` өшіргенше. Төленбеген төлем сұрауы 90 күннен кейін өзі өшеді (төленгені қалады: сұралған сома мен келген соманы салыстыру үшін). Тізбектегі жолдарды кез келген адам қарау кілтімен қайта құра алады |
| Сервер | IP мекенжайлары | Қолданба сақтамайды: access log өшірулі (`api/__main__.py`), лимит үшін IP тек жадта (`api/ratelimit.py`). Сұрау өңделіп жатқанда оператор оларды көре алады; алдындағы reverse proxy-дің өз журналы болуы мүмкін, оны оператор өшіруі керек | Соңғы сұраудан кейін шамамен бір минут |
| Браузеріңіз | Тіл және ашық/қараңғы түс (`localStorage`). Құпия дауыс кілті браузерде жасалады, серверге тек одан шыққан донор коды жіберіледі | Тек сіз | Тілді браузер деректерімен бірге өшіресіз; кілтті сіз өзіңіз сақтайсыз, бетте сақталмайды |
| Telegram-бот (SQLite `data/bot.sqlite`) | Чат тілі; «чат ↔ донор коды», «қабылданды» хабары жіберілгенше (ең көбі 7 күн); «чат ↔ жинақ» дауыс беру туралы еске салуды сұрасаңыз; `/follow` берсеңіз «чат ↔ жинақ», `/mycode` берсеңіз «чат ↔ донор коды», жіберілген хабарлама белгілері және сағатына жіберу уақыты (аты, телефоны жоқ) | Бот операторы. Хабарламаларды Telegram өзі де көреді | `/forget` бәрін бірден өшіреді; ботты бұғаттасаңыз да |

Бот seed-фразаны, жұмсау кілтін, жеке қарау кілтін немесе бот токенін көрсе, хабарламаны
өшіреді, ешқайда жазбайды, журналға тек түрін жазады (`bot/guard.py`).

### Облыс белгісі (міндетті емес)

Төлем формасында облысты таңдауға болады. Сонда memo мәтінінің басына `[kz:ALA]` сияқты белгі жазылады, оны да қарау кілті бар кез келген адам көреді: белгі түсім тізімінде сол төлемнің жанында тұрады. Басты беттегі картада облыс одан кемінде 3 түрлі донор коды көмектескенде ғана жанады (`core/regions.py`). Бұл шек төлемді жасырын етпейді: аз адам тұратын облыс пен уақыт бір донорды көрсетіп қоюы мүмкін. Белгілегіңіз келмесе, «Көрсетпеймін» таңдаңыз.

### Кім нені біледі

- **Кез келген адам** (қарау кілтімен): әр түсім мен шығынның сомасы, memo, донор коды, дауыстар.
  Кімнің төлегенін білмейді.
- **Қор операторы**: жоғарыдағының бәрі және қай донор коды қай уақытта сұралғаны. Атыңызды,
  телефоныңызды, әмиян мекенжайыңызды білмейді.
- **Бот операторы**: жоғарыдағыға қоса, қай Telegram чаты қай кодты күтіп тұрғанын (7 күнге дейін).

### Қалай өшіруге болады

- Бот: `/unfollow` бақылаулар мен `/mycode` кодтарын, жіберілген хабарлама белгілерін өшіреді (`/unfollow <жинақ>` біреуін ғана); `/forget` бәрін. Тек еске салу: жинақ → «Ұсыныстар» → «Еске салуды тоқтату».
- Браузер: сайт деректерін тазалаңыз.
- Сервер: оператор `data/` бумасын өшіреді (қайта синхрондағанда тізбектен қайта толады, бірақ
  төлем сұрауларының тарихы қайтпайды).
- Блокчейн: өшіру мүмкін емес. Сондықтан ашық мәтінге жеке дерек жазбаңыз.

---

## Русский

### Насколько платёж «в толпе»

Донор виден только 8-значным кодом в подписи. Когда доноров мало, время и сумма могут связать платёж с человеком. Панель оплаты прикидывает по открытой книге (`core/crowd.py`): сколько разных кодов донора было за последние 30 дней и сколько чужих платежей лежит в пределах ±20 % от вашей суммы. Ничего сверх того, что страница и так показывает. Три похожих платежа и больше: «затеряется», иначе: «может выделяться». Это не делает платёж анонимным: наблюдатель может знать время и другие обстоятельства. Новый код донора берётся в один клик.

### Что где хранится

| Где | Что | Кто видит | Сколько |
|---|---|---|---|
| Блокчейн Zcash (закрытый платёж) | Сумма, memo: `AQ1\|сбор\|код донора\|текст`, memo голосов, время (высота блока) | Только тот, у кого ключ просмотра фонда, а он нарочно опубликован, то есть **кто угодно**. Адрес отправителя, имя и кошелёк не видны | **Навсегда.** Из блокчейна ничего не удаляется, поэтому не пишите в memo имя и телефон |
| SQLite сервера фонда (`data/`) | Строки, прочитанные из цепочки (как выше); запросы на оплату: код донора, сбор, сумма, memo, время | Оператор сервера | Пока оператор не удалит `data/`. Неоплаченный запрос на оплату удаляется сам через 90 дней (оплаченный остаётся: по нему сверяют запрошенную и полученную сумму). Строки цепочки любой восстановит ключом просмотра |
| Сервер | IP-адреса | Приложение их не хранит: access log выключен (`api/__main__.py`), для лимитов IP только в памяти (`api/ratelimit.py`). Пока запрос обрабатывается, оператор может его видеть; у reverse proxy перед сервером свой журнал, его оператор должен выключить | Около минуты после последнего запроса |
| Ваш браузер | Язык и светлая/тёмная тема (`localStorage`). Секретный ключ голоса создаётся в браузере, на сервер уходит только выведенный из него код донора | Только вы | Язык стирается с данными сайта; ключ храните вы, страница его не сохраняет |
| Telegram-бот (SQLite `data/bot.sqlite`) | Язык чата; «чат ↔ код донора», пока не придёт сообщение «получено» (не дольше 7 дней); «чат ↔ сбор», если вы попросили напоминать о голосовании; после `/follow` «чат ↔ сбор», после `/mycode` «чат ↔ код донора», отметки о доставленных уведомлениях и время отправки (для лимита в час), без имени и телефона | Оператор бота. Сообщения видит и сам Telegram | `/forget` удаляет всё сразу; блокировка бота тоже |

Если в чат прислать seed-фразу, ключ трат, свой ключ просмотра или токен бота, бот удалит
сообщение, нигде его не сохранит и запишет в журнал только вид секрета (`bot/guard.py`).

### Отметка области (по желанию)

В форме оплаты можно выбрать область. Тогда в начало текста memo попадает метка вроде `[kz:ALA]`, и её тоже видит любой с ключом просмотра: она стоит рядом с этим платежом в списке поступлений. На карте на главной область загорается, только когда из неё помогли хотя бы 3 разных кода донора (`core/regions.py`). Этот порог не делает платёж анонимным: малонаселённая область вместе со временем может указать на одного донора. Если не хотите отмечать, выберите «Не указывать».

### Кто что знает

- **Кто угодно** (с ключом просмотра): сумму и memo каждого поступления и расхода, коды
  доноров, голоса. Кто именно платил, не знает.
- **Оператор фонда**: всё выше и когда был запрошен какой код донора. Не знает вашего имени,
  телефона и адреса кошелька.
- **Оператор бота**: вдобавок к этому, какой чат Telegram ждёт какой код (до 7 дней).

### Как удалить

- Бот: `/unfollow` удаляет подписки, коды из `/mycode` и отметки о доставленном (`/unfollow <сбор>` только один сбор); `/forget` удаляет всё. Только напоминания: сбор → «Предложения» → «Не напоминать».
- Браузер: очистите данные сайта.
- Сервер: оператор удаляет папку `data/` (при новой синхронизации строки цепочки вернутся,
  история запросов на оплату нет).
- Блокчейн: удалить нельзя. Поэтому личных данных в открытый текст не пишите.

---

## English

### How well a gift blends in

A donor shows up only as the 8-character code in the memo. With few donors, timing and amount can tie a gift to a person. The payment panel makes a rough guess from the public ledger (`core/crowd.py`): how many distinct donor codes gave in the last 30 days, and how many gifts of other donors lie within +-20 % of your amount. Only confirmed donations are counted, nothing beyond what the page already lists. Three or more similar gifts reads "blends in", fewer reads "may stand out". It does not make a gift anonymous: an observer may know the time or other circumstances, and one extra gift changes the count. A new donor code takes one tap.

### What is stored where

| Where | What | Who sees it | How long |
|---|---|---|---|
| Zcash chain (shielded payment) | Amount, memo `AQ1\|campaign\|donor code\|text`, vote memos, time (block height) | Only holders of the fund's viewing key, which is published on purpose, so **anyone**. The sender's address, name and wallet are not visible | **Forever.** Nothing is ever removed from a chain, so do not write your name or phone into a memo |
| The fund server's SQLite (`data/`) | Rows read from the chain (as above); payment requests: donor code, campaign, amount, memo, time | The server operator | Until the operator deletes `data/`. An unpaid payment request is deleted by itself after 90 days (a paid one stays: it is used to compare the amount asked with the amount received). The chain rows can be rebuilt by anyone with the viewing key |
| The server | IP addresses | The app keeps none: the access log is off (`api/__main__.py`); rate limits keep IPs in memory only (`api/ratelimit.py`). The operator can see them while a request is served, and a reverse proxy in front has its own log, which the operator has to turn off | About a minute after the last request |
| Your browser | Language and light/dark theme (`localStorage`). The secret vote key is made in the browser; the server only gets the donor code derived from it | Only you | The language goes with the site data; you keep the key, the page does not store it |
| Telegram bot (SQLite `data/bot.sqlite`) | Chat language; `chat ↔ donor code` until the "received" message is sent (at most 7 days); `chat ↔ campaign` if you asked for vote reminders; after `/follow` `chat ↔ campaign`, after `/mycode` `chat ↔ donor code`, marks of notifications already delivered and their send times (for the hourly cap), no name or phone | The bot operator. Telegram itself also sees the messages | `/forget` deletes it all at once; so does blocking the bot |

If someone sends a seed phrase, spending key, their own viewing key or a bot token to the bot,
it deletes the message, stores it nowhere and logs only the kind of secret (`bot/guard.py`).

### Region tag (optional)

The payment form lets you pick a region. Then a tag such as `[kz:ALA]` goes at the start of the memo text, and anyone with the viewing key sees it too: it stands next to that payment in the list of donations. The map on the home page lights a region only once 3 or more distinct donor codes gave from it (`core/regions.py`). That threshold does not make a gift anonymous: a sparsely populated region plus timing can still point to one donor. To leave it out, keep "Don't say".

### Who knows what

- **Anyone** (with the viewing key): the amount and memo of every donation and spend, donor
  codes, votes. Not who paid.
- **The fund operator**: all of the above, and when each donor code was requested. Not your
  name, phone or wallet address.
- **The bot operator**: in addition, which Telegram chat waits for which code (up to 7 days).

### How to delete

- Bot: `/unfollow` deletes your follows, the `/mycode` codes and the delivery marks (`/unfollow <campaign>` only one); `/forget` deletes it all. Reminders only: campaign → "Proposals" → "Stop reminders".
- Browser: clear the site data.
- Server: the operator deletes the `data/` folder (a fresh sync brings the chain rows back, not
  the history of payment requests).
- Chain: cannot be deleted. So keep personal data out of any free text.
