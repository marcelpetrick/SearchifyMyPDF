# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""Frequent function words per language, the evidence for page language detection (#4).

Articles, pronouns, prepositions, conjunctions, auxiliaries and similar closed-class words,
compiled for this project; no third-party word list or corpus is included. A page of
running text consists of such words to a quarter or more, whatever it is about, while names,
numbers and technical terms (the same in many languages) say little about its language.

Only languages listed here can ever be detected. Codes are Tesseract's.
"""

from __future__ import annotations

FUNCTION_WORDS: dict[str, str] = {
    "eng": "the of and to in is was for that it with as on be at by this have from or had not "
    "are but what were they we when your can said there which their if will each about how up "
    "out them then she her would him his has you our been who its no may into only other any "
    "than these those all shall should must between under after before where while",
    "deu": "der die das und in den von zu mit sich des auf für ist im dem nicht ein eine als "
    "auch es an werden aus er hat dass sie nach wird bei einer um am sind noch wie einem über "
    "einen so zum war haben nur oder aber vor zur bis mehr durch man sein wurde ihre ihr ich "
    "wir unter wenn kann alle eines diese dieser dieses müssen muss sowie zwischen gegen",
    "fra": "le la les de des du et en un une est que qui dans pour pas au aux sur se ce il elle "
    "ne par plus avec sont son sa ses ou mais nous vous leur leurs cette ces été être ont était "
    "comme tout tous fait même sans entre après avant votre notre où je on si lui dont doit",
    "ita": "il lo la i gli le di del della dei delle degli e ed in un una uno che è per non con "
    "sono da dal dalla al alla alle nel nella si come anche più ma ha questo questa o se sua suo "
    "essere stato stata loro ci ho hanno molto tra fra dopo prima quando ogni deve nostro vostra",
    "spa": "el la los las de del y en un una que es por para con no se su sus al lo como más pero "
    "ha este esta estos entre cuando muy sin sobre también hasta hay donde desde todo todos nos "
    "durante uno ni otro ser fue son está han debe usted ya o porque cada antes después nuestro",
    "por": "o a os as de do da dos das e em um uma que é por para com não se seu sua no na nos "
    "nas ao à aos pelo pela mais como mas foi são ser está ele ela ou quando muito já também "
    "até entre depois antes sem mesmo isso esta este tem há deve cada você nosso sobre todos",
    "nld": "de het een en van in is dat op te zijn met voor niet aan er om ook als bij maar door "
    "uit dan of naar over ze hij wordt worden werd was heeft hebben kan dit deze die wij we u uw "
    "nog tot je geen moet moeten zich onder tussen na wat alle meer waar tegen zij hun onze",
    "dan": "og i at det er en til af den på for med de der ikke som et har han var om fra men "
    "sig vi kan så hun efter også ved ud over eller når være blev bliver blevet deres mod op "
    "denne dette hvis hvor skal inden mellem alle jeg du dig nogle meget havde uden hver vores",
    "nor": "og i at det er en til av den på for med de som ikke et har han var om fra men seg vi "
    "kan så hun etter også ved ut over eller når være ble blir blitt deres mot opp denne dette "
    "hvis hvor skal innen mellom alle jeg du deg noen mye hadde uten hver våre etter må",
    "swe": "och i att det är en till av den på för med de som inte ett har han var om från men "
    "sig vi kan så hon efter också vid ut över eller när vara blev blir blivit deras mot upp "
    "denna detta om hur ska inom mellan alla jag du dig några mycket hade utan varje våra måste",
    "fin": "ja on ei se että oli hän mutta ovat kun niin myös kuin joka sen tai jos vain hänen "
    "sekä ole olla jo voi ennen jälkeen kanssa mukaan jotka tämä tämän nyt he me te minä sinä "
    "siitä sitä kaikki ovat olivat vielä noin yli alle ilman joita mitä missä pitää tulee eivät",
    "est": "ja on ei et see oli ta aga kui ka mis kes nii või siis need oma selle seda olid ning "
    "kuid juba veel välja pärast enne kõik tema nende meie teie ma sa üle alla ilma koos kuni "
    "võib peab tuleb olema saab poolt vahel iga ainult mida kus ole selles siin seal",
    "hun": "a az és hogy nem is egy van volt meg de ha csak mint már még el ez azt ezt vagy ki "
    "után nagyon minden kell lehet pedig akkor sem amely amelyek között előtt alatt szerint "
    "során által kerül lesz voltak vannak illetve úgy most itt ott aki ami ezek azok miatt",
    "pol": "i w na z do się nie że jest to o jak po za od co ale jego dla ma przez są tak był "
    "było była oraz które który która lub już tylko ich jej tym tego może przed przy pod bez "
    "gdy ze we być został została również między każdy należy musi ten ta te nasz",
    "ces": "a v na se je že do s z o k i to by pro ve jsou jako po za od ale byl byla bylo jeho "
    "nebo při které který která být však také jen aby pokud již více ze před mezi bez podle "
    "musí má mají není když co tak jsme jste jsem jejich tento této nad každý až ještě",
    "slk": "a v na sa je že do s z o k i to by pre vo sú ako po za od ale bol bola bolo jeho "
    "alebo pri ktoré ktorý ktorá byť však tiež len aby ak už viac zo pred medzi bez podľa "
    "musí má majú nie keď čo tak sme ste som ich tento tejto nad každý až ešte",
    "hrv": "i u je na se da su za od s o koji koja koje iz kao do ne bi što ili ali nije bio bila "
    "bilo će sve samo po nakon prije tijekom između kod već te ako biti treba može mora sa svi "
    "njegov njihov naš vaš ovaj ova ovo tko gdje kada također bez pod nad prema sam smo ste",
    "slv": "in je na v se da za so z s pri ki po ne tudi kot od do ali pa bi bil bila bilo bodo "
    "iz če le že vse še ter lahko pred med brez pod nad kar ko kjer ker mora morajo ni njegov "
    "njihov naš vaš ta to te sem smo ste bo o zelo vsak samo do proti",
    "ron": "și în de la a al ale cu pe un o că nu este sunt care din pentru mai se au fost prin "
    "sau dar ce fi lui ei lor iar după înainte fără între când foarte acest această aceste acestea "
    "trebuie poate am ai ați noi voi el ea despre toate toți cele cel cea până dacă nostru",
    "lav": "un ir ar no uz par ka kas bet nav bija kā arī pēc pie vai lai tika tas tā to šis šī "
    "šo viņš viņa viņi mēs jūs es ja jau vēl tikai līdz pirms bez starp visi katru būt var ko "
    "kur kad kuri kura savu mūsu jūsu tiek ne pret zem virs gan jo ļoti jābūt",
    "lit": "ir yra į iš su kad ne bet buvo kaip tai ar per po už prie apie nuo iki dėl jis ji jie "
    "mes jūs aš jau dar tik taip pat šis ši šio visi kuris kuri kurie būti gali turi savo mūsų "
    "jūsų prieš be tarp jei labai nėra jo jos jų bei arba o kiekvieną kai kur",
    "tur": "ve bir bu da de için ile olarak olan daha çok gibi kadar sonra önce en ne ya ama veya "
    "ise değil var yok o her ancak olduğu oldu olur tarafından göre arasında üzere ki mi biz siz "
    "ben sen onun bunu tüm bütün hiç şu diye üzerinde içinde altında kendi gerekir edilir",
    "rus": "и в не на я что он с как это а то все она так его но они к у же вы за бы по только "
    "ее мне было от меня еще нет о из ему когда даже для мы их или если уже до при был была были "
    "может быть который которая которые после перед между чтобы также во со этот эта этого",
    "ukr": "і в не на я що він з як це а то все вона так його але вони до у ж ви за б по тільки "
    "її мені було від мене ще ні о із йому коли навіть для ми їх або якщо вже при був була були "
    "може бути який яка які після перед між щоб також та й цей ця цього під є має",
    "bul": "и в не на аз че той с как това а то все тя така го но те към у вие за би по само я "
    "ми беше от мен още няма о из му когато дори ние ги или ако вече до при бил била са се може "
    "да бъде който която които след преди между също със във този тази е ще има",
    "srp": "и у је на се да су за од с о који која које из као до не би што или али није био била "
    "било ће све само по након пре током између код већ те ако бити треба може мора са сви "
    "његов њихов наш ваш овај ова ово ко где када такође без под над према сам смо сте",
    "ell": "και το η ο τα της του την τον των οι να με σε για από που είναι στο στη στην στον στα "
    "ένα μια δεν θα ή αυτό αυτή αυτός ως κατά μετά πριν πρέπει μπορεί ήταν έχει έχουν όπως αλλά "
    "μας σας τους τις ότι αν όταν πολύ πιο όλα κάθε χωρίς μεταξύ προς μέχρι τη",
    "ara": "في من على إلى أن هذا هذه التي الذي عن مع لا ما كان كانت بعد قبل كل أو ثم بين قد لم "
    "لن هو هي هم نحن إذا حتى عند عندما غير ذلك تلك أي حول خلال منذ أكثر يجب يمكن وقد كما ولا إن "
    "أيضا بعض جميع دون تحت فوق لكن",
    "heb": "של את על לא הוא היא זה עם כי גם או אם יש אין כל אני אנחנו הם מה כמו רק עד אבל לפני "
    "אחרי בין היה היתה היו להיות זאת זו אשר יותר מאוד לאחר ידי כך אך אל שלא שהוא שלו שלה שלנו "
    "ניתן צריך מן בכל",
    "hin": "का की के है में से को और पर एक यह हैं ने कि नहीं भी इस तक तो ही था थी थे वह वे हम आप "
    "जो या लिए साथ कर किया गया गई अपने उस उनके इसके बाद पहले सभी कुछ जब तब यदि होता होती होगा "
    "रहा रहे द्वारा बीच बिना",
}
