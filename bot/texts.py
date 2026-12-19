"""All user-facing copy. HTML parse mode; values are escaped by the caller."""

from __future__ import annotations

LANGS = ("kk", "ru", "en")
DEFAULT_LANG = "en"

CHOOSE_LANG = "Тілді таңдаңыз · Выберите язык · Choose language"
LANG_BUTTONS = {"kk": "Қазақша", "ru": "Русский", "en": "English"}

T: dict[str, dict[str, str]] = {
    "menu": {
        "kk": "Сәлем! <b>Ашық қор</b> — жақсы іске ақша жинаймыз. Ақшаның қайда кеткенін бәрі көреді, "
        "ал сіздің атыңыз ешқайда жазылмайды.\nНе істейміз?",
        "ru": "Здравствуйте! <b>Ашық қор</b> — сборы на добрые дела. Куда ушли деньги, видно всем, "
        "а ваше имя нигде не записывается.\nЧто делаем?",
        "en": "Hi! <b>Ashyq Qor</b> raises money for good causes. Everyone can see where the money goes, "
        "and your name is never recorded.\nWhat would you like to do?",
    },
    "fallback": {
        "kk": "Түсінбей қалдым. Төмендегі батырманы таңдаңыз.",
        "ru": "Не понял вас. Выберите кнопку ниже.",
        "en": "Sorry, I didn't get that. Pick a button below.",
    },
    "btn_again": {"kk": "Қайта тексеру", "ru": "Проверить ещё раз", "en": "Check again"},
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
        "kk": "Әмиянды ашып (Zingo немесе Zodl), «Жіберу» басыңыз да, осы QR-ды сканерлеңіз. Сома мен жазба өзі толады.",
        "ru": "Откройте кошелёк (Zingo или Zodl), нажмите «Отправить» и отсканируйте этот QR. Сумма и подпись подставятся сами.",
        "en": "Open your wallet (Zingo or Zodl), tap Send and scan this QR. The amount and the note fill in by themselves.",
    },
    "request": {
        "kk": "Сіздің кодыңыз: <b>{code}</b>\n"
        "Оны сақтап қойыңыз: осы кодпен аударымыңызды табасыз. Код сіздің атыңызбен де, әмияныңызбен де байланыспайды.\n\n"
        "Төлем әдетте 1–2 минутта түседі, түскенде осында жазамын.\n\n"
        "QR сканерленбесе, әмиянға арналған сілтеме:\n<code>{uri}</code>\n\n"
        "Немесе қолмен:\nМекенжай: <code>{address}</code>\nСома: <code>{amount}</code> ZEC\n"
        "Memo: <code>{memo}</code>\n\n"
        "Есте сақтаңыз: сома мен memo блокчейнде мәңгі қалады, оларды ешкім өшіре алмайды. Memo-ға атыңызды, телефоныңызды жазбаңыз.\n\n"
        "Хабар беру үшін бот тек «осы чат ↔ код» байланысын сақтайды. Өшіру: /forget",
        "ru": "Ваш код: <b>{code}</b>\n"
        "Сохраните его: по коду вы найдёте свой перевод. Код не связан ни с вашим именем, ни с кошельком.\n\n"
        "Платёж обычно приходит за 1–2 минуты, я напишу сюда, когда он дойдёт.\n\n"
        "Если QR не сканируется, ссылка для кошелька:\n<code>{uri}</code>\n\n"
        "Или вручную:\nАдрес: <code>{address}</code>\nСумма: <code>{amount}</code> ZEC\n"
        "Memo: <code>{memo}</code>\n\n"
        "Важно: сумма и memo остаются в блокчейне навсегда, удалить их не сможет никто. Не пишите в memo имя или телефон.\n\n"
        "Чтобы написать вам, бот хранит только связь «этот чат ↔ код». Удалить: /forget",
        "en": "Your code: <b>{code}</b>\n"
        "Save it: you find your donation with it. The code is not linked to your name or your wallet.\n\n"
        "Payments usually arrive in 1–2 minutes; I'll message you here when it does.\n\n"
        "If the QR doesn't scan, the wallet link:\n<code>{uri}</code>\n\n"
        "Or by hand:\nAddress: <code>{address}</code>\nAmount: <code>{amount}</code> ZEC\n"
        "Memo: <code>{memo}</code>\n\n"
        "Note: the amount and memo stay on the blockchain forever; nobody can delete them. Don't put your name or phone in a memo.\n\n"
        "To message you, the bot keeps only “this chat ↔ code”. Delete it: /forget",
    },
    "check_ask": {
        "kk": "Донор кодын жіберіңіз: төлем кезінде берілген 8 таңба.",
        "ru": "Пришлите код донора: 8 знаков, которые вы получили при оплате.",
        "en": "Send your donor code: the 8 characters you got when paying.",
    },
    "check_bad": {
        "kk": "Код — латын әріптері мен цифрлардан тұратын 8 таңба, мысалы 7K3QX9MD.",
        "ru": "Код — это 8 символов, латиница и цифры, например 7K3QX9MD.",
        "en": "A code is 8 letters and digits, like 7K3QX9MD.",
    },
    "status_none": {
        "kk": "<b>{code}</b> коды бар төлем әзірге көрінбейді. Әдетте ол жібергеннен кейін "
        "1–2 минутта шығады. Кодты да тексеріңіз.",
        "ru": "Платёж с кодом <b>{code}</b> пока не виден. Обычно он появляется "
        "через 1–2 минуты после отправки. Проверьте и сам код.",
        "en": "No payment with code <b>{code}</b> yet. It usually shows up 1–2 minutes after sending. "
        "Please also check the code.",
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
    "explain_usage": {
        "kk": "Жинақ есебін қарапайым тілмен: /explain &lt;жинақ&gt;. Жинақтар: {slugs}",
        "ru": "Отчёт сбора простыми словами: /explain &lt;сбор&gt;. Сборы: {slugs}",
        "en": "A campaign's audit in plain words: /explain &lt;campaign&gt;. Campaigns: {slugs}",
    },
    "ask_usage": {
        "kk": "Zcash пен қор туралы сұрақ қойыңыз: /ask &lt;сұрақ&gt;. Мысалы: /ask көру кілті деген не? Жауап алдын ала тексерілген базадан, дереккөзімен беріледі; білмесе, білмейтінін айтады.",
        "ru": "Задайте вопрос про Zcash и фонд: /ask &lt;вопрос&gt;. Например: /ask что такое ключ просмотра? Ответ берётся из заранее проверенной базы, с источником; если ответа нет, помощник так и скажет.",
        "en": "Ask about Zcash and the fund: /ask &lt;question&gt;. For example: /ask what is a viewing key? The answer comes from a pre-checked base, with its source; if there is none, the helper says so.",
    },
    "ask_sources": {"kk": "Дереккөз", "ru": "Источники", "en": "Sources"},
    "ask_note": {  # the same words as the web page (web/i18n.js ask_note, ask_conf)
        "kk": "Жауап қайдан: дайын тексерілген мәтін, ол жаңадан жазылмайды. Сәйкестік {p}%",
        "ru": "Ответ взят из готового проверенного текста, а не сочинён заново. Совпадение {p}%",
        "en": "The answer is a stored, checked text, not newly written. Match {p}%",
    },
    "ask_similar": {"kk": "Жақын сұрақтар", "ru": "Похожие вопросы", "en": "Similar questions"},
    "verify_pick": {
        "kk": "Қай жинақты тексереміз?",
        "ru": "Какой сбор проверяем?",
        "en": "Which campaign do you want to verify?",
    },
    "verify": {
        "kk": "«{title}» жинағының тексеру кілті:\n<code>{key}</code>\n\n"
        "Бізге сенбей-ақ тексеріңіз:\n"
        "1. Кілтті көшіріңіз.\n"
        "2. Zingo немесе Zodl әмиянында оны «тек қарау» әмияны ретінде қосыңыз.\n"
        "3. Әмияндағы сомаларды қор бетімен салыстырыңыз: бәрі сәйкес келуі керек.\n\n"
        "Бұл кілтпен тек көруге болады, ақша жұмсау мүмкін емес. "
        "Техникалық атауы — қарау кілті (viewing key, UFVK).",
        "ru": "Ключ для проверки сбора «{title}»:\n<code>{key}</code>\n\n"
        "Проверьте без доверия к нам:\n"
        "1. Скопируйте ключ.\n"
        "2. В кошельке Zingo или Zodl добавьте его как кошелёк «только просмотр».\n"
        "3. Сравните суммы в кошельке со страницей фонда: всё должно совпасть.\n\n"
        "По этому ключу можно только смотреть, потратить ничего нельзя. "
        "Технически это ключ просмотра (viewing key, UFVK).",
        "en": "Audit key for “{title}”:\n<code>{key}</code>\n\n"
        "Check it without trusting us:\n"
        "1. Copy the key.\n"
        "2. In Zingo or Zodl, add it as a view-only wallet.\n"
        "3. Compare the amounts in the wallet with the fund page: everything should match.\n\n"
        "This key can only look, it cannot spend. "
        "Technically it is a viewing key (UFVK).",
    },
    "no_key": {
        "kk": "«{title}» жинағының тексеру кілті әзірге жарияланбаған.",
        "ru": "Ключ для проверки «{title}» ещё не опубликован.",
        "en": "The audit key for “{title}” isn't published yet.",
    },
    "about": {
        "kk": "<b>Ашық қор</b> — Zcash-тағы ашық қайырымдылық қоры.\n\n"
        "Донорлар жабық (shielded) төлейді, memo-да тек кездейсоқ код болады. "
        "Қор тексеру кілтін жариялайды, сондықтан кез келген адам барлық кіріс пен шығысты көре алады. "
        "Серверде ақша жұмсайтын кілт жоқ.\n\n"
        "Бот сақтайтыны: чаттың тілі және хабарлама жіберу үшін чат пен кодтың байланысы. "
        "Төлем расталған соң байланыс өзі өшеді, /forget бәрін бірден өшіреді.",
        "ru": "<b>Ашық қор</b> — открытый благотворительный фонд на Zcash.\n\n"
        "Доноры платят закрыто (shielded), в memo только случайный код. "
        "Фонд публикует ключ для проверки, поэтому любой видит все приходы и расходы. "
        "Ключа, которым можно тратить, на сервере нет.\n\n"
        "Бот хранит: язык чата и связь чата с кодом, чтобы написать о платеже. "
        "После подтверждения связь удаляется сама, /forget удаляет всё сразу.",
        "en": "<b>Ashyq Qor</b> is an open charity fund on Zcash.\n\n"
        "Donors pay shielded; the memo carries only a random code. "
        "The fund publishes its audit key, so anyone can see every incoming and outgoing payment. "
        "The server has no key that can spend.\n\n"
        "The bot keeps: this chat's language, and a chat ↔ code link to tell you about your payment. "
        "The link is deleted after confirmation; /forget deletes everything at once.",
    },
    "btn_proposals": {"kk": "Ұсыныстар", "ru": "Предложения", "en": "Proposals"},
    "btn_yes": {"kk": "Иә", "ru": "Да", "en": "Yes"},
    "btn_no": {"kk": "Жоқ", "ru": "Нет", "en": "No"},
    "btn_abstain": {"kk": "Қалыс", "ru": "Воздерживаюсь", "en": "Abstain"},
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
        "kk": "Төлем бетте жасалады: батырманы басыңыз. Дауыс беру кілті сіздің браузеріңізде жасалады, "
        "ол ботқа да, серверге де жіберілмейді.\n"
        "Есте сақтаңыз: сома мен memo блокчейнде мәңгі қалады, оларды ешкім өшіре алмайды. Memo-ға атыңызды, телефоныңызды жазбаңыз.\n"
        "Төлегеннен кейін «Төлемімді тексеру» батырмасын басып, кодты жіберіңіз.",
        "ru": "Оплата делается на странице: нажмите кнопку ниже. Ключ голоса создаётся в вашем браузере, "
        "ключ не уходит ни боту, ни серверу.\n"
        "Важно: сумма и memo остаются в блокчейне навсегда, удалить их не сможет никто. Не пишите в memo имя или телефон.\n"
        "После оплаты нажмите «Проверить мой платёж» и пришлите код.",
        "en": "You pay on the page: tap the button below. Your vote key is made in your browser; "
        "the key never reaches the bot or the server.\n"
        "Note: the amount and memo stay on the blockchain forever; nobody can delete them. Don't put your name or phone in a memo.\n"
        "After paying, tap “Check my donation” and send your code.",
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
        "осы жинаққа түскен сома. Нәтижені тексеру кілті бар кез келген адам қайта есептей алады.",
        "ru": "<b>Как тратить деньги, решают доноры.</b> Вес голоса — сумма, пришедшая на этот сбор "
        "с вашим кодом. Итог может пересчитать любой, у кого есть ключ для проверки.",
        "en": "<b>Donors decide how the money is spent.</b> A vote weighs as much as you gave to this "
        "campaign with your code. Anyone with the audit key can recompute the result.",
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
    "prop_abstain": {
        "kk": "қалыс {v} ZEC ({n}): көпшілікке қосылмайды",
        "ru": "воздержались {v} ZEC ({n}): в большинство не входит",
        "en": "abstain {v} ZEC ({n}): never part of the majority",
    },
    "prop_conflicts": {
        "kk": "Мүдделер қақтығысы жарияланған кодтар: {c}; олардың дауыстары {how}",
        "ru": "Кодов с объявленным конфликтом интересов: {c}; их голоса {how}",
        "en": "Codes with a declared conflict of interest: {c}; their votes {how}",
    },
    "prop_conflicts_out": {"kk": "есептелмейді", "ru": "не учитываются", "en": "do not count"},
    "prop_conflicts_in": {"kk": "есептеледі, бөлек көрсетіледі", "ru": "учитываются, показаны отдельно",
                          "en": "count and are shown apart"},
    "prop_delegated": {
        "kk": "Сенім білдірілгендер арқылы берілген салмақ: {v} ZEC",
        "ru": "Вес, переданный через доверенных: {v} ZEC",
        "en": "Weight handed over through delegates: {v} ZEC",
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
    "vote_err_abstain_off": {
        "kk": "Бұл жинақта «қалыс» есептелмейді. «Иә» не «жоқ» таңдаңыз.",
        "ru": "В этом сборе «воздерживаюсь» не учитывается. Выберите «да» или «нет».",
        "en": "This campaign does not count abstain votes. Choose yes or no.",
    },
    "vote_err_other": {
        "kk": "Қор бұл дауысты қабылдамады.",
        "ru": "Фонд не принял этот голос.",
        "en": "The fund did not accept this vote.",
    },
    "birthday": {
        "kk": "Бастапқы блок: <b>{h}</b>. Кілтті қосқанда әмиян осыны сұрайды; онсыз ештеңе таппауы мүмкін.\n"
        "Мамандарға: <code>zecd init --ufvk=... --birthday={h}</code>",
        "ru": "Начальный блок: <b>{h}</b>. Кошелёк спросит его при добавлении ключа; без него может ничего не найти.\n"
        "Для специалистов: <code>zecd init --ufvk=... --birthday={h}</code>",
        "en": "Start block: <b>{h}</b>. The wallet asks for it when you add the key; without it, it may find nothing.\n"
        "For specialists: <code>zecd init --ufvk=... --birthday={h}</code>",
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
        "Нәтижені тексеру кілті бар кез келген адам қайта есептей алады.",
        "ru": "Голосование по <b>P{pid}. {title}</b> закончилось: {status}. да {yes} ZEC / нет {no} ZEC. "
        "Итог может пересчитать любой, у кого есть ключ для проверки.",
        "en": "Voting on <b>P{pid}. {title}</b> has closed: {status}. yes {yes} ZEC / no {no} ZEC. "
        "Anyone with the audit key can recompute the result.",
    },
    "error": {
        "kk": "Қазір деректерді ала алмадым. Бір минуттан кейін қайталап көріңіз.",
        "ru": "Не удалось получить данные. Попробуйте через минуту.",
        "en": "Couldn't reach the fund data. Please try again in a minute.",
    },
    "fol_donation": {
        "kk": "«{title}»: жаңа түсім расталды, {amount} ZEC, блок {height}, донор коды <code>{code}</code>.",
        "ru": "«{title}»: подтверждено новое пожертвование, {amount} ZEC, блок {height}, код донора <code>{code}</code>.",
        "en": "“{title}”: a new donation is confirmed, {amount} ZEC, block {height}, donor code <code>{code}</code>.",
    },
    "fol_spend": {
        "kk": "«{title}»: шығын тіркелді, {amount} ZEC. Түбіртек: {receipt}.{note}",
        "ru": "«{title}»: записан расход, {amount} ZEC. Квитанция: {receipt}.{note}",
        "en": "“{title}”: a spend is recorded, {amount} ZEC. Receipt: {receipt}.{note}",
    },
    "fol_flag_before_deadline": {
        "kk": "Назар аударыңыз: төлем дауыс беру аяқталғанға дейін жасалған, ұсыныс бойынша есепке алынбайды.",
        "ru": "Внимание: оплата прошла до конца голосования, по предложению она не засчитывается.",
        "en": "Note: it was paid before the vote deadline, so it is not counted under the proposal.",
    },
    "fol_flag_before_finality": {
        "kk": "Назар аударыңыз: төлем нәтиже түпкілікті болғанға дейін жасалған, есепке алынбайды.",
        "ru": "Внимание: оплата прошла до того, как итог стал окончательным, она не засчитывается.",
        "en": "Note: it was paid before the result was final, so it is not counted.",
    },
    "fol_flag_other": {
        "kk": "Белгі: {flag}, ұсыныс бойынша есепке алынбайды.",
        "ru": "Пометка: {flag}, по предложению не засчитывается.",
        "en": "Flag: {flag}, not counted under the proposal.",
    },
    "fol_prop_open": {
        "kk": "«{title}»: ұсыныс P{pid} жарияланды, {amount} ZEC. Дауыс беру {h} блокқа дейін.",
        "ru": "«{title}»: опубликовано предложение P{pid}, {amount} ZEC. Голосование до блока {h}.",
        "en": "“{title}”: proposal P{pid} is published, {amount} ZEC. Voting until block {h}.",
    },
    "fol_prop_close": {
        "kk": "«{title}»: P{pid} дауысы аяқталды: {status}. Иә {yes} ZEC, жоқ {no} ZEC.",
        "ru": "«{title}»: голосование по P{pid} закончилось: {status}. За {yes} ZEC, против {no} ZEC.",
        "en": "“{title}”: voting on P{pid} is over: {status}. Yes {yes} ZEC, no {no} ZEC.",
    },
    "fol_audit_pass": {
        "kk": "«{title}»: кілттен қайта санау нәтижесі өзгерді: FAIL → PASS.",
        "ru": "«{title}»: результат пересчёта по ключу просмотра изменился: FAIL → PASS.",
        "en": "“{title}”: the recount from the viewing key changed: FAIL → PASS.",
    },
    "fol_audit_fail": {
        "kk": "«{title}»: кілттен қайта санау нәтижесі өзгерді: PASS → FAIL. Өзіңіз тексеріңіз: /verify.",
        "ru": "«{title}»: результат пересчёта по ключу просмотра изменился: PASS → FAIL. Проверьте сами: /verify.",
        "en": "“{title}”: the recount from the viewing key changed: PASS → FAIL. Check it yourself: /verify.",
    },
    "fol_mine_don": {
        "kk": "Сіздің кодыңыз <code>{code}</code>: {amount} ZEC түсімі расталды, блок {height} («{title}»).",
        "ru": "Ваш код <code>{code}</code>: пожертвование {amount} ZEC подтверждено, блок {height} («{title}»).",
        "en": "Your code <code>{code}</code>: the {amount} ZEC donation is confirmed, block {height} (“{title}”).",
    },
    "fol_mine_vote": {
        "kk": "Сіздің кодыңыз <code>{code}</code>: дауысыңыз P{pid} бойынша тізбекке жазылды («{title}»).",
        "ru": "Ваш код <code>{code}</code>: ваш голос по P{pid} записан в цепочку («{title}»).",
        "en": "Your code <code>{code}</code>: your vote on P{pid} is on the chain (“{title}”).",
    },
    "fol_mine_dec": {
        "kk": "Сіздің кодыңыз <code>{code}</code>: сіздің түсіміңіз P{pid} шешімінің салмағына кірді: {status} («{title}»).",
        "ru": "Ваш код <code>{code}</code>: ваше пожертвование вошло в вес решения по P{pid}: {status} («{title}»).",
        "en": "Your code <code>{code}</code>: your donation gave weight to the decision on P{pid}: {status} (“{title}”).",
    },
    "fol_digest": {
        "kk": "Соңғы уақытта {n} жаңалық болды (сағатына хабарлама шегі үшін бір хабарламаға біріктірілді):",
        "ru": "Новостей: {n} (собрал в одно сообщение из-за лимита в час):",
        "en": "{n} updates (combined into one message because of the hourly limit):",
    },
    "fol_digest_more": {"kk": "…және тағы {n}.", "ru": "…и ещё {n}.", "en": "…and {n} more."},
    "fol_usage": {
        "kk": "Қорды бақылау: /follow &lt;жинақ&gt;. Жинақтар: {slugs}. Тоқтату: /unfollow &lt;жинақ&gt;; /unfollow бәрін өшіреді.",
        "ru": "Следить за сбором: /follow &lt;сбор&gt;. Сборы: {slugs}. Отписаться: /unfollow &lt;сбор&gt;; /unfollow без названия удаляет всё.",
        "en": "Follow a campaign: /follow &lt;campaign&gt;. Campaigns: {slugs}. Stop: /unfollow &lt;campaign&gt;; plain /unfollow deletes everything.",
    },
    "fol_on": {
        "kk": "Дайын: «{title}» бойынша жаңа түсімдер, шығындар, ұсыныстар және тексеру нәтижесі өзгергенде жазамын. Тек осыдан кейінгі жаңалықтар. Чат нөмірі мен тілден басқа ештеңе сақталмайды.",
        "ru": "Готово: напишу о новых пожертвованиях, расходах, предложениях и смене результата проверки по «{title}». Только то, что случится после этого. Хранится только номер чата и язык.",
        "en": "Done: I will tell you about new donations, spends, proposals and changes of the audit result for “{title}”, only what happens from now on. Only the chat id and language are stored.",
    },
    "fol_off": {"kk": "«{title}» бақылауы өшірілді.", "ru": "Слежение за «{title}» выключено.", "en": "Stopped following “{title}”."},
    "fol_off_all": {
        "kk": "Бәрі өшірілді: бақылаулар мен кодтар ({n}), жіберілген хабарламалардың белгілері. Тіл сақталды.",
        "ru": "Всё удалено: подписки и коды ({n}), отметки о доставленных уведомлениях. Язык остался.",
        "en": "Everything deleted: follows and codes ({n}) and the marks of delivered notifications. Your language stays.",
    },
    "fol_list": {"kk": "Сіз бақылайтын жинақтар:", "ru": "Вы следите за:", "en": "You follow:"},
    "fol_none": {
        "kk": "Ешнәрсені бақыламайсыз. /follow &lt;жинақ&gt;.",
        "ru": "Ни за чем не следите. /follow &lt;сбор&gt;.",
        "en": "You follow nothing. /follow &lt;campaign&gt;.",
    },
    "fol_codes": {"kk": "Кодтарыңыз: {n}.", "ru": "Ваших кодов: {n}.", "en": "Your codes: {n}."},
    "fol_unknown": {
        "kk": "Мұндай жинақ жоқ. Жинақтар: {slugs}",
        "ru": "Такого сбора нет. Сборы: {slugs}",
        "en": "No such campaign. Campaigns: {slugs}",
    },
    "fol_limit": {
        "kk": "Тым көп: ең көбі {n}. Біреуін /unfollow арқылы өшіріңіз.",
        "ru": "Слишком много: не больше {n}. Уберите лишнее через /unfollow.",
        "en": "Too many: at most {n}. Remove one with /unfollow.",
    },
    "fol_baseline_fail": {
        "kk": "Қазір қор деректерін ала алмадым, бақылау қосылған жоқ. Бір минуттан кейін қайталаңыз.",
        "ru": "Сейчас не удалось прочитать данные фонда, слежение не включено. Повторите через минуту.",
        "en": "I couldn't read the fund's books right now, so following is not on. Try again in a minute.",
    },
    "fol_mycode_usage": {
        "kk": "Өз төлеміңіз туралы хабар: /mycode &lt;донор коды&gt; (8 таңба). Код чатта осы үшін сақталады; /unfollow өшіреді.",
        "ru": "Уведомления о своём платеже: /mycode &lt;код донора&gt; (8 знаков). Код хранится в этом чате только для этого; /unfollow удаляет.",
        "en": "Pings about your own donation: /mycode &lt;donor code&gt; (8 characters). The code is kept in this chat for that only; /unfollow deletes it.",
    },
    "fol_mycode_bad": {
        "kk": "Бұл донор коды емес. Ол 8 таңба, мысалы 7K3M9QX2.",
        "ru": "Это не код донора. Он из 8 знаков, например 7K3M9QX2.",
        "en": "That is not a donor code. It is 8 characters, for example 7K3M9QX2.",
    },
    "fol_mycode_ok": {
        "kk": "Қабылдадым, <code>{code}</code> түсімі расталғанда және ол шешімге кірсе, жазамын. Кодтарыңыз: {n}.",
        "ru": "Принято: напишу, когда пожертвование с кодом <code>{code}</code> подтвердится и когда оно войдёт в решение или голосование. Ваших кодов: {n}.",
        "en": "Got it: I will write when the donation with code <code>{code}</code> is confirmed and when it counts in a decision or vote. Your codes: {n}.",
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
