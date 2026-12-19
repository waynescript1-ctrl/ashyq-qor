"""Subtitle text and slots of the two videos. English is the source (the narration); kk and ru follow it cue by cue.

Each beat: (id, start s, end s, [(en, kk, ru), ...]). The kk text is a plain first draft and needs a native reader.
"""

# Main video: run 2 on public testnet (docs/LIVE_RUN.md, 19 Dec 2026). Slots are the measured English voice (EN_SECONDS)
# plus a short pause on each side; they start after the 10 s intro. Numbers in the text come from the committed run files.
MAIN_TEXT = [
    ("B1", [
        ("Charity collections lose trust because nobody sees the spending,", "Қайырымдылық жинауға сенім жоқ: шығынды ешкім көрмейді,", "Сборам не верят: расходов никто не видит,"),
        ("and a bank transfer shows the donor's name.", "ал банк аударымы донордың атын көрсетеді.", "а банк показывает имя донора."),
        ("Ashyq Qor opens the fund's books, hides the donor,", "Ашық қор есепті ашады, донорды жасырады,", "Ашық қор открывает книги фонда и прячет донора,"),
        ("and lets donors decide the spending, on Zcash testnet.", "ал шығынды донорлар Zcash testnet-те шешеді.", "а расходы решают доноры. Zcash testnet."),
    ]),
    ("B2", [
        ("One press gives a ZIP-321 payment link:", "Бір басу ZIP-321 төлем сілтемесін береді:", "Одно нажатие даёт ссылку оплаты ZIP-321:"),
        ("the fund's address, the amount, and a memo with a donor code.", "қордың мекенжайы, сома және донор коды бар жазба.", "адрес фонда, сумма и memo с кодом донора."),
        ("Under the link, a calm hint counts similar gifts,", "Астында ұқсас сыйлықтарды санайтын кеңес бар,", "Подсказка под ней считает похожие платежи,"),
        ("so you can see how well yours blends in.", "сіздікі қаншалықты араласатыны көрінеді.", "и видно, теряется ли ваш среди них."),
    ]),
    ("B3", [
        ("This is a real run on public testnet, on December 19th.", "Бұл 19 желтоқсандағы ашық testnet-тегі нақты сынақ.", "Это реальный прогон в testnet, 19 декабря."),
        ("Two donors paid 0.03 and 0.02 TAZ", "Екі донор 0.03 және 0.02 TAZ төледі,", "Два донора дали 0.03 и 0.02 TAZ"),
        ("from their own shielded wallets.", "өз қорғалған әмияндарынан.", "из своих экранированных кошельков."),
        ("The page shows the donations, never the donors.", "Бет сыйлықты көрсетеді, донорды емес.", "Страница показывает донаты, не доноров."),
    ]),
    ("B4", [
        ("Before the vote, the proposal text", "Дауыс алдында ұсыныс мәтіні", "До голосования текст предложения"),
        ("is pinned on chain by an anchor transaction.", "тізбекте якорь транзакциясымен бекітіледі.", "закреплён в цепочке якорной транзакцией."),
        ("Then each donor votes with a tiny shielded payment,", "Сосын әр донор шағын қорғалған төлеммен дауыс береді,", "Затем доноры голосуют крошечным платежом,"),
        ("weighted by what their code gave:", "салмағы — коды берген сома:", "вес — сколько дал его код:"),
        ("yes 0.03, no 0.02.", "иә 0.03, жоқ 0.02.", "за 0.03, против 0.02."),
        ("Each vote reveals a one-time key,", "Әр дауыс бір реттік кілтті ашады,", "Голос раскрывает одноразовый ключ,"),
        ("so a copied vote is ignored.", "көшірілген дауыс ескерілмейді.", "и копия голоса не считается."),
    ]),
    ("B5", [
        ("The proposal is approved.", "Ұсыныс мақұлданды.", "Предложение принято."),
        ("The fund waited until the result was final,", "Қор нәтиже түпкілікті болғанша күтті,", "Фонд дождался окончательного итога,"),
        ("ten blocks after the deadline,", "мерзімнен кейін он блок,", "десять блоков после дедлайна,"),
        ("then paid 0.03 to the supplier from its own wallet.", "сосын жеткізушіге өз әмиянынан 0.03 төледі.", "и заплатил поставщику 0.03."),
        ("The memo names the proposal,", "Жазбада ұсыныс аталады,", "Memo называет предложение,"),
        ("so the spend is linked to the decision.", "сондықтан шығын шешімге байланады.", "и расход связан с решением."),
        ("The explorer shows the transaction, not who or how much.", "Explorer транзакцияны көрсетеді, кім, қанша екенін емес.", "Эксплорер видит транзакцию, но не кто и сколько."),
    ]),
    ("B6", [
        ("You don't have to trust our page.", "Біздің бетке сенудің қажеті жоқ.", "Верить нашей странице не нужно."),
        ("The viewing key is public,", "Қарау кілті ашық,", "Ключ просмотра публичный,"),
        ("and the audit rebuilds the books from it alone:", "аудит есепті тек соның өзінен құрайды:", "аудит собирает книги только по нему:"),
        ("eight of eight checks pass, zero flagged spends.", "сегіз тексерудің сегізі өтті, белгілі шығын жоқ.", "8 из 8 проверок, помеченных расходов нет."),
        ("Our first run failed one rule:", "Алғашқы сынақ бір ережені бұзды:", "Первый прогон нарушил правило:"),
        ("it spent before the result was final.", "нәтиже түпкілікті болмай жұмсады.", "потратил до финального итога."),
        ("This run waited.", "Бұл сынақ күтті.", "Этот — дождался."),
    ]),
    ("B7", [
        ("Check it yourself.", "Өзіңіз тексеріңіз.", "Проверьте сами."),
        ("The verify page tests an auditor pack in your browser;", "Тексеру беті аудитор пакетін браузерде тексереді;", "Страница проверки сверяет пакет аудитора в браузере;"),
        ("change one number and it fails.", "бір санды өзгертсеңіз, өтпейді.", "измените число — и проверка падает."),
        ("A watch-only wallet's own list matches our rows, six of six,", "Бақылау әмиянының тізімі жолдарымызбен алтыдан алты сәйкес,", "Список кошелька-наблюдателя совпал с нашим: шесть из шести,"),
        ("and every transaction opens on CipherScan.", "әр транзакция CipherScan-де ашылады.", "и каждая транзакция есть в CipherScan."),
    ]),
    ("B8", [
        ("Any wallet can be the auditor:", "Кез келген әмиян — аудитор:", "Любой кошелёк — аудитор:"),
        ("our Unstoppable Wallet fork lists every memo", "Unstoppable Wallet форкіміз әр жазбаны", "наш форк Unstoppable Wallet ведёт каждый memo"),
        ("as a journal, from the same key.", "сол кілттен журнал етіп көрсетеді.", "журналом, из того же ключа."),
    ]),
    ("B9", [
        ("Questions? The Ask page answers", "Сұрақ бар ма? Ask беті жауап береді", "Вопросы? Страница Ask отвечает"),
        ("in Kazakh, Russian or English,", "қазақша, орысша немесе ағылшынша,", "на казахском, русском, английском,"),
        ("from a checked base with sources,", "тексерілген базадан, дереккөзімен,", "из проверенной базы, с источниками,"),
        ("or says it doesn't know.", "немесе білмейтінін айтады.", "или говорит, что не знает."),
    ]),
    ("B10", [
        ("Limits: testnet only,", "Шектеулер: тек testnet,", "Ограничения: testnet,"),
        ("self-reviewed, with no outside audit.", "өзіміз тексердік, сырттан аудит жоқ.", "проверено нами, внешнего аудита нет."),
        ("A published viewing key is permanent,", "Жарияланған қарау кілті мәңгілік,", "Опубликованный ключ просмотра вечен,"),
        ("so the fund uses a dedicated account.", "сондықтан қор бөлек шот ұстайды.", "поэтому у фонда отдельный счёт."),
        ("A vote is a public mandate, not a multisig.", "Дауыс — ашық мандат, мультисиг емес.", "Голос — публичный мандат, не мультиподпись."),
    ]),
    ("B11", [
        ("Donors stay private.", "Донорлар жасырын қалады.", "Доноры скрыты."),
        ("The books stay open.", "Есеп ашық қалады.", "Книги открыты."),
    ]),
]

