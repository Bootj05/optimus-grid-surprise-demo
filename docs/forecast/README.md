# Drie scenario’s onder één budget · 0.5

Een bal verdwijnt achter een kist. Tijdens de afdekking kan het systeem niet weten of de bal doorrolt, afremt of terugkomt. Wat het wél kan, is alle drie de mogelijkheden volgen en gericht zoeken naar bewijs zodra er weer pixels zichtbaar zijn.

![Vergelijking met 0.4 en de verdeling over twee objecten](preview.gif)

## Zelf kijken

Start `python3 demo.py serve` en open [het scenariolab](http://127.0.0.1:8765/forecast). Voor deze opgenomen herhaling volstaat Python 3.10+. Maak met `python3 -m optimus_grid.vision.export --forecast` een zelfstandige `results/Optimus-Grid-0.5.html`. Alle beelden en uitkomsten zitten in het bestand.

1. Bij **Terugkaatsing** en **Zelfde frames** duidt de roze ruit de schatting van 0.4 aan. Ga naar **Afgedekt** en zet **Werkelijkheid** aan. Het kruis is uitsluitend voor de beoordeling. De stippen geven de mogelijke huidige posities en de pijlen de beweging over de komende 350 ms.
2. Bij **Afwijking** in frame 59 valt er links van de kist iets buiten de verwachting. Ga twee frames verder. Omkeren krijgt het hoogste gewicht, vijf frames vóór de nieuwe meting. In frame 63 gaan 7 van de 12 extra tegelcontroles naar die baan. Bij **Terug in beeld** op frame 66 houdt 0.5 hetzelfde spoor vast.
3. Bij **Twee ballen** kun je wisselen tussen **Zelfde frames** en **Zonder gevolg**. Het aantal controles blijft gelijk. De tweede uitvoering geeft ieder pad dezelfde gevolgfactor. Bij **Zelf plannen** kiest 0.5 ook de herkenningsmomenten.
4. Bij **Stil achter de kist** blijft bewijs uit. Uiteindelijk verdwijnt het spoor. De onzichtbare bal blijft in de simulatie bestaan. Het kruis laat zien waar de schatting de mist inging.
5. Open **Hardwareproef** bij Terugkaatsing, Twee ballen of Lege hal. De getoonde kloktikken komen uit een [aparte simulatie van de hardwarekern](../../hardware/README.md) op dezelfde scène. Die heeft zijn eigen planning.

## Van beeld naar aandacht

- De pixelscan blijft het hele beeld vergelijken. Het grid publiceert vroege afwijkingen vóór de modelupdate. Een weigering wegens het herkenningsbudget onderdrukt dit signaal niet. De detector leest alleen een vaste modelversie.
- De [voorspeller](../../optimus_grid/vision/forecast.py) gebruikt de laatste herkenning, snelheid en cameracorrectie. Elk spoor krijgt drie bewegingen. De eerste houdt snelheid, de tweede remt in 0,9 seconde af en de derde keert na ongeveer 1,6 objectbreedtes om. De keertijd ligt tussen 0,35 en 0,85 seconde en de snelheid daarna is 85% in tegengestelde richting. Deze aannames zijn voor dit experiment gekozen.
- Met het verstrijken van de tijd krijgen alternatieven meer ruimte. De code normaliseert de beginverdeling met de steun uit eerdere tegelcontroles. De **onzekerheid** combineert genormaliseerde entropie van de drie gewichten (55%), tijd sinds de meting (25%) en relatieve voorspellingsstraal (20%).
- De **gevolgscore** schat hoeveel aandacht een mogelijke positie over 350 ms verdient. Een breed of groeiend object dat onderin het midden van het beeld dreigt te komen, scoort hoger. Dit is een gekozen rijcorridor in beeldcoördinaten. Er is geen gekalibreerde afstand, remweg of botsingskans.
- De verdeler gebruikt `(0,15 + gewicht) × (0,22 + onzekerheid) × (0,15 + gevolg)`. Na iedere toewijzing deelt hij de oorspronkelijke prioriteit door één plus het toegewezen aantal. Hij kiest dicht bij de voorspelling en geeft voorrang aan gewijzigde tegels. Er zijn maximaal **12 unieke modeltegels samen**, ook bij 64 sporen. Een pad kan nul tegels krijgen. Een geringe kans met groot gevolg kan toch aandacht krijgen.
- De controle vergelijkt modelkleuren op die tegels met een klein kleurprofiel uit het midden van het laatst herkende kader. Een match in een veranderde tegel steunt nabije hypothesen van hetzelfde spoor. De steun beïnvloedt de volgende verdeling. Het bronframe zelf mag de steun gebruiken bij het koppelen van een herkenning. Verouderde, dubbele en ingehaalde metingen blijven geweigerd. Geen enkele tegelcontrole produceert zelfstandig een objectmeting.
- Bij een mislukte gewone koppeling kan een alternatief het spoor redden na minimaal drie metingen en 450 ms zonder bevestiging. Klasse, schaal, positie, lokaal bewijs en de meetversie moeten passen. De kandidaat komt uit het plan van het **bronframe**. Het systeem kan gelijkende objecten nog verwisselen. Een spoor vervalt na maximaal 1.800 ms of bij verlies van de bijbehorende cameratransformatie.
- De 0.5-route voert bij beweging kleur en dekking samen door één perspectieftransformatie. De controle op dezelfde frames vergelijkt de volledige snapshots inclusief revisies byte voor byte. De CPU-verschillen omvatten ook deze optimalisatie.

## Hoe de vergelijking werkt

De [benchmark](../../optimus_grid/rig/budget.py) draait eerst 0.4 met `--feedback` op dezelfde opname. Deze opwarmronde levert de aanvragen per clip. Daarna wisselt de volgorde van de uitvoeringen per frame en herhaling. De detector wordt bij elke aanvraag echt uitgevoerd. Elke uitvoering heeft een eigen grid en trackergeheugen.

| Uitvoering | Wat krijgt de planner? |
| --- | --- |
| 0.4 | Het oorspronkelijke raster, de bewegingscorrectie, één bewegingsbaan per spoor en de oorspronkelijke hercontroles. |
| 0.5, zelfde frames | Exact de 0.4-momenten en redenen. Dit is een controle om het effect op het volgen van objecten te isoleren. |
| 0.5, zelf plannen | Het totale aantal aanvragen K uit 0.4 en de duur van de opname. Een harde bovengrens van K, twee starttegoeden en standaard een reserve van 15% voor de extra berekeningen. Geen lijst met aanvraagmomenten of labels. |
| 0.5, zonder gevolg | Dezelfde momenten als 0.4, met een constante gevolgfactor. Alleen voor de proef met twee ballen. |

De aanvulsnelheid van de adaptieve variant is `max(1, (1 − reserve) × K − 2) / duur in seconden`. Hoogstens twee tegoeden blijven beschikbaar. Hercontrole komt na 100–265 ms in aanmerking, afhankelijk van prioriteit en steun. De basisaanleidingen blijven actief. Bij gebrek aan tegoed wordt geen kopie gemaakt en blijft de behoefte aan gewone verversing geregistreerd. De liveversie gebruikt in plaats van een vooraf bekende clipduur de opgegeven `--hz`. Elke ingediende aanvraag kost een tegoed, ook als de worker later gewoon werk samenvoegt.

**CPU-tijd** komt van `process_time_ns` op x86-64, Python 3.12.16, OpenCV 4.12.0, NumPy 2.2.6 en ONNX Runtime 1.22.1. OpenCV en de detector gebruiken elk één rekenthread. De timer omvat uitlijning, pixelscan, modelonderhoud, planning, tegelcontroles, kopieën, detectie en koppeling. Decodering, rendering, UI, evaluatie en opwarmen zijn uitgesloten. Dit is een synchrone proef. Het volledige beeld blijft binnenkomen, ook als de CPU-tijd van de referentie wordt overschreden.

Het aantal herkenningen is begrensd. De CPU-grens wordt **achteraf** getoetst aan de mediaan van 0.4 per clip. `frames_within_cpu` gebruikt de mediane cumulatieve CPU-tijd per frame. Er is geen realtime garantie. De videometingen zijn drie herhalingen per clip. In de tabellen staat de som van beide medianen. De synthetische proeven zijn één meting per combinatie van scène en seed.

## Resultaten

### Dertig 3D-proeven

Zes scènes, vijf seeds, telkens 101 beelden op 20 fps, 576 × 324. De eenvoudige [vormdetector](../../optimus_grid/rig/detector.py) kent alleen oranje ronde objecten. De echte clips gebruiken NanoDet. De [labels uit de wereld](../../optimus_grid/rig/world.py) bereiken alleen de beoordelaar en de weergave.

| Maatstaf | 0.4 | 0.5 zelfde frames | 0.5 zelf plannen |
| --- | ---: | ---: | ---: |
| Zelfde ID bij terugkaatsing | 0/5 | 5/5 | 5/5 |
| Zelfde ID bij terugkaatsing met tweede bal | 0/5 | 5/5 | 5/5 |
| Zelfde ID bij rechtdoor | 5/5 | 5/5 | 5/5 |
| Aanvragen op 3.030 beelden | 861 | 861 | 689 |
| CPU-tijd opgeteld | 67,70 s | 62,78 s | 61,42 s |
| Proeven binnen de afzonderlijke CPU-grens | 30/30 | 24/30 | 24/30 |

De beoordelaar vergelijkt de laatste gemeten identiteit vóór volledige afdekking met de eerste daarna. Een meting moet binnen 30 pixels van het doel vallen. Bij twee ballen ligt het achterste spoor in een afzonderlijke hoogteband (y kleiner dan 205). De scorer gebruikt de recentst gemeten track in die band en één gekozen schatting per frame. Hij kiest nooit achteraf het beste pad op basis van de werkelijke positie.

De sterkste uitkomst is **spoorbehoud na terugkeer**. Volledig achter de kist is de positiefout bij gelijke frames vrijwel gelijk aan 0.4. Dezelfde onterechte afwijkingsmelding bij één van vijf rechtdoorgaande ballen blijft bestaan. Bij een blijvend verborgen bal is er met gelijke frames op 145 van de 285 volledig afgedekte beelden nog een voorspelling, met eigen planning op 133. Geen enkele echte waarneming van de verborgen bal werd geregistreerd.

Bij twee ballen gaan **4.144 van 6.000 controles** naar het voorste spoor, tegenover **3.005 van 6.000** met constante gevolgfactor. De invloed op de verdeling is aantoonbaar. In deze eenvoudige proef bleef het ID ook zonder gevolgweging vijf keer behouden.

### Twee echte video’s

De [voetgangersopname](../vision/crossing.json) telt 96 frames met zeven gemarkeerde vensters, de [fietsopname](../vision/bikes.json) 160 frames met drie. Een treffer vereist de juiste klasse en het centrum van het kader binnen het tijd- en beeldvenster. Een voorspelling telt nooit als detectie. Deze kleine verzameling meet geen volledige precisie, identiteitsbehoud of reactietijd.

| Primaire proef | Aanvragen | Treffers | CPU | Frames binnen CPU-grens |
| --- | ---: | ---: | ---: | ---: |
| 0.4 | 83 | 10/10 | 8,167 s | 256/256 |
| 0.5 zelfde frames | 83 | 10/10 | 8,425 s | 249/256 |
| 0.5 zelf plannen, 15% reserve | 69 | 9/10 | 7,597 s | 256/256 |

Gelijke aanvragen kostten hier 3,2% extra CPU. Bij eigen planning verdwenen 14 aanvragen en viel de geparkeerde fiets tussen de gekozen meetmomenten. Bij de bewegende fiets werd de fietser drie frames eerder en de fiets vijf frames later herkend. [Alle eerste bronframes, CPU-herhalingen en controles](results.json).

### Hoe gevoelig is dat voor de reserve?

Na de gemiste fiets volgde een [aparte serie op dezelfde twee clips](sensitivity.json). De CPU-belasting varieert per run. Vergelijk met de referentie **binnen deze tabel**. De extra serie is verkennend en telt niet als onafhankelijke validatie.

| Reserve | Aanvragen | Treffers | CPU | Frames binnen CPU-grens |
| --- | ---: | ---: | ---: | ---: |
| 0.4 | 83 | 10/10 | 10,256 s | 256 |
| 0.5 zelfde frames | 83 | 10/10 | 11,192 s | 211 |
| 0% | 81 | 10/10 | 10,882 s | 247 |
| 5% | 77 | 10/10 | 9,290 s | 256 |
| 10% | 73 | 10/10 | 9,139 s | 256 |
| 15% | 69 | 9/10 | 9,419 s | 256 |
| 20% | 65 | 10/10 | 8,791 s | 256 |
| 25% | 61 | 10/10 | 8,700 s | 256 |

Zelfs een kleinere reserve kan een duurder meetmoment vermijden. De geparkeerde fiets is op sommige frames wel herkenbaar en op andere nauwelijks. Meer aanvragen garanderen dus geen extra treffer. Voor een keuze op een robot zijn langere, apart gehouden opnamen met wisselende starttijd en metingen op het bord nodig.

## Opnieuw uitvoeren

Na installatie van de [videolaag](../vision/README.md), vanaf de projectmap.

```bash
python3 demo.py vision-setup --sample
OPENBLAS_NUM_THREADS=1 python3 demo.py forecast-bench --videos --repeats 3 --seeds 7 11 23 42 91 --record results/forecast.json.gz
OPENBLAS_NUM_THREADS=1 python3 -m optimus_grid.rig.sensitivity
python3 demo.py watch results/assets/vtest.avi --predict --tiles 12 --hz 5 --open
python3 demo.py stress --predict --native --frames 60 --delay-ms 500
```

Zonder `--videos` werkt de 3D-proef zonder gedownloade gewichten of opnamen. De rapporten belanden in `results/forecast.json` en `results/sensitivity.json`. Voor een gewijzigde browseropname verwijs je `--record` naar `web/forecast.json.gz`. De meegeleverde RTL-herhaling staat in `web/interrupts.json`. De [hardwarehandleiding](../../hardware/README.md) beschrijft het vernieuwen en de beperkingen.
