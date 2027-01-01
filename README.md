# Optimus Grid — Predictive Vision Lab

**Can a robot notice a 100 ms event while its detector is busy for 500 ms?** Optimus Grid compares every pixel against visual memory and dispatches immutable snapshots to a separate NanoDet worker. In a controlled replay, two pedestrians appeared in frames 3 and 4. The detector reported them at frame 22. The display kept the original timestamp and flagged both boxes as historical.

![Camera and attention on the left, last recognised model snapshot on the right](docs/vision/preview.gif)

**Try it in under a minute.** Run `python3 demo.py serve` and open [the video lab](http://127.0.0.1:8765/watch). Choose **100 ms in beeld** → **+500 ms** → **Naar de uitkomst**. Switch to **Normaal** and jump to the result again. The included replays need only Python 3.10+ and a browser. [Methods, full measurements and limitations](docs/vision/README.md).

## Wat de proef laat zien

Het raster vergelijkt ieder beeld op volledige resolutie met een bijgehouden beeldmodel. Bij een plotselinge verandering bewaart het een vaste beeldversie voor de herkenner. Terwijl die bezig is, loopt de waarneming door. De rechterkant van het videolab toont ook hoe oud de gevonden objecten zijn.

Op twee korte opnamen vond de aandachtsroute alle tien handmatig gemarkeerde gebeurtenissen met **57 detectoraanroepen op 256 frames**. De referentie die elk frame analyseerde vond ze ook. Bij een herhaling op de fietsopname haalde een eenvoudige timer gemiddeld meer treffers binnen 350 ms met minder CPU-tijd. Zie [videoresultaten en timervergelijking](docs/vision/README.md). De demonstrator werkt op een CPU, stuurt geen fysieke robot aan en is onafhankelijk van Tesla.

## Videolab zonder installatie

Maak een zelfstandig afspeelbaar bestand met `python3 -m optimus_grid.vision.export` en open `results/Optimus-Grid.html`. Het bevat twee opgenomen proeven in twee standen. Bij **Kruispunt** zie je beweging in een echte opname. Bij **100 ms in beeld** verschijnen twee personen in een montage van twee frames. De beelden komen uit [OpenCV](https://github.com/opencv/opencv/blob/4.x/samples/data/vtest.avi).

## Eigen videobestanden verwerken met NanoDet

Voer deze opdrachten uit in de projectmap op Linux met Python 3.12. De derde en vierde stap halen de pakketten, gecontroleerde gewichten en voorbeeldvideo’s op.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-vision.txt
python demo.py vision-setup --sample
python demo.py watch --open
```

Vervang de laatste opdracht door `python demo.py watch mijn-video.mp4 --open` voor een eigen opname. Met `--native` gebruikt de scanner een lokale Linux C++17-compiler. [Stresstest, benchmarks en volledige handleiding](docs/vision/README.md).

## Rastersimulator

### Binnen een minuut starten

Benodigd: **Python 3.10 of nieuwer** en een browser. Geen externe Python-pakketten, npm, account of API-sleutel nodig.

De simulator gebruikt een synthetische helderheidsdetector in een numerieke 2D-wereld en toont die als een draaibaar raster. Hiermee vergelijk je zes strategieën onder gecontroleerde omstandigheden. De C++-uitbreiding werkt in het aparte videolab.

Voer vanuit deze repository uit:

```bash
python3 demo.py serve
```

Open [http://127.0.0.1:8765](http://127.0.0.1:8765). Met `python3 demo.py serve --open` opent ook de standaardbrowser. Stop de server met `Ctrl+C`.

Alleen de terminal gebruiken:

```bash
python3 demo.py
```

Op Windows kun je `python3` vervangen door `py`.

### In de browser

1. Kies een scenario en seed en klik op **Experiment uitvoeren**.
2. Selecteer een strategie boven het beeld of in de vergelijkingstabel.
3. Speel de frames af, stap één frame verder of versleep de tijdlijn.
4. Wissel tussen **Camerabeeld**, **Beeldmodel**, **Verwachting** en **Afwijking**. Het beeldmodel is beschikbaar voor de hoofdstrategie. Sleep het beeld om te draaien en scroll om te zoomen.
5. Gebruik **Export JSON** om het hele experiment, inclusief framehistorie, te bewaren.
6. Laad een eerder geëxporteerd experiment met **Open replay**. Een CLI-replay werkt ook; een benchmarkrapport bevat geen afspeelbare frames.

De cijferkaarten en vergelijkingstabel beschrijven het volledige experiment. Het geselecteerde frame verandert alleen de visualisatie. Afspeelsnelheid verandert de berekende uitkomsten niet. De badge voor aandacht toont een vroeg signaal; de afzonderlijke analysebadge laat zien of daarna geen, gerichte of volledige detectoranalyse plaatsvond. De gestippelde kaders tonen geselecteerde aandachtsregio's. Bij de hoofdstrategie toont de bronvermelding welke versie van het beeldmodel de herkenning leest.

### Hoofdroute in de simulator

De strategie **Volledig beeld + aandachtslaag** (`sentinel`) ontvangt alle beeldcellen. Zij vergelijkt het beeld met de modelverwachting, corrigeert bekende eigen beweging en schat een beperkte algemene belichtingsverschuiving. De grootste afwijking per tegel bepaalt welke delen van het beeldmodel nieuwe camerawaarden krijgen; een klein lokaal signaal wordt daardoor niet weggemiddeld in een hele tegel.

Een groot contrastverschil kan al een aandachtssignaal geven voordat de synthetische detector een object heeft herkend. Na de modelupdate leest de detector een snapshot van het beeldmodel: geselecteerde tegels of het hele model bij opstarten, periodieke hercontrole of grootschalige verandering. Het signaal betekent “hier is snel aandacht nodig”, niet dat een werkelijk gevaar is vastgesteld. De demo onderbreekt nog geen fysieke robot of lopende besturingstaak.

## Waarmee je dit vergelijkt

De vijf onderstaande strategieën zijn referenties waarbij de detector direct de actuele beeldwaarden leest. Zo blijft het verschil met herkenning uit het onderhouden beeldmodel zichtbaar.

- **Volledige analyse:** iedere waarneming uitgebreid controleren; de referentiestrategie.
- **Volledige verschilcontrole:** alle cellen vergelijken voordat uitgebreidere analyse start.
- **Vast raster:** steeds dezelfde meetpunten; kleine veranderingen kunnen ertussen vallen.
- **Verschuivend raster:** de meetpunten verplaatsen tussen opeenvolgende waarnemingen.
- **Voorspellend en adaptief:** de verwachting aanpassen aan camerabeweging en extra aandacht geven aan waargenomen afwijkingen.

De wereld ontstaat uit een vaste seed en ontwikkelt zich onafhankelijk van de detector. Iedere strategie krijgt dezelfde waarnemingen. De beoordelaar gebruikt afzonderlijke gebeurtenislabels; die labels zijn geen invoer voor de strategieën.

## Experimenten bewaren

Een vergelijking met meerdere seeds naar JSON en CSV schrijven:

```bash
python3 demo.py benchmark --seeds 1 2 3 --json results/benchmark.json --csv results/benchmark.csv
```

De volledige framehistorie exporteren:

```bash
python3 demo.py replay --scenario mixed --seed 7 --json results/replay.json
```

De JSON-export bevat de configuratie, metrics en gebeurtenisresultaten. Bij `replay` bevat hij ook de frames; de benchmark-CSV bevat één rij per strategie per proef. Bestaande bestanden op de gekozen uitvoerpaden worden bij een geslaagde export vervangen. Kies verschillende paden voor JSON en CSV.

## Synthetische MP4-regressietest

Met de optionele systeemprogramma's **FFmpeg en FFprobe** kun je drie eigen, stille testanimaties naar MP4 encoderen, weer decoderen en de gedecodeerde pixels door dezelfde modelketen sturen:

```bash
python3 demo.py video-tests --output results/video-tests --seed 7 --frames 120
```

Dit maakt `transient.mp4`, `crossing.mp4`, `mixed.mp4` en `report.json`. De beelden zijn gegenereerde testpatronen; dit is een controle van de videobestandsketen, geen proef met echte cameraopnamen. De gewone demonstrator heeft FFmpeg niet nodig. Zie [Videoproeven](docs/video-tests.md) voor de werkwijze en beperkingen.

Bekijk alle beschikbare instellingen:

```bash
python3 demo.py --help
python3 demo.py benchmark --help
python3 demo.py replay --help
python3 demo.py serve --help
python3 demo.py video-tests --help
```

## Resultaten correct lezen

Een goed resultaat combineert **gevonden gebeurtenissen, een korte tijd tot aandacht en detectie, en weinig werk in de uitgebreidere analyse**. Lees naast het aantal detectoraanroepen ook hoeveel beeldcellen daarin zijn geanalyseerd. De aandachtslaag blijft het volledige beeld controleren, ook wanneer de detector alleen een klein gebied bekijkt. De kosten per detectoraanroep blijven in het rekenmodel vast; kleinere regio's krijgen geen verzonnen lineaire snelheidswinst.

Gemeten Python-verwerkingstijd en een veronderstelde kostprijs voor uitgebreide analyse zijn afzonderlijke grootheden. De rastersimulator meet geen energieverbruik, neurale inferentietijd of veiligheid van een robot. Ook betekent “geen afwijking gevonden” alleen iets over de daadwerkelijk gecontroleerde punten.

Lees de precieze definities in [Metrics en experimenten](docs/metrics.md).

## Vastgelegd meetvoorbeeld

De meegeleverde benchmark gebruikt alle zeven scenario's, seeds `1 2 3` en de standaardinstellingen: 21 proeven van ieder 180 frames. Vergelijk zowel detectie als de omvang van het werk: één gerichte analyse van een tegel is iets anders dan een analyse van het hele beeld.

In deze vastgelegde proef vindt `sentinel` **18 van de 18 gebeurtenissen**, met **309 detectoraanroepen in 3.780 frames**. De detector verwerkt 3,71% van alle mogelijke cel-frames, terwijl de aandachtslaag het volledige beeld blijft controleren. Dit percentage beschrijft detectorinvoer, geen gemeten snelheids- of energiewinst.

Bekijk de [toelichting op deze benchmark](docs/benchmark-results.md), de [volledige JSON-resultaten](docs/benchmark-baseline.json) en de [CSV per proef](docs/benchmark-baseline.csv). De genoemde aantallen zijn geen uitspraak over echte camerabeelden of robotveiligheid.

## Documentatie

| Onderwerp | Document |
| --- | --- |
| Videolab en NanoDet op CPU | [Videoproef en prestatiemetingen](docs/vision/README.md) |
| Datastroom, modellen en strategieën | [Architectuur](docs/architecture.md) |
| Interpretatie, vergelijking en beperkingen van cijfers | [Metrics en experimenten](docs/metrics.md) |
| Vastgelegde uitkomsten van de standaardbenchmark | [Benchmarkresultaten](docs/benchmark-results.md) |
| Stille MP4-testclips encoderen, decoderen en beoordelen | [Videoproeven](docs/video-tests.md) |
| Tests, code wijzigen en uitbreiden | [Ontwikkelen](docs/development.md) |
| Van synthetisch experiment naar camerabeelden en hardware | [Vervolgstappen](docs/roadmap.md) |
| Wijzigingen ten opzichte van de oorspronkelijke demo | [Changelog](CHANGELOG.md) |

## Tests uitvoeren

```bash
python3 -m unittest discover -s tests -v
```

De tests controleren onder meer beelddekking, de aandachtslaag, blinde vlekken van de sparse referenties, reproduceerbaarheid en de scheiding tussen waarneming en beoordeling. Ze zijn geen certificering voor gebruik met een fysieke robot.

Voor de aanvullende interfacecontrole is Node.js 18 of nieuwer nodig:

```bash
node tests/web_smoke.cjs
```

Deze controle gebruikt de echte lokale API met een lichte DOM-simulatie. Zij controleert bediening en datacontracten; de visuele weergave in een echte browser moet apart worden beoordeeld. Er is geen npm-installatie nodig.