INTRO = 10.0          # the v7 intro card, its own sound
LEAD, GAP = 0.5, 0.7  # silence before and after the voice in every beat
FINAL_HOLD = 3.5      # the closing card stays after the last line
FPS = 30

# measured length (s) of the en-US-AndrewNeural voice per beat (python -m tools video-assets --voiced main --langs en prints it)
EN_SECONDS = {"B1": 12.62, "B2": 12.17, "B3": 13.15, "B4": 17.06, "B5": 17.78, "B6": 14.71, "B7": 13.2, "B8": 6.46, "B9": 7.42,
              "B10": 12.29, "B11": 3.0}


def slots(seconds: dict[str, float], start: float = INTRO) -> list[tuple[str, float, float]]:
    """(beat, start, end) from voice lengths: each beat is LEAD + voice + GAP, back to back after the intro."""
    out, f = [], round(start * FPS)
    for bid, _ in MAIN_TEXT:
        n = round((LEAD + seconds[bid] + GAP) * FPS)  # whole frames, so picture, voice and captions stay on the same clock
        out.append((bid, round(f / FPS, 3), round((f + n) / FPS, 3)))
        f += n
    return out


def timed(text, seconds: dict[str, float], start: float = INTRO):
    """Beats in the (id, start, end, cues) form the SRT writer uses."""
    cues = dict(text)
    return [(bid, a, b, cues[bid]) for bid, a, b in slots(seconds, start)]


