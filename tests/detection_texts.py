# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""Texts for the page language detection (#4), written for this project.

``HELD_OUT`` only measures the detector; its thresholds were chosen on ``DEVELOPMENT``
(another topic, tests/detection_development.py). ``UNSUPPORTED`` languages have no profile:
the right answer is ``uncertain``. ``SPARSE`` pages have hardly any running text: an answer
is optional, a wrong one is an error. Not proofread by native speakers.
"""

from __future__ import annotations

HELD_OUT = {
    "eng": "My grandfather was a baker in a small village near the coast. Every morning he got up at three and walked to the shop, even when it was snowing. He used to say that good bread needs time and nothing else. After the war he bought the first oven with electric heating, but he never trusted it.",
    "deu": "Mein Großvater war Bäcker in einem kleinen Dorf an der Küste. Jeden Morgen stand er um drei Uhr auf und ging zu Fuß in den Laden, auch wenn es schneite. Er sagte immer, dass gutes Brot nur Zeit braucht. Nach dem Krieg kaufte er den ersten elektrischen Ofen, aber er traute ihm nie.",
    "fra": "Mon grand-père était boulanger dans un petit village près de la côte. Chaque matin, il se levait à trois heures et marchait jusqu'à la boutique, même quand il neigeait. Il disait toujours que le bon pain a seulement besoin de temps. Après la guerre, il acheta le premier four électrique, mais il ne lui fit jamais confiance.",
    "ita": "Mio nonno era fornaio in un piccolo paese vicino alla costa. Ogni mattina si alzava alle tre e andava a piedi al negozio, anche quando nevicava. Diceva sempre che il buon pane ha bisogno solo di tempo. Dopo la guerra comprò il primo forno elettrico, ma non se ne fidò mai.",
    "spa": "Mi abuelo era panadero en un pequeño pueblo cerca de la costa. Cada mañana se levantaba a las tres y caminaba hasta la tienda, incluso cuando nevaba. Siempre decía que el buen pan solo necesita tiempo. Después de la guerra compró el primer horno eléctrico, pero nunca se fió de él.",
    "por": "O meu avô era padeiro numa pequena aldeia perto da costa. Todas as manhãs levantava-se às três e ia a pé até à loja, mesmo quando nevava. Dizia sempre que o bom pão só precisa de tempo. Depois da guerra comprou o primeiro forno elétrico, mas nunca confiou nele.",
    "nld": "Mijn grootvader was bakker in een klein dorp aan de kust. Elke ochtend stond hij om drie uur op en liep naar de winkel, ook als het sneeuwde. Hij zei altijd dat goed brood alleen maar tijd nodig heeft. Na de oorlog kocht hij de eerste elektrische oven, maar hij vertrouwde hem nooit.",
    "dan": "Min bedstefar var bager i en lille landsby ved kysten. Hver morgen stod han op klokken tre og gik til butikken, også når det sneede. Han sagde altid, at godt brød kun har brug for tid. Efter krigen købte han den første elektriske ovn, men han stolede aldrig på den.",
    "nor": "Bestefaren min var baker i en liten landsby ved kysten. Hver morgen sto han opp klokken tre og gikk til butikken, også når det snødde. Han sa alltid at godt brød bare trenger tid. Etter krigen kjøpte han den første elektriske ovnen, men han stolte aldri på den.",
    "swe": "Min farfar var bagare i en liten by vid kusten. Varje morgon steg han upp klockan tre och gick till butiken, även när det snöade. Han sade alltid att gott bröd bara behöver tid. Efter kriget köpte han den första elektriska ugnen, men han litade aldrig på den.",
    "fin": "Isoisäni oli leipuri pienessä kylässä lähellä rannikkoa. Joka aamu hän nousi kolmelta ja käveli kauppaan, myös silloin kun satoi lunta. Hän sanoi aina, että hyvä leipä tarvitsee vain aikaa. Sodan jälkeen hän osti ensimmäisen sähköuunin, mutta hän ei koskaan luottanut siihen.",
    "est": "Minu vanaisa oli pagar väikeses külas ranniku lähedal. Igal hommikul tõusis ta kell kolm ja läks jalgsi poodi, ka siis, kui sadas lund. Ta ütles alati, et hea leib vajab ainult aega. Pärast sõda ostis ta esimese elektriahju, aga ta ei usaldanud seda kunagi.",
    "hun": "A nagyapám pék volt egy kis faluban a tengerpart közelében. Minden reggel háromkor kelt, és gyalog ment a boltba, akkor is, ha havazott. Mindig azt mondta, hogy a jó kenyérnek csak idő kell. A háború után megvette az első villanysütőt, de soha nem bízott meg benne.",
    "pol": "Mój dziadek był piekarzem w małej wsi nad morzem. Każdego ranka wstawał o trzeciej i szedł pieszo do sklepu, nawet gdy padał śnieg. Zawsze mówił, że dobry chleb potrzebuje tylko czasu. Po wojnie kupił pierwszy piec elektryczny, ale nigdy mu nie ufał.",
    "ces": "Můj dědeček byl pekařem v malé vesnici u řeky. Každé ráno vstával ve tři hodiny a šel pěšky do obchodu, i když sněžilo. Vždycky říkal, že dobrý chléb potřebuje jen čas. Po válce koupil první elektrickou pec, ale nikdy jí nevěřil.",
    "slk": "Môj starý otec bol pekárom v malej dedine pri rieke. Každé ráno vstával o tretej a išiel pešo do obchodu, aj keď snežilo. Vždy hovoril, že dobrý chlieb potrebuje len čas. Po vojne kúpil prvú elektrickú pec, ale nikdy jej neveril.",
    "hrv": "Moj djed bio je pekar u malom selu blizu obale. Svako jutro ustajao je u tri i išao pješice do trgovine, čak i kad je padao snijeg. Uvijek je govorio da dobar kruh treba samo vrijeme. Nakon rata kupio je prvu električnu peć, ali joj nikada nije vjerovao.",
    "slv": "Moj dedek je bil pek v majhni vasi blizu obale. Vsako jutro je vstal ob treh in šel peš v trgovino, tudi ko je snežilo. Vedno je govoril, da dober kruh potrebuje samo čas. Po vojni je kupil prvo električno peč, vendar ji ni nikoli zaupal.",
    "ron": "Bunicul meu era brutar într-un sat mic de lângă coastă. În fiecare dimineață se trezea la trei și mergea pe jos la magazin, chiar și când ningea. Spunea mereu că pâinea bună are nevoie doar de timp. După război a cumpărat primul cuptor electric, dar nu a avut niciodată încredere în el.",
    "lav": "Mans vectēvs bija maiznieks mazā ciemā netālu no krasta. Katru rītu viņš cēlās trijos un gāja kājām uz veikalu, arī tad, kad sniga. Viņš vienmēr teica, ka labai maizei vajag tikai laiku. Pēc kara viņš nopirka pirmo elektrisko krāsni, bet nekad tai neuzticējās.",
    "lit": "Mano senelis buvo kepėjas mažame kaime prie jūros. Kiekvieną rytą jis keldavosi trečią valandą ir eidavo pėsčias į parduotuvę, net kai snigo. Jis visada sakė, kad gerai duonai reikia tik laiko. Po karo jis nusipirko pirmą elektrinę krosnį, bet niekada ja nepasitikėjo.",
    "tur": "Dedem deniz kenarında küçük bir köyde fırıncıydı. Her sabah saat üçte kalkar ve kar yağsa bile dükkâna yürüyerek giderdi. İyi ekmek için sadece zaman gerekir derdi. Savaştan sonra ilk elektrikli fırını aldı, ama ona hiç güvenmedi. O fırın bugün de bizim evde duruyor.",
    "rus": "Мой дед был пекарем в маленькой деревне у моря. Каждое утро он вставал в три часа и шёл пешком в лавку, даже когда шёл снег. Он всегда говорил, что хорошему хлебу нужно только время. После войны он купил первую электрическую печь, но никогда ей не доверял.",
    "ukr": "Мій дід був пекарем у маленькому селі біля моря. Щоранку він вставав о третій і йшов пішки до крамниці, навіть коли падав сніг. Він завжди казав, що доброму хлібу потрібен тільки час. Після війни він купив першу електричну піч, але ніколи їй не довіряв.",
    "bul": "Дядо ми беше хлебар в малко село близо до морето. Всяка сутрин той ставаше в три и отиваше пеша до магазина, дори когато валеше сняг. Той винаги казваше, че добрият хляб има нужда само от време. След войната купи първата електрическа печка, но никога не ѝ вярваше.",
    "srp": "Мој деда је био пекар у малом селу близу мора. Свако јутро је устајао у три и ишао пешке до продавнице, чак и када је падао снег. Увек је говорио да добар хлеб треба само време. После рата је купио прву електричну пећ, али јој никада није веровао.",
    "ell": "Ο παππούς μου ήταν φούρναρης σε ένα μικρό χωριό κοντά στη θάλασσα. Κάθε πρωί σηκωνόταν στις τρεις και πήγαινε με τα πόδια στο μαγαζί, ακόμα και όταν χιόνιζε. Έλεγε πάντα ότι το καλό ψωμί χρειάζεται μόνο χρόνο. Μετά τον πόλεμο αγόρασε τον πρώτο ηλεκτρικό φούρνο, αλλά δεν τον εμπιστεύτηκε ποτέ.",
}

UNSUPPORTED = {
    "Catalan": "El meu avi era forner en un petit poble a prop de la costa. Cada matí es llevava a les tres i caminava fins a la botiga, fins i tot quan nevava. Sempre deia que el bon pa només necessita temps. Després de la guerra va comprar el primer forn elèctric, però mai no se'n va refiar.",
    "Galician": "O meu avó era panadeiro nunha pequena aldea preto da costa. Cada mañá erguíase ás tres e ía a pé ata a tenda, mesmo cando nevaba. Dicía sempre que o bo pan só precisa tempo. Despois da guerra mercou o primeiro forno eléctrico, pero nunca se fiou del.",
    "Afrikaans": "My oupa was 'n bakker in 'n klein dorpie naby die kus. Elke oggend het hy om drie-uur opgestaan en na die winkel geloop, selfs wanneer dit gesneeu het. Hy het altyd gesê dat goeie brood net tyd nodig het. Na die oorlog het hy die eerste elektriese oond gekoop, maar hy het dit nooit vertrou nie.",
    "Icelandic": "Afi minn var bakari í litlu þorpi nálægt ströndinni. Á hverjum morgni fór hann á fætur klukkan þrjú og gekk í búðina, jafnvel þegar það snjóaði. Hann sagði alltaf að gott brauð þyrfti bara tíma. Eftir stríðið keypti hann fyrsta rafmagnsofninn, en hann treysti honum aldrei.",
    "Albanian": "Gjyshi im ishte furrtar në një fshat të vogël pranë bregut. Çdo mëngjes ngrihej në orën tre dhe shkonte në këmbë në dyqan, edhe kur binte borë. Ai thoshte gjithmonë se buka e mirë ka nevojë vetëm për kohë. Pas luftës bleu furrën e parë elektrike, por nuk i besoi kurrë.",
    "Latin": "Avus meus pistor erat in parvo vico prope oram. Cotidie mane hora tertia surgebat et ad tabernam ambulabat, etiam cum ningeret. Semper dicebat bonum panem tempore tantum egere. Post bellum primum furnum electricum emit, sed ei numquam confidebat.",
}

SPARSE = {
    "eng": "Invoice 2025-0815\nDate 14 March 2025\nPos Item Qty Price\n1 Desk lamp 2 39.90\n2 Office chair 1 189.00\n3 Paper A4 10 4.50\nSubtotal 313.80\nVAT 19 % 59.62\nTotal 373.42\nPayable within 30 days",
    "deu": "Rechnung 2025-0815\nDatum 14. März 2025\nPos Artikel Menge Preis\n1 Schreibtischlampe 2 39,90\n2 Bürostuhl 1 189,00\n3 Papier A4 10 4,50\nZwischensumme 313,80\nMwSt 19 % 59,62\nGesamt 373,42\nZahlbar innerhalb 30 Tagen",
    "fra": "Facture 2025-0815\nDate 14 mars 2025\nArticle Quantité Prix\nLampe de bureau 2 39,90\nChaise 1 189,00\nPapier A4 10 4,50\nSous-total 313,80\nTVA 20 % 62,76\nTotal 376,56",
    "nld": "Factuur 2025-0815\nDatum 14 maart 2025\nArtikel Aantal Prijs\nBureaulamp 2 39,90\nStoel 1 189,00\nPapier A4 10 4,50\nSubtotaal 313,80\nBtw 21 % 65,90\nTotaal 379,70",
}
