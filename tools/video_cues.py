"""Subtitle text and slots of the two videos. English is the source (the narration); kk and ru follow it cue by cue.

Each beat: (id, start s, end s, [(en, kk, ru), ...]). The kk text is a plain first draft and needs a native reader.
"""

MAIN = [
    ("B1", 10, 26, [
        ("Charity collections lose trust because nobody sees the spending,", "Қайырымдылық жинауға сенім жоқ: шығынды ешкім көрмейді,", "Сборам не доверяют: никто не видит расходов,"),
        ("and a bank transfer shows the donor's name.", "ал банк аударымы донордың атын көрсетеді.", "а банковский перевод показывает имя донора."),
        ("Ashyq Qor opens the fund's books, hides the donor,", "Ашық қор есепті ашады, донорды жасырады,", "Ашық қор открывает книги фонда, скрывает донора,"),
        ("and lets donors decide the spending, on Zcash testnet.", "ал шығынды донорлар Zcash testnet-те шешеді.", "и даёт донорам решать, на что тратить. Zcash testnet."),
    ]),
    ("B2", 26, 47, [
        ("One press gives a ZIP-321 payment link:", "Бір басу — ZIP-321 төлем сілтемесін береді:", "Одно нажатие даёт ссылку на оплату ZIP-321:"),
        ("the fund's address, the amount, and a memo with a donor code.", "қордың мекенжайы, сома және донор кодты жазба.", "адрес фонда, сумма и memo с кодом донора."),
        ("The code comes from a vote key made in this browser.", "Код осы браузерде жасалған дауыс кілтінен шығады.", "Код берётся из ключа голоса, созданного в этом браузере."),
        ("Under the link, a calm hint counts similar gifts,", "Астында ұқсас сыйлықтар санын көрсететін кеңес тұр,", "Под ссылкой спокойная подсказка считает похожие платежи,"),
        ("so you can see how well yours blends in.", "сондықтан өзіңіздікі қаншалықты араласатынын көресіз.", "и видно, насколько ваш растворяется среди них."),
    ]),
    ("B3", 47, 65, [
        ("In the wallet everything is prefilled:", "Әмиянда бәрі алдын ала толтырылған:", "В кошельке всё уже заполнено:"),
        ("a shielded payment from the donor's own wallet.", "донордың өз әмиянынан қорғалған төлем.", "экранированный платёж из кошелька донора."),
        ("Here is the transaction on the explorer.", "Мынау — explorer-дегі транзакция.", "Вот транзакция в эксплорере."),
        ("It exists, but it does not show who paid.", "Ол бар, бірақ кім төлегенін көрсетпейді.", "Она есть, но не показывает, кто заплатил."),
        ("One block later the page shows the donation, not the donor.", "Бір блоктан кейін бетте донор емес, сыйлық көрінеді.", "Через блок страница показывает донат, а не донора."),
    ]),
    ("B4", 65, 80, [
        ("Now the donor votes.", "Енді донор дауыс береді.", "Теперь донор голосует."),
        ("A vote is a tiny shielded payment,", "Дауыс — кішкентай қорғалған төлем,", "Голос — крошечный экранированный платёж,"),
        ("weighted by what this code gave before the deadline.", "салмағы мерзімге дейін осы код берген сомаға тең.", "вес равен тому, что этот код дал до дедлайна."),
        ("Each vote reveals a one-time key,", "Әр дауыс бір реттік кілтті ашады,", "Каждый голос раскрывает одноразовый ключ,"),
        ("so a copied vote is ignored.", "сондықтан көшірілген дауыс ескерілмейді.", "поэтому скопированный голос игнорируется."),
    ]),
    ("B5", 80, 101, [
        ("Voting closed and the proposal is approved.", "Дауыс беру аяқталды, ұсыныс мақұлданды.", "Голосование закрыто, предложение принято."),
        ("The fund waits until the result is final,", "Қор нәтиже түпкілікті болғанша күтеді,", "Фонд ждёт, пока результат станет окончательным,"),
        ("then pays the supplier from its own wallet.", "содан соң жеткізушіге өз әмиянынан төлейді.", "и платит поставщику из своего кошелька."),
        ("The memo names the proposal,", "Жазбада ұсыныстың аты бар,", "Memo называет предложение,"),
        ("so the page links the spend to the decision.", "сондықтан бет шығынды шешіммен байланыстырады.", "поэтому страница связывает расход с решением."),
        ("The spending key is not on our server.", "Жұмсау кілті біздің серверде жоқ.", "Ключа трат на нашем сервере нет."),
    ]),
    ("B6", 101, 123, [
        ("You don't have to trust our page.", "Біздің бетке сенудің қажеті жоқ.", "Нашей странице верить не обязательно."),
        ("The viewing key is public.", "Қарау кілті — ашық.", "Ключ просмотра публичный."),
        ("A separate, throwaway wallet built from that key alone", "Тек сол кілттен жасалған бөлек, уақытша әмиян", "Отдельный одноразовый кошелёк, собранный только из него,"),
        ("finds the same donation, vote and spend.", "сол сыйлықты, дауысты және шығынды табады.", "находит тот же донат, голос и расход."),
        ("Every check passes, and the vote is recounted from those rows.", "Барлық тексеру өтеді, дауыс сол жолдардан қайта есептеледі.", "Все проверки проходят, голос пересчитан по этим строкам."),
        ("The same books, from the key alone.", "Сол есеп, тек кілттен.", "Те же книги, только из ключа."),
    ]),
    ("B7", 123, 137, [
        ("Any wallet can be the auditor.", "Кез келген әмиян аудитор бола алады.", "Любой кошелёк может быть аудитором."),
        ("In our Unstoppable Wallet fork,", "Біздің Unstoppable Wallet форкінде", "В нашем форке Unstoppable Wallet"),
        ("a watch-only account built from the same key", "сол кілттен жасалған бақылау шоты", "счёт только для просмотра из того же ключа"),
        ("lists every memo as a journal:", "әр жазбаны журнал ретінде көрсетеді:", "показывает каждый memo как журнал:"),
        ("donation, vote, spend.", "сыйлық, дауыс, шығын.", "донат, голос, расход."),
        ("Live, on testnet.", "Тікелей, testnet-те.", "Вживую, в testnet."),
    ]),
    ("B8", 137, 148, [
        ("Questions? The Ask page answers", "Сұрақ бар ма? Ask беті жауап береді", "Вопросы? Страница Ask отвечает"),
        ("in Kazakh, Russian or English,", "қазақша, орысша немесе ағылшынша,", "на казахском, русском или английском,"),
        ("from a checked base with sources,", "тексерілген базадан, дереккөздерімен,", "из проверенной базы, с источниками,"),
        ("or says it doesn't know.", "немесе білмейтінін айтады.", "или говорит, что не знает."),
    ]),
    ("B9", 148, 163, [
        ("Limits: testnet only.", "Шектеулер: тек testnet.", "Ограничения: только testnet."),
        ("A published viewing key is permanent,", "Жарияланған қарау кілті мәңгілік,", "Опубликованный ключ просмотра вечен,"),
        ("so the fund uses a dedicated account.", "сондықтан қор жеке шот пайдаланады.", "поэтому фонд использует отдельный счёт."),
        ("Receipts are the fund's own words,", "Түбіртектер — қордың өз сөзі,", "Квитанции — слова самого фонда,"),
        ("and a vote is a public mandate, not a multisig.", "ал дауыс — ашық мандат, мультисиг емес.", "а голос — публичный мандат, а не мультиподпись."),
    ]),
    ("B10", 163, 170, [
        ("Donors stay private.", "Донорлар жасырын қалады.", "Доноры остаются скрытыми."),
        ("The books stay open.", "Есеп ашық болады.", "Книги остаются открытыми."),
    ]),
]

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

# which recorded clip (dist/capture/<theme>/<name>.mp4) fills which part of a beat: (clip, seconds taken from its start, seconds on screen).
# A beat that is not listed here is a manual beat (wallet, explorer, live run, fork, README): it gets the "pending" card.
CLIPS = {
    "B1": [("fund", 16)],
    "B2": [("donate", 13), ("privacy", 8)],
    "B4": [("vote", 15)],
    "B6": [("audit", 22)],
    "B8": [("ask", 11)],
}
PENDING_NOTE = {
    "B3": "B3 wallet payment and explorer", "B5": "B5 voting closed and the spend",
    "B7": "B7 watch-only journal in the Unstoppable fork", "B9": "B9 README limits",
    "B10": "B10 closing line",
    "U1": "U1 the shop", "U2": "U2 Kazakh interface and tenge", "U3": "U3 payment request and QR",
    "U4": "U4 ZIP-321 fixes", "U5": "U5 watch-only journal",
}