MAIN = timed(MAIN_TEXT, EN_SECONDS)

UNSTOPPABLE = [
    ("U1", 0, 12, [
        ("A small shop in Pavlodar wants to be paid in Zcash.", "Павлодардағы шағын дүкен Zcash-пен төлем алғысы келеді.", "Небольшой магазин в Павлодаре хочет принимать Zcash."),
        ("Today a wallet gives the shop an address and nothing else.", "Қазір әмиян дүкенге мекенжайдан басқа ештеңе бермейді.", "Сегодня кошелёк даёт магазину только адрес."),
    ]),
    ("U2", 12, 32, [
        ("We forked Unstoppable Wallet for Kazakhstan.", "Біз Unstoppable Wallet-ті Қазақстан үшін форк жасадық.", "Мы сделали форк Unstoppable Wallet для Казахстана."),
        ("The interface is in Kazakh,", "Интерфейс қазақ тілінде,", "Интерфейс на казахском,"),
        ("and balances are shown in tenge.", "ал баланс теңгемен көрсетіледі.", "а балансы показаны в тенге."),
    ]),
    ("U3", 32, 55, [
        ("In Receive, the shop sets an amount and a note,", "Receive бөлімінде дүкен сома мен жазба қояды,", "В Receive магазин задаёт сумму и заметку,"),
        ("an order number, and gets a payment request:", "тапсырыс нөмірі, және төлем сұрауын алады:", "номер заказа, и получает запрос на оплату:"),
        ("a ZIP-321 link and a QR code.", "ZIP-321 сілтемесі мен QR-код.", "ссылку ZIP-321 и QR-код."),
        ("The buyer scans it, and the amount", "Сатып алушы сканерлейді, сонда сома", "Покупатель сканирует, и сумма"),
        ("and the note arrive in the buyer's wallet.", "мен жазба оның әмиянына түседі.", "с заметкой приходят в его кошелёк."),
    ]),
    ("U4", 55, 67, [
        ("Behind this are fixes to how the wallet", "Бұның артында әмиянның ZIP-321 сілтемелері мен", "За этим стоят исправления разбора"),
        ("reads ZIP-321 links and memos,", "жазбаларын оқуына түзетулер бар,", "ссылок ZIP-321 и memo в кошельке,"),
        ("written with tests.", "тестпен жазылған.", "написанные с тестами."),
    ]),
    ("U5", 67, 90, [
        ("And the shop, or any fund, can be audited:", "Ал дүкенді немесе кез келген қорды тексеруге болады:", "А магазин или любой фонд можно проверить:"),
        ("a watch-only account lists every memo as a journal.", "бақылау шоты әр жазбаны журнал етіп көрсетеді.", "счёт только для просмотра показывает каждый memo журналом."),
        ("Donation, vote, spend.", "Сыйлық, дауыс, шығын.", "Донат, голос, расход."),
        ("Testnet, no spending key.", "Testnet, жұмсау кілті жоқ.", "Testnet, ключа трат нет."),
    ]),
]

