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
        "kk": "Дайын. Бұл чат туралы бәрі өшірілді, кодпен байланыстар: {n}. "
        "Енді хабарлама келмейді, ал кодтарыңыз іздеуде жұмыс істей береді.",
        "ru": "Готово. Всё об этом чате удалено, связей с кодами: {n}. "
        "Уведомлений больше не будет, а коды по-прежнему работают в поиске.",
        "en": "Done. Everything about this chat is deleted, code links removed: {n}. "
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
