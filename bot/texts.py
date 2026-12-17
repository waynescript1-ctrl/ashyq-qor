"""All user-facing copy. HTML parse mode; values are escaped by the caller."""

from __future__ import annotations

LANGS = ("kk", "ru", "en")
DEFAULT_LANG = "en"

CHOOSE_LANG = "Тілді таңдаңыз · Выберите язык · Choose language"
LANG_BUTTONS = {"kk": "Қазақша", "ru": "Русский", "en": "English"}

T: dict[str, dict[str, str]] = {
    "menu": {
        "kk": "<b>Ашық қор</b> — барлық кіріс пен шығыс бәріне көрінетін, ал донорлардың аты "
        "ешкімге көрінбейтін қор.\nНе істейміз?",
        "ru": "<b>Ашық қор</b> — фонд, где все приходы и расходы видны каждому, "
        "а имена доноров не видны никому.\nЧто делаем?",
        "en": "<b>Ashyq Qor</b> is a fund where every incoming and outgoing payment is public, "
        "and no donor's name is.\nWhat would you like to do?",
    },
    "btn_campaigns": {"kk": "Жинақтар", "ru": "Сборы", "en": "Campaigns"},
    "btn_check": {"kk": "Төлемімді тексеру", "ru": "Проверить мой платёж", "en": "Check my donation"},
    "btn_verify": {"kk": "Қорды өзім тексерем", "ru": "Проверить фонд самому", "en": "Verify the fund"},
    "btn_about": {"kk": "Жоба туралы", "ru": "О проекте", "en": "About"},
    "btn_lang": {"kk": "Тіл", "ru": "Язык", "en": "Language"},
    "btn_back": {"kk": "Артқа", "ru": "Назад", "en": "Back"},
    "btn_menu": {"kk": "Мәзір", "ru": "Меню", "en": "Menu"},
    "btn_donate": {"kk": "Көмектесу", "ru": "Помочь", "en": "Donate"},
    "btn_custom": {"kk": "Басқа сома", "ru": "Другая сумма", "en": "Other amount"},
    "campaigns_title": {"kk": "Ашық жинақтар:", "ru": "Открытые сборы:", "en": "Open campaigns:"},
    "no_campaigns": {
        "kk": "Әзірге ашық жинақ жоқ.",
        "ru": "Открытых сборов пока нет.",
        "en": "No open campaigns yet.",
    },
    "not_found": {
        "kk": "Мұндай жинақ табылмады.",
        "ru": "Такой сбор не найден.",
        "en": "Campaign not found.",
    },
    "card": {
        "kk": "<b>{title}</b>\n\nЖиналды: {raised} ZEC\nЖұмсалды: {spent} ZEC\n"
        "Қалдық: {balance} ZEC\nМақсат: {goal} ZEC ({pct}%)",
        "ru": "<b>{title}</b>\n\nСобрано: {raised} ZEC\nПотрачено: {spent} ZEC\n"
        "Остаток: {balance} ZEC\nЦель: {goal} ZEC ({pct}%)",
        "en": "<b>{title}</b>\n\nRaised: {raised} ZEC\nSpent: {spent} ZEC\n"
        "Balance: {balance} ZEC\nGoal: {goal} ZEC ({pct}%)",
    },
    "page_link": {
        "kk": "Барлық операция: {url}",
        "ru": "Все операции: {url}",
        "en": "All transactions: {url}",
    },
    "choose_amount": {
        "kk": "«{title}» жинағына қанша жібересіз? Желі: testnet.",
        "ru": "Сколько отправить на «{title}»? Сеть: testnet.",
        "en": "How much to send to “{title}”? Network: testnet.",
    },
    "ask_amount": {
        "kk": "Соманы ZEC-пен жазыңыз, мысалы 0.25",
        "ru": "Напишите сумму в ZEC, например 0.25",
        "en": "Type the amount in ZEC, for example 0.25",
    },
    "bad_amount": {
        "kk": "Соманы түсінбедім. Нөлден үлкен сан керек, үтірден кейін 8 таңбадан аспасын. Мысалы 0.25",
        "ru": "Не понял сумму. Нужно число больше нуля, не больше 8 знаков после точки. Например 0.25",
        "en": "I couldn't read that. Use a number above zero with at most 8 decimals, like 0.25",
    },
    "qr_caption": {
        "kk": "QR-ды Zcash әмиянында сканерлеңіз (мысалы, Zingo). Сома мен memo өзі толады.",
        "ru": "Отсканируйте QR в кошельке Zcash (например, Zingo). Сумма и memo подставятся сами.",
        "en": "Scan the QR in a Zcash wallet (Zingo, for example). Amount and memo fill in by themselves.",
    },
    "request": {
        "kk": "Әмиянға арналған сілтеме:\n<code>{uri}</code>\n\n"
        "Немесе қолмен:\nМекенжай: <code>{address}</code>\nСома: <code>{amount}</code> ZEC\n"
        "Memo: <code>{memo}</code>\n\n"
        "Сіздің кодыңыз: <b>{code}</b>\n"
        "Оны сақтап қойыңыз. Осы код арқылы төлеміңізді қор бетінен немесе осы жерден табасыз. "
        "Код кездейсоқ және сізбен байланыспайды: не атыңызбен, не әмиян мекенжайыңызбен.\n\n"
        "Төлем түскенде осында жазамын. Ол үшін бот тек бір байланысты сақтайды: "
        "осы чат ↔ код. Өшіру: /forget",
        "ru": "Ссылка для кошелька:\n<code>{uri}</code>\n\n"
        "Или вручную:\nАдрес: <code>{address}</code>\nСумма: <code>{amount}</code> ZEC\n"
        "Memo: <code>{memo}</code>\n\n"
        "Ваш код: <b>{code}</b>\n"
        "Сохраните его. По коду вы найдёте свой платёж на странице фонда или здесь. "
        "Код случайный и ни с чем вашим не связан: ни с именем, ни с адресом кошелька.\n\n"
        "Когда платёж дойдёт, я напишу сюда. Для этого бот хранит одну связь: "
        "этот чат ↔ код. Удалить: /forget",
        "en": "Wallet link:\n<code>{uri}</code>\n\n"
        "Or by hand:\nAddress: <code>{address}</code>\nAmount: <code>{amount}</code> ZEC\n"
        "Memo: <code>{memo}</code>\n\n"
        "Your code: <b>{code}</b>\n"
        "Save it. With this code you can find your payment on the fund page or here. "
        "It is random and not linked to you: not to your name, not to your wallet address.\n\n"
        "I'll message you here when the payment arrives. For that the bot keeps one link: "
        "this chat ↔ code. Delete it: /forget",
    },
    "check_ask": {
        "kk": "Донор кодын жіберіңіз (8 таңба).",
        "ru": "Пришлите код донора (8 символов).",
        "en": "Send your donor code (8 characters).",
    },
    "check_bad": {
        "kk": "Код — латын әріптері мен цифрлардан тұратын 8 таңба, мысалы 7K3QX9MD.",
        "ru": "Код — это 8 символов, латиница и цифры, например 7K3QX9MD.",
        "en": "A code is 8 letters and digits, like 7K3QX9MD.",
    },
    "status_none": {
        "kk": "<b>{code}</b> коды бар төлем әзірге көрінбейді. Әдетте ол жібергеннен кейін "
        "бірнеше минутта шығады.",
        "ru": "Платёж с кодом <b>{code}</b> пока не виден. Обычно он появляется "
        "через несколько минут после отправки.",
        "en": "No payment with code <b>{code}</b> yet. It usually shows up a few minutes after sending.",
    },
    "status_pending": {
        "kk": "<b>{code}</b> төлемі желіде көрінді, растауды күтіп тұр. Сома: {amount} ZEC.",
        "ru": "Платёж <b>{code}</b> виден в сети и ждёт подтверждения. Сумма: {amount} ZEC.",
        "en": "Payment <b>{code}</b> is on the network, waiting for confirmation. Amount: {amount} ZEC.",
    },
    "status_confirmed": {
        "kk": "<b>{code}</b> төлемі расталды{block}. Сома: {amount} ZEC. Рақмет!",
        "ru": "Платёж <b>{code}</b> подтверждён{block}. Сумма: {amount} ZEC. Спасибо!",
        "en": "Payment <b>{code}</b> is confirmed{block}. Amount: {amount} ZEC. Thank you!",
    },
    "block": {"kk": ", блок {h}", "ru": ", блок {h}", "en": " in block {h}"},
    "notify_seen": {
        "kk": "<b>{code}</b> коды бойынша төлем келді: {amount} ZEC. Желінің растауын күтеміз.",
        "ru": "Пришёл платёж по коду <b>{code}</b>: {amount} ZEC. Ждём подтверждения сети.",
        "en": "Payment for code <b>{code}</b> arrived: {amount} ZEC. Waiting for the network to confirm.",
    },
    "notify_confirmed": {
        "kk": "<b>{code}</b> коды бойынша төлем расталды: {amount} ZEC. Рақмет!\n"
        "Чат пен кодтың байланысы өшірілді, код іздеуде бұрынғыдай жұмыс істейді.",
        "ru": "Платёж по коду <b>{code}</b> подтверждён: {amount} ZEC. Спасибо!\n"
        "Связь чата с кодом удалена, сам код по-прежнему работает в поиске.",
        "en": "Payment for code <b>{code}</b> is confirmed: {amount} ZEC. Thank you!\n"
        "The chat ↔ code link is deleted; the code still works for lookups.",
    },
    "forget_done": {
        "kk": "Дайын. Бұл чат туралы бәрі өшірілді, кодпен және еске салумен байланыстар: {n}. "
        "Енді хабарлама келмейді, ал кодтарыңыз іздеуде жұмыс істей береді.",
        "ru": "Готово. Всё об этом чате удалено, связей с кодами и напоминаний: {n}. "
        "Уведомлений больше не будет, а коды по-прежнему работают в поиске.",
        "en": "Done. Everything about this chat is deleted, code links and reminders removed: {n}. "
        "No more notifications; your codes still work for lookups.",
    },
    "forget_none": {
        "kk": "Бұл чат туралы ештеңе сақталмаған.",
        "ru": "Об этом чате ничего не хранится.",
        "en": "Nothing is stored about this chat.",
    },
    "verify_pick": {
        "kk": "Қай жинақты тексереміз?",
        "ru": "Какой сбор проверяем?",
        "en": "Which campaign do you want to verify?",
    },
    "verify": {
        "kk": "«{title}» жинағының қарау кілті (UFVK):\n<code>{key}</code>\n\n"
        "Бізге сенбей-ақ тексеруге болады:\n"
        "1. Кілтті «тек қарау» режимін қолдайтын әмиянға импорттаңыз (zcash-devtool, Zingo).\n"
        "2. Testnet синхрондалғанша күтіңіз.\n"
        "3. Memo бар кірістер мен шығыстарды қор бетімен салыстырыңыз.\n\n"
        "Бұл кілт тек операцияларды көрсетеді, онымен ақша жұмсау мүмкін емес. "
        "Кілт тарихты біржола ашады — қор мұны әдейі таңдады.",
        "ru": "Ключ просмотра сбора «{title}» (UFVK):\n<code>{key}</code>\n\n"
        "Проверить можно без доверия к нам:\n"
        "1. Импортируйте ключ в кошелёк с режимом «только просмотр» (zcash-devtool, Zingo).\n"
        "2. Дождитесь синхронизации testnet.\n"
        "3. Сравните приходы и расходы с memo со страницей фонда.\n\n"
        "Ключ только показывает операции, потратить по нему ничего нельзя. "
        "История открывается навсегда — фонд выбрал это сознательно.",
        "en": "Viewing key for “{title}” (UFVK):\n<code>{key}</code>\n\n"
        "You don't have to trust us:\n"
        "1. Import the key into a wallet with view-only mode (zcash-devtool, Zingo).\n"
        "2. Let it sync on testnet.\n"
        "3. Compare incoming and outgoing payments and their memos with the fund page.\n\n"
        "The key can only show transactions, it cannot spend. "
        "It opens the history for good; the fund chose that on purpose.",
    },
    "no_key": {
        "kk": "«{title}» жинағының қарау кілті әзірге жарияланбаған.",
        "ru": "Ключ просмотра для «{title}» ещё не опубликован.",
        "en": "The viewing key for “{title}” isn't published yet.",
    },
    "about": {
        "kk": "<b>Ашық қор</b> — Zcash-тағы ашық қайырымдылық қоры.\n\n"
        "Донорлар жабық (shielded) төлейді, memo-да тек кездейсоқ код болады. "
        "Қор қарау кілтін жариялайды, сондықтан кез келген адам барлық кіріс пен шығысты көре алады. "
        "Серверде ақша жұмсайтын кілт жоқ.\n\n"
        "Бот сақтайтыны: чаттың тілі және хабарлама жіберу үшін чат пен кодтың байланысы. "
        "Төлем расталған соң байланыс өзі өшеді, /forget бәрін бірден өшіреді.",
        "ru": "<b>Ашық қор</b> — открытый благотворительный фонд на Zcash.\n\n"
        "Доноры платят закрыто (shielded), в memo только случайный код. "
        "Фонд публикует ключ просмотра, поэтому любой видит все приходы и расходы. "
        "Ключа, которым можно тратить, на сервере нет.\n\n"
        "Бот хранит: язык чата и связь чата с кодом, чтобы написать о платеже. "
        "После подтверждения связь удаляется сама, /forget удаляет всё сразу.",
        "en": "<b>Ashyq Qor</b> is an open charity fund on Zcash.\n\n"
        "Donors pay shielded; the memo carries only a random code. "
        "The fund publishes its viewing key, so anyone can see every incoming and outgoing payment. "
        "The server has no key that can spend.\n\n"
        "The bot keeps: this chat's language, and a chat ↔ code link to tell you about your payment. "
        "The link is deleted after confirmation; /forget deletes everything at once.",
    },
    "btn_proposals": {"kk": "Ұсыныстар", "ru": "Предложения", "en": "Proposals"},
    "btn_yes": {"kk": "Иә", "ru": "Да", "en": "Yes"},
    "btn_no": {"kk": "Жоқ", "ru": "Нет", "en": "No"},
    "vote_key_issued": {
        "kk": "Дауыс беру кілті: <code>{key}</code>\n"
        "Оны құпия сақтаңыз. Код бәріне көрінеді, ал кілт тек сізде: қор шығындары туралы "
        "ұсыныстарға дауыс беру үшін керек. Бот бұл кілтті сақтамайды.",
        "ru": "Ключ для голосования: <code>{key}</code>\n"
        "Держите его в секрете. Код виден всем, а ключ есть только у вас: он нужен, чтобы голосовать "
        "по предложениям о расходах фонда. Бот этот ключ не хранит.",
        "en": "Vote key: <code>{key}</code>\n"
        "Keep it secret. The code is public, the key is only yours: you need it to vote on the "
        "fund's spending proposals. The bot does not keep this key.",
    },
    "web_donate": {
        "kk": "Төлем сілтемесі мен дауыс беру кілті қордың бетінде, сіздің браузеріңізде жасалады: "
        "кілт ботқа да, серверге де жіберілмейді.\n"
        "Төлегеннен кейін донор кодын осында /check арқылы жіберіңіз, төлем түскенін айтамын.",
        "ru": "Ссылка на оплату и ключ для голосования создаются на странице фонда, в вашем браузере: "
        "ключ не уходит ни боту, ни серверу.\n"
        "После оплаты пришлите сюда код донора через /check, и я скажу, когда платёж придёт.",
        "en": "The payment link and your vote key are made on the fund's page, in your browser: "
        "the key never reaches the bot or the server.\n"
        "After paying, send your donor code here with /check and I will tell you when it arrives.",
    },
    "web_vote": {
        "kk": "Дауыс беру кілті тек сіздің браузеріңізде қолданылады: бот оны ешқашан көрмейді. "
        "Ұсынысты бетте ашып, кілтті сонда енгізіңіз.",
        "ru": "Ключ для голосования используется только в вашем браузере: бот его никогда не видит. "
        "Откройте предложение на странице и введите ключ там.",
        "en": "Your vote key is only used in your browser: the bot never sees it. "
        "Open the proposal on the page and enter the key there.",
    },
    "btn_open_donate": {"kk": "Бетте төлеу", "ru": "Оплатить на странице", "en": "Donate on the page"},
    "btn_vote_page": {"kk": "P{pid}: бетте дауыс беру", "ru": "P{pid}: голосовать на странице",
                      "en": "P{pid}: vote on the page"},
    "proposals_title": {
        "kk": "<b>Ақшаны қалай жұмсауды донорлар шешеді.</b> Дауыстың салмағы — сіздің кодыңызбен "
        "осы жинаққа түскен сома. Нәтижені қарау кілті бар кез келген адам қайта есептей алады.",
        "ru": "<b>Как тратить деньги, решают доноры.</b> Вес голоса — сумма, пришедшая на этот сбор "
        "с вашим кодом. Итог может пересчитать любой, у кого есть ключ просмотра.",
        "en": "<b>Donors decide how the money is spent.</b> A vote weighs as much as you gave to this "
        "campaign with your code. Anyone with the viewing key can recompute the result.",
    },
    "no_proposals": {
        "kk": "Бұл жинақта әзірге ұсыныс жоқ.",
        "ru": "По этому сбору пока нет предложений.",
        "en": "No proposals for this campaign yet.",
    },
    "prop_line": {
        "kk": "Сома: {amount} ZEC, алушы: {to}",
        "ru": "Сумма: {amount} ZEC, получатель: {to}",
        "en": "Amount: {amount} ZEC, recipient: {to}",
    },
    "prop_open": {
        "kk": "Дауыс беру {h} блокқа дейін, {n} блок қалды",
        "ru": "Голосование до блока {h}, осталось блоков: {n}",
        "en": "Voting until block {h}, {n} blocks left",
    },
    "prop_closed": {
        "kk": "Дауыс беру {h} блокта аяқталды",
        "ru": "Голосование закончилось на блоке {h}",
        "en": "Voting ended at block {h}",
    },
    "prop_tally": {
        "kk": "иә {yes} ZEC ({yn}) / жоқ {no} ZEC ({nn})",
        "ru": "да {yes} ZEC ({yn}) / нет {no} ZEC ({nn})",
        "en": "yes {yes} ZEC ({yn}) / no {no} ZEC ({nn})",
    },
    "prop_spent": {
        "kk": "Осы ұсыныс бойынша жұмсалды: {amount} ZEC",
        "ru": "Потрачено по этому предложению: {amount} ZEC",
        "en": "Spent under this proposal: {amount} ZEC",
    },
    "st_open": {"kk": "Ашық", "ru": "Открыто", "en": "Open"},
    "st_approved": {"kk": "Мақұлданды", "ru": "Одобрено", "en": "Approved"},
    "st_rejected": {"kk": "Қабылданбады", "ru": "Отклонено", "en": "Rejected"},
    "st_no_votes": {"kk": "Ешкім дауыс бермеді", "ru": "Никто не проголосовал", "en": "Nobody voted"},
    "st_no_quorum": {"kk": "Кворум жиналмады", "ru": "Нет кворума", "en": "No quorum"},
    "st_not_anchored": {"kk": "Мәтіні блокчейнде бекітілмеген", "ru": "Текст не закреплён в блокчейне",
                        "en": "Text not anchored on chain"},
    "slow_down": {
        "kk": "Хабарлама тым көп. Бірнеше секунд күтіңіз.",
        "ru": "Слишком много сообщений. Подождите несколько секунд.",
        "en": "Too many messages. Please slow down for a few seconds.",
    },
    "vote_ask_key": {
        "kk": "P{pid} ұсынысы, сіздің жауабыңыз: {choice}.\nДауыс беру кілтін жіберіңіз (16 таңба, "
        "төлем кезінде берілген). Бот одан келесі бір реттік кілтті шығарады да, хабарламаңызды өшіреді. "
        "Кілт сақталмайды.",
        "ru": "Предложение P{pid}, ваш ответ: {choice}.\nПришлите ключ для голосования (16 символов, "
        "его выдали при оплате). Бот выведет из него следующий одноразовый ключ и удалит ваше сообщение. "
        "Ключ не сохраняется.",
        "en": "Proposal P{pid}, your answer: {choice}.\nSend your vote key (16 characters, you got it "
        "with your payment link). The bot derives the next one-time key from it and deletes your "
        "message. The key is not stored.",
    },
    "vote_request": {
        "kk": "P{pid} бойынша дауысыңыз: <b>{choice}</b>, салмағы {weight} ZEC (код {code}).\n"
        "Дауыс — қорға жіберілетін шағын төлем, ол да қордың кірісіне қосылады.\n\n"
        "Әмиянға арналған сілтеме:\n<code>{uri}</code>\n\n"
        "Немесе қолмен:\nМекенжай: <code>{address}</code>\nСома: <code>{amount}</code> ZEC\n"
        "Memo: <code>{memo}</code>\n\n"
        "Блокқа түскенде дауыс есептеледі. Ойыңыз өзгерсе, мерзім біткенше қайта дауыс беріңіз: "
        "соңғы дауыс есептеледі.",
        "ru": "Ваш голос по P{pid}: <b>{choice}</b>, вес {weight} ZEC (код {code}).\n"
        "Голос — это маленький платёж в фонд, он тоже входит в поступления фонда.\n\n"
        "Ссылка для кошелька:\n<code>{uri}</code>\n\n"
        "Или вручную:\nАдрес: <code>{address}</code>\nСумма: <code>{amount}</code> ZEC\n"
        "Memo: <code>{memo}</code>\n\n"
        "Голос засчитается, когда попадёт в блок. Передумаете — проголосуйте снова до срока: "
        "считается последний голос.",
        "en": "Your vote on P{pid}: <b>{choice}</b>, weight {weight} ZEC (code {code}).\n"
        "A vote is a tiny payment to the fund; it is counted as income of the fund too.\n\n"
        "Wallet link:\n<code>{uri}</code>\n\n"
        "Or by hand:\nAddress: <code>{address}</code>\nAmount: <code>{amount}</code> ZEC\n"
        "Memo: <code>{memo}</code>\n\n"
        "It counts once it is mined. Changed your mind? Vote again before the deadline: "
        "the last vote counts.",
    },
    "vote_err_voting_closed": {
        "kk": "Бұл ұсыныс бойынша дауыс беру аяқталды.",
        "ru": "Голосование по этому предложению закончилось.",
        "en": "Voting on this proposal has ended.",
    },
    "vote_err_stale_level": {
        "kk": "Бұл кілт бұрын қолданылған. Бірнеше минуттан кейін қайталаңыз.",
        "ru": "Этот ключ уже использован. Попробуйте ещё раз через несколько минут.",
        "en": "This key was already used. Try again in a few minutes.",
    },
    "vote_err_no_weight": {
        "kk": "Бұл кілттің кодымен осы жинаққа расталған аударым жоқ, сондықтан дауыс салмағы нөлге тең.",
        "ru": "С кодом этого ключа нет подтверждённых переводов на этот сбор, поэтому вес голоса нулевой.",
        "en": "No confirmed donation to this campaign carries this key's code, so the vote would weigh nothing.",
    },
    "vote_err_bad_key": {
        "kk": "Кілтті түсінбедім. Ол 16 таңба: латын әріптері мен цифрлар, мысалы 0123-4567-89AB-CDEF.",
        "ru": "Не понял ключ. Это 16 символов, латиница и цифры, например 0123-4567-89AB-CDEF.",
        "en": "I couldn't read that key. It is 16 letters and digits, like 0123-4567-89AB-CDEF.",
    },
    "vote_err_vote_keys_used_up": {
        "kk": "Бұл кілттің барлық дауысы қолданылып болды.",
        "ru": "Все голоса этого ключа уже использованы.",
        "en": "All votes of this key are used up.",
    },
    "vote_err_proposal_not_found": {
        "kk": "Мұндай ұсыныс табылмады.",
        "ru": "Такое предложение не найдено.",
        "en": "Proposal not found.",
    },
    "vote_err_other": {
        "kk": "Қор бұл дауысты қабылдамады.",
        "ru": "Фонд не принял этот голос.",
        "en": "The fund did not accept this vote.",
    },
    "birthday": {
        "kk": "Кілттің туған күні (birthday): {h} блок. Әмиян осы биіктіктен сканерлесін, "
        "әйтпесе ештеңе көрсетпейді. zecd: <code>zecd init --ufvk=... --birthday={h}</code>",
        "ru": "Birthday ключа: блок {h}. Кошелёк должен сканировать с этой высоты, "
        "иначе ничего не покажет. zecd: <code>zecd init --ufvk=... --birthday={h}</code>",
        "en": "Key birthday: block {h}. Scan from this height or the wallet will show nothing. "
        "zecd: <code>zecd init --ufvk=... --birthday={h}</code>",
    },
    "secret_spending": {
        "kk": "<b>Тоқтаңыз: бұл құпия сөз тізбегіне (seed) немесе ақша жұмсайтын кілтке ұқсайды.</b>\n"
        "Оны ешкімге жібермеңіз, бізге де. Бот оны сақтаған жоқ және журналға жазған жоқ.\n"
        "Бұл кілтті көрген адам әмияндағы ақшаны жұмсай алады: жаңа әмиян ашып, қаражатты соған аударыңыз.\n"
        "Дауыс беру үшін тек төлем кезінде берілген 16 таңбалы дауыс кілті керек.",
        "ru": "<b>Стоп: это похоже на сид-фразу или ключ, которым можно тратить деньги.</b>\n"
        "Никому его не отправляйте, нам тоже. Бот его не сохранил и не записал в журнал.\n"
        "Тот, кто видел этот ключ, может потратить деньги кошелька: создайте новый кошелёк и переведите средства туда.\n"
        "Для голосования нужен только 16-значный ключ голосования, который выдали при оплате.",
        "en": "<b>Stop: this looks like a seed phrase or a key that can spend money.</b>\n"
        "Never send it to anyone, us included. The bot did not store it or write it to any log.\n"
        "Whoever saw it can spend the wallet's money: create a new wallet and move the funds there.\n"
        "To vote you only need the 16-character vote key you got with your payment link.",
    },
    "secret_viewing": {
        "kk": "<b>Бұл қарау кілтіне (viewing key) ұқсайды.</b> Онымен ақша жұмсау мүмкін емес, бірақ ол "
        "әмиянның бүкіл тарихын ашады: сомалар, memo, мекенжайлар. Егер бұл өз әмияныңыздың кілті болса, "
        "оны жарияламаңыз; көрген адам осы шоттың болашақ төлемдерін де көреді, сондықтан қаражатты жаңа "
        "шотқа аударған дұрыс. Бот оны сақтаған жоқ.",
        "ru": "<b>Это похоже на ключ просмотра (viewing key).</b> Тратить по нему нельзя, но он открывает "
        "всю историю кошелька: суммы, memo, адреса. Если это ключ вашего кошелька, не публикуйте его; тот, "
        "кто его видел, увидит и будущие платежи этого счёта, поэтому лучше перевести средства на новый счёт. "
        "Бот его не сохранил.",
        "en": "<b>This looks like a viewing key.</b> It cannot spend, but it opens the wallet's whole history: "
        "amounts, memos, addresses. If it is your own wallet's key, do not share it; whoever saw it also sees "
        "this account's future payments, so it is better to move the funds to a new account. "
        "The bot did not store it.",
    },
    "secret_token": {
        "kk": "<b>Бұл Telegram-бот токеніне ұқсайды.</b> Ол ботқа толық қолжетімділік береді: "
        "@BotFather-да /revoke арқылы оны бірден ауыстырыңыз. Бот оны сақтаған жоқ.",
        "ru": "<b>Это похоже на токен Telegram-бота.</b> Он даёт полный доступ к боту: сразу замените его "
        "в @BotFather командой /revoke. Бот его не сохранил.",
        "en": "<b>This looks like a Telegram bot token.</b> It gives full control of that bot: replace it "
        "right away with /revoke in @BotFather. The bot did not store it.",
    },
    "secret_deleted": {
        "kk": "Хабарламаңызды чаттан өшірдім.",
        "ru": "Ваше сообщение я удалил из чата.",
        "en": "I deleted your message from the chat.",
    },
    "secret_not_deleted": {
        "kk": "Хабарламаны өшіре алмадым: оны өзіңіз өшіріңіз.",
        "ru": "Удалить сообщение не получилось: удалите его сами.",
        "en": "I could not delete the message: please delete it yourself.",
    },
    "btn_remind_on": {"kk": "Дауыс беру аяқталар алдында еске салу", "ru": "Напомнить перед концом голосования",
                      "en": "Remind me before voting closes"},
    "btn_remind_off": {"kk": "Еске салуды тоқтату", "ru": "Не напоминать", "en": "Stop reminders"},
    "remind_on": {
        "kk": "Жарайды: осы жинақтың әр ұсынысы бойынша дауыс беру аяқталуына шамамен бір күн және бір сағат "
        "қалғанда, сосын нәтиже шыққанда жазамын. Бот тек «осы чат ↔ жинақ» байланысын сақтайды, кодыңызды емес. "
        "Өшіру: осы батырма немесе /forget",
        "ru": "Хорошо: по каждому предложению этого сбора напишу примерно за сутки и за час до конца голосования, "
        "а потом пришлю итог. Бот хранит только связь «этот чат ↔ сбор», не ваш код. "
        "Отключить: эта же кнопка или /forget",
        "en": "Done: for every proposal of this campaign I will write about a day and an hour before voting "
        "closes, then send the result. The bot keeps only “this chat ↔ campaign”, not your code. "
        "Turn off: the same button or /forget",
    },
    "remind_off": {
        "kk": "Еске салу тоқтатылды, бұл жинақ туралы жазба өшірілді.",
        "ru": "Напоминания отключены, запись об этом сборе удалена.",
        "en": "Reminders are off; the record for this campaign is deleted.",
    },
    "remind_list": {
        "kk": "Еске салу қосулы жинақтар:",
        "ru": "Напоминания включены для сборов:",
        "en": "Reminders are on for:",
    },
    "remind_none": {
        "kk": "Еске салу қосылмаған. Жинақ → «Ұсыныстар» → «Дауыс беру аяқталар алдында еске салу».",
        "ru": "Напоминаний нет. Сбор → «Предложения» → «Напомнить перед концом голосования».",
        "en": "No reminders. Campaign → “Proposals” → “Remind me before voting closes”.",
    },
    "rem_open": {
        "kk": "Еске салу: <b>P{pid}. {title}</b> бойынша дауыс беру шамамен {hours} сағаттан кейін, "
        "{h} блокта аяқталады ({n} блок қалды; бір блок ~75 секунд, бұл болжам). "
        "Дауыс беру: жинақ → «Ұсыныстар».",
        "ru": "Напоминание: голосование по <b>P{pid}. {title}</b> закончится примерно через {hours} ч, "
        "на блоке {h} (осталось блоков: {n}; блок ~75 секунд, это оценка). "
        "Проголосовать: сбор → «Предложения».",
        "en": "Reminder: voting on <b>P{pid}. {title}</b> closes in about {hours} h, at block {h} "
        "({n} blocks left; a block is ~75 seconds, so this is an estimate). "
        "To vote: campaign → “Proposals”.",
    },
    "rem_closed": {
        "kk": "<b>P{pid}. {title}</b> бойынша дауыс беру аяқталды: {status}. иә {yes} ZEC / жоқ {no} ZEC. "
        "Нәтижені қарау кілті бар кез келген адам қайта есептей алады.",
        "ru": "Голосование по <b>P{pid}. {title}</b> закончилось: {status}. да {yes} ZEC / нет {no} ZEC. "
        "Итог может пересчитать любой, у кого есть ключ просмотра.",
        "en": "Voting on <b>P{pid}. {title}</b> has closed: {status}. yes {yes} ZEC / no {no} ZEC. "
        "Anyone with the viewing key can recompute the result.",
    },
    "error": {
        "kk": "Қазір деректерді ала алмадым. Бір минуттан кейін қайталап көріңіз.",
        "ru": "Не удалось получить данные. Попробуйте через минуту.",
        "en": "Couldn't reach the fund data. Please try again in a minute.",
    },
}


def t(_name: str, _lang: str, /, **kw: object) -> str:
    entry, lang = T[_name], _lang
    text = entry.get(lang) or entry[DEFAULT_LANG]
    return text.format(**kw) if kw else text


def pick_lang(code: str | None) -> str:
    """Telegram language_code -> one of ours."""
    if not code:
        return DEFAULT_LANG
    code = code.lower()[:2]
    return code if code in LANGS else DEFAULT_LANG
