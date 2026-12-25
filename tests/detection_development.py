# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""Texts on which the thresholds of the page language detection were chosen (#4).

Not used for the reported figures (tests/detection_texts.py). Not proofread by native
speakers.
"""

from __future__ import annotations

DEVELOPMENT = {
    "eng": "The meeting of the housing association will be held on Tuesday in the town hall. All members have received the invitation and the accounts for the past year. If you cannot attend, please tell us before the end of the week so that we can send you the minutes.",
    "deu": "Die Versammlung der Eigentümer findet am Dienstag im Rathaus statt. Alle Mitglieder haben die Einladung und die Abrechnung für das vergangene Jahr erhalten. Wenn Sie nicht teilnehmen können, sagen Sie uns bitte bis zum Ende der Woche Bescheid, damit wir Ihnen das Protokoll senden.",
    "fra": "L'assemblée des propriétaires aura lieu mardi à la mairie. Tous les membres ont reçu la convocation et les comptes de l'année passée. Si vous ne pouvez pas venir, merci de nous prévenir avant la fin de la semaine pour que nous puissions vous envoyer le compte rendu.",
    "ita": "L'assemblea dei proprietari si terrà martedì in municipio. Tutti i membri hanno ricevuto la convocazione e i conti dello scorso anno. Se non potete partecipare, vi preghiamo di avvisarci prima della fine della settimana, così possiamo inviarvi il verbale della riunione.",
    "spa": "La reunión de los propietarios se celebrará el martes en el ayuntamiento. Todos los miembros han recibido la convocatoria y las cuentas del año pasado. Si usted no puede asistir, le rogamos que nos avise antes del final de la semana para que podamos enviarle el acta.",
    "por": "A reunião dos proprietários terá lugar na terça-feira na câmara municipal. Todos os membros receberam a convocatória e as contas do ano passado. Se não puder participar, pedimos que nos avise até ao fim da semana para que possamos enviar a ata da reunião.",
    "nld": "De vergadering van de eigenaren vindt op dinsdag plaats in het stadhuis. Alle leden hebben de uitnodiging en de rekening van het afgelopen jaar ontvangen. Als u niet aanwezig kunt zijn, laat het ons dan voor het einde van de week weten, zodat wij u het verslag kunnen sturen.",
    "dan": "Mødet for ejerne bliver holdt på tirsdag på rådhuset. Alle medlemmer har fået indkaldelsen og regnskabet for det seneste år. Hvis du ikke kan komme, skal du give os besked inden ugens udgang, så vi kan sende dig referatet af mødet.",
    "nor": "Møtet for eierne blir holdt på tirsdag på rådhuset. Alle medlemmer har fått innkallingen og regnskapet for det siste året. Hvis du ikke kan komme, må du gi oss beskjed innen utgangen av uken, slik at vi kan sende deg referatet fra møtet.",
    "swe": "Mötet för ägarna hålls på tisdag i stadshuset. Alla medlemmar har fått kallelsen och redovisningen för det senaste året. Om du inte kan komma måste du meddela oss före veckans slut, så att vi kan skicka protokollet från mötet till dig.",
    "fin": "Omistajien kokous pidetään tiistaina kaupungintalolla. Kaikki jäsenet ovat saaneet kutsun ja viime vuoden tilinpäätöksen. Jos et voi osallistua, ilmoita siitä meille ennen viikon loppua, niin että voimme lähettää sinulle kokouksen pöytäkirjan, joka on myös verkossa.",
    "est": "Omanike koosolek toimub teisipäeval raekojas. Kõik liikmed on saanud kutse ja eelmise aasta aruande. Kui te ei saa osaleda, siis palun andke meile sellest teada enne nädala lõppu, et me saaksime teile koosoleku protokolli saata, mis on ka veebis.",
    "hun": "A tulajdonosok gyűlése kedden lesz a városházán. Minden tag megkapta a meghívót és az elmúlt év elszámolását. Ha nem tud részt venni, kérjük, hogy a hét vége előtt jelezze, és akkor elküldjük a jegyzőkönyvet, amely már az irodában is elérhető.",
    "pol": "Zebranie właścicieli odbędzie się we wtorek w ratuszu. Wszyscy członkowie otrzymali zaproszenie oraz rozliczenie za ubiegły rok. Jeśli nie mogą Państwo przyjść, prosimy o wiadomość przed końcem tygodnia, a my wyślemy protokół, który będzie dostępny także w biurze.",
    "ces": "Schůze vlastníků se bude konat v úterý na radnici. Všichni členové dostali pozvánku a vyúčtování za minulý rok. Pokud se nemůžete zúčastnit, dejte nám prosím vědět do konce týdne, abychom vám mohli poslat zápis, který je také v kanceláři.",
    "slk": "Schôdza vlastníkov sa bude konať v utorok na radnici. Všetci členovia dostali pozvánku a vyúčtovanie za minulý rok. Ak sa nemôžete zúčastniť, dajte nám prosím vedieť do konca týždňa, aby sme vám mohli poslať zápisnicu, ktorá je tiež v kancelárii.",
    "hrv": "Sastanak vlasnika održat će se u utorak u gradskoj vijećnici. Svi članovi dobili su poziv i obračun za prošlu godinu. Ako ne možete doći, molimo da nam to javite prije kraja tjedna, kako bismo vam mogli poslati zapisnik koji je također u uredu.",
    "slv": "Sestanek lastnikov bo v torek v mestni hiši. Vsi člani so prejeli vabilo in obračun za preteklo leto. Če se ne morete udeležiti, nam to prosimo sporočite do konca tedna, da vam lahko pošljemo zapisnik, ki je tudi v pisarni.",
    "ron": "Adunarea proprietarilor va avea loc marți la primărie. Toți membrii au primit invitația și situația conturilor pentru anul trecut. Dacă nu puteți participa, vă rugăm să ne anunțați până la sfârșitul săptămânii, pentru a vă trimite procesul verbal care este și la birou.",
    "lav": "Īpašnieku sapulce notiks otrdien rātsnamā. Visi biedri ir saņēmuši uzaicinājumu un pārskatu par pagājušo gadu. Ja jūs nevarat piedalīties, lūdzu, paziņojiet mums līdz nedēļas beigām, lai mēs varētu jums nosūtīt protokolu, kas ir pieejams arī birojā.",
    "lit": "Savininkų susirinkimas vyks antradienį rotušėje. Visi nariai yra gavę kvietimą ir praėjusių metų ataskaitą. Jei jūs negalite dalyvauti, prašome pranešti mums iki savaitės pabaigos, kad galėtume jums išsiųsti protokolą, kuris yra taip pat ir biure.",
    "tur": "Mal sahiplerinin toplantısı salı günü belediye binasında yapılacak. Bütün üyeler daveti ve geçen yılın hesabını aldı. Eğer katılamayacaksanız, hafta sonundan önce bize haber verin, böylece size tutanağı gönderebiliriz; bu belge ofiste de var ve herkes için açık.",
    "rus": "Собрание собственников состоится во вторник в ратуше. Все члены получили приглашение и отчёт за прошлый год. Если вы не можете прийти, сообщите нам об этом до конца недели, чтобы мы могли отправить вам протокол, который также есть в конторе.",
    "ukr": "Збори власників відбудуться у вівторок в ратуші. Усі члени отримали запрошення та звіт за минулий рік. Якщо ви не можете прийти, повідомте нас про це до кінця тижня, щоб ми могли надіслати вам протокол, який також є в офісі.",
    "bul": "Събранието на собствениците ще се проведе във вторник в кметството. Всички членове са получили поканата и отчета за миналата година. Ако не можете да дойдете, моля да ни съобщите до края на седмицата, за да ви изпратим протокола, който е също и в офиса.",
    "srp": "Састанак власника одржаће се у уторак у градској кући. Сви чланови су добили позив и обрачун за прошлу годину. Ако не можете да дођете, молимо да нам то јавите пре краја недеље, како бисмо вам послали записник који је такође у канцеларији.",
    "ell": "Η συνέλευση των ιδιοκτητών θα γίνει την Τρίτη στο δημαρχείο. Όλα τα μέλη έχουν λάβει την πρόσκληση και τον λογαριασμό για το προηγούμενο έτος. Αν δεν μπορείτε να έρθετε, ενημερώστε μας μέχρι το τέλος της εβδομάδας για να σας στείλουμε τα πρακτικά.",
}