# which picture fills which beat: (source, weight). The beat's length comes from its voice; parts share it by weight,
# each clip is trimmed or holds its last frame (speech is never sped up). Sources:
#   a web clip of demo-capture (dist/capture/<theme>/<name>.mp4), an extra of demo-capture --explorer/--terminal
#   (dist/capture/extra/<name>.mp4), or "card:<key>" drawn from CARDS. Placeholder cards say so on screen.
VISUALS = {
    "B1": [("fund", 1)],
    "B2": [("donate", 13), ("privacy", 8)],
    "B3": [("card:wallet", 5), ("cs_donation", 6)],
    "B4": [("cs_anchor", 6), ("vote", 11)],
    "B5": [("cs_spend", 1)],
    "B6": [("audit", 5), ("term_audit", 10)],
    "B7": [("verify", 8), ("term_crosscheck", 6)],
    "B8": [("card:unstoppable", 1)],
    "B9": [("ask", 1)],
    "B10": [("card:limits", 1)],
    "B11": [("card:final", 1)],
}
REPO = "github.com/waynescript1-ctrl/ashyq-qor"
# key -> (badge, title, lines). A badge "PLACEHOLDER" marks a picture that the final video takes from elsewhere.
CARDS = {
    "wallet": ("PLACEHOLDER", "Donor wallet: scan the QR and send", [
        "Zingo on Zcash testnet, shielded payment with the memo",
        "recorded on the emulator in the challenge video"]),
    "unstoppable": ("PLACEHOLDER", "Unstoppable Wallet fork: memo journal", [
        "watch-only account from the fund's viewing key, testnet",
        "recorded on the emulator in the challenge video"]),
    "limits": ("README", "What we do not claim", [
        "Zcash testnet only; main net is not supported",
        "self-reviewed, no third-party audit",
        "a published viewing key is permanent: dedicated account",
        "receipts are the fund's own words",
        "a vote is a public mandate, not a multisig"]),
    "final": ("", "Ashyq Qor", [
        "Donors stay private. The books stay open.",
        REPO,
        "Zcash testnet · MIT"]),
}

# the silent draft of the Unstoppable video (video-assets --assemble unstoppable): (clip, seconds taken, seconds on screen).
# Nothing of it is recorded yet, so every beat shows the "pending" card.
CLIPS: dict[str, list[tuple[str, float]]] = {}
PENDING_NOTE = {
    "U1": "U1 the shop", "U2": "U2 Kazakh interface and tenge", "U3": "U3 payment request and QR",
    "U4": "U4 ZIP-321 fixes", "U5": "U5 watch-only journal",
}
