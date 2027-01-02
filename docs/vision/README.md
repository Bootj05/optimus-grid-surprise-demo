# Videolab · versie 0.4

**Nieuw in 0.4.** Gebruik `python demo.py watch --motion --open` voor bewegingscorrectie en de tab **Sporen**. Met `--feedback` in plaats van `--motion` vraagt de tracker zelf ook hercontroles aan. Beide opties zijn beschikbaar bij `stress`. Bij `vision-bench --motion` wordt uitsluitend de rastervergelijking gecorrigeerd. De standaardroute en de volgende opgenomen metingen komen uit 0.3. De [aparte 0.4-proeven](../motion/README.md) beschrijven nieuwe metingen met echte en gesimuleerde beelden.

**De concrete vraag is of de aandacht kan doorwerken als de objectherkenner achterloopt.** De linkerhelft toont de camera met gemeten afwijkingen. Rechts staat de beeldversie waaruit het laatste herkenningsresultaat afkomstig is. De stippenlijn rond een object betekent dat ten minste één tegel onder dat kader sindsdien veranderde.

## Probeer de proef van 100 ms

Start in de projectmap met `python3 demo.py serve` en open [het videolab](http://127.0.0.1:8765/watch). Hiervoor volstaat Python 3.10 of hoger. Voor één los HTML-bestand volstaat `python3 -m optimus_grid.vision.export`. Open daarna `results/Optimus-Grid.html` in een browser.

1. Kies **100 ms in beeld** en **+500 ms**. Klik op **Naar de verschijning**. In frame 3 verschijnen twee extra voetgangers rechts.
2. Bekijk **Beeldmodel**. Beide voetgangers zijn al in het geheugen opgenomen. Ga twee frames verder. Ze zijn weer weg.
3. Kies **Herkenning** en **Naar de uitkomst**. In de gebundelde vertraagde run verschijnt het resultaat bij frame 22. Het hoort bij frame 3. Beide personen zijn toen terecht als historisch gemarkeerd.
4. Kies **Normaal** en opnieuw **Naar de uitkomst**. Dezelfde herkenning was in deze run beschikbaar bij frame 4.

Dit is een gecontroleerde montage. [record.py](../../optimus_grid/vision/record.py) neemt frame 0 van de OpenCV-opname als achtergrond en plaatst in twee frames een uitsnede uit frame 42 op dezelfde beeldcoördinaten. Het bestand wordt met FFV1 gecodeerd op 20 fps en opnieuw gedecodeerd. De gebeurtenis duurt twee beelden. Het raster en de herkenner krijgen geen informatie over begin, positie of duur.

De keuzelijst **Kruispunt** toont de eerste zestig opeenvolgende frames van de onbewerkte opname op 10 fps. De twee standen spelen eerder gemeten runs af. Tijdens de opname controleert de exporteur of de verkleinde camerabeelden en modelvoorbeelden per frame gelijk zijn tussen de runs. De GIF in de hoofdmap toont het dashboard op halve beeldfrequentie bij de oorspronkelijke duur.

## Zelf verwerken

Gebruik bij voorkeur een aparte Python 3.12-omgeving. De extra installatie is alleen nodig om een nieuwe analyse te draaien. Bij gebruik zonder voorbeeldvideo's kun je `--sample` weglaten.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-vision.txt
python demo.py vision-setup --sample
python demo.py watch --open
```

De installatie haalt gewichten en twee voorbeeldvideo's op. De controles op grootte en SHA-256 staan in [assets.py](../../optimus_grid/vision/assets.py). Bestaande bestanden met een andere inhoud worden geweigerd. De verwerking daarna is lokaal. De live server luistert op de lokale computer en leest alleen het bestand dat je op de opdrachtregel kiest.

```bash
python demo.py watch results/assets/bikes.mp4 --frames 160 --open
python demo.py watch mijn-video.mp4 --frames 900 --open
```

**Normaal** en **+500 ms** starten bij een draaiende proef een nieuwe verwerking vanaf het begin. De tweede stand voegt per opdracht 500 ms wachttijd toe. De werkelijke tijd tot een resultaat omvat ook wachten in de rij en inferentie. De proef eindigt na de gevraagde limiet of het einde van het bestand. De standaardlimiet bij `watch` is 795 frames. Eén bestand houdt dezelfde resolutie, maximaal 4.194.304 pixels per frame.

## Datastroom

```mermaid
flowchart TD
    C["Volledig gedecodeerd beeld"] --> A["Vergelijk elke pixel"]
    M["Beeldmodel en tegelrevisies"] --> A
    A --> E["Vroeg ruimtelijk signaal"]
    A --> U["Selectie en verversing"]
    C --> U
    U --> M
    M --> S["Onveranderlijke snapshot"]
    S --> Q["Twee beschermde plaatsen en één actuele"]
    Q --> D["NanoDet op een eigen thread"]
    D --> R["Kader met brontijd en geldigheid"]
    M --> R
```

Elke kleurpixel wordt eerst vergeleken met de laatste modelinhoud. Nieuw beeld komt binnen in BGR. De volledige vergelijking gaat vooraf aan verkleining. Per pixel telt het grootste absolute kanaalverschil. In een tegel van 24 × 24 pixels activeren vier verschillen vanaf 38 of één verschil vanaf 128 de update. Voor tegels met minder dan vier pixels volstaat bij de lage grens de hele tegel. Vier verschillen vanaf 128 leveren sterk contrast op. Er is een nieuwe uitschieter (`onset`) zodra dat gebeurt buiten de actieve tegels van het vorige beeld en hun directe buren.

De hoofdthread verwerkt ook de modelupdates. De tegelrand eromheen gaat mee voor context. De selectie omvat alle tegels waarvan de laatste import minstens 1.200 ms oud is. Bij opstarten of vanaf 60% geselecteerde tegels volgt een hele verversing. De teller van een tegel gaat alleen omhoog als de geïmporteerde inhoud echt verandert. De standaardroute gebruikt geen schatting van camerabeweging of diepte. Een draaiende camera, lichtflits of harde overgang kan veel werk veroorzaken.

Een nieuwe uitschieter of het eerste beeld geeft onmiddellijk een aanvraag. Andere wijzigingen blijven openstaan tot 300 ms na de laatste aanvraag. In een rustige scène volgt na 1.000 ms alsnog een aanvraag. Het beeldmodel kan intussen zonder inferentie worden ververst. Alle intervallen volgen de mediatijd. OpenCV levert de presentatietijd na decodering. Bij ontbrekende of niet-oplopende waarden gebruikt de lezer, indien beschikbaar, de framerate en telt de schatting mee in `estimated_timestamps`.

## Wat gebeurt er onder belasting?

[worker.py](../../optimus_grid/vision/worker.py) voert de herkenning uit op een eigen thread. De detector leest de volledige modelsnapshot, inclusief onveranderlijke beeldbytes. Alleen de netwerkinvoer wordt geschaald en opgevuld tot 416 × 416. De uitvoering gebruikt [NanoDet-Plus uit OpenCV Zoo](https://github.com/opencv/opencv_zoo/tree/main/models/object_detection_nanodet) met [ONNX Runtime](https://onnxruntime.ai/docs/get-started/with-python.html), één CPU-thread binnen de inferentie, een scoredrempel van 0,50 en onderdrukking van overlappende kaders per klasse bij 0,60. Het getal bij een kader is een detectorscore.

Naast de lopende analyse is er plaats voor twee beschermde opdrachten in volgorde van binnenkomst en één vervangbare opdracht. Opstarten, nieuwe sterke veranderingen en met `--feedback` ook onverwachte terugkeer gebruiken de beschermde plaatsen. Een nieuwe geaccepteerde snapshot vervangt eventueel ouder gewoon werk. Het aantal vervangingen staat in `coalesced`. Een volle beschermde rij weigert de nieuwe beschermde opdracht en verhoogt `overflow`. Een gewone afwijking kan verdwijnen voordat de volgende herkenning wordt ingepland. Deze afspraken geven dus geen garantie dat ieder kort object herkend wordt.

Per resultaat bewaart de meting de bronversie, het frame waarin het resultaat werd opgehaald, de wachttijd en de uitkomst per kader. Als een tegel onder een kader is veranderd, blijft dat kader alleen bij het historische resultaat staan. Andere tegels kunnen intussen vele revisies verder zijn. Ook een ongewijzigd kader bewijst uitsluitend dat de onderliggende modeltegels onveranderd bleven. Context buiten dat gebied kan een volgende classificatie beïnvloeden. In 0.4 tekent de tab **Sporen** een afzonderlijke schatting met de leeftijd van de laatste meting. Bij bewegingscorrectie en lichtcorrectie starten alle tegels een nieuwe revisie.

Een exception in de detector telt als mislukte opdracht. De volgende opdracht kan alsnog draaien. Een definitief vastgelopen detector kan deze thread niet zelf herstarten. Hoofdthread en herkenner delen een computer. De signaalfunctie op de hoofdthread moet kort blijven. Voorvertoningen worden buiten de gemeten rasterstap gecodeerd. Een trage browser mag voorvertoningen missen. De voorvertoningsrij heeft drie plaatsen en telt vervangingen via `skipped_previews`. De laatste acht opgehaalde of nog wachtende workerresultaten worden per poll overgenomen, met verlies vóór zo'n poll in `overwritten_results`.

```bash
python demo.py stress --native --frames 96 --delay-ms 500 --json results/stress.json
python -m optimus_grid.vision.compare_scan
python -m optimus_grid.vision.record
```

De optie `--native` bouwt [scan.cpp](../../optimus_grid/vision/scan.cpp) met de lokale Linux C++17-compiler. Zonder die optie werken `watch`, `stress` en `vision-bench` met OpenCV. De aparte hulpmiddelen `compare_scan` en `record` vereisen C++17. De eerste schrijft de vergelijking naar `results/scan.json`. De tweede vervangt de opgeslagen browserproeven in `web/take.json.gz`. De testvideo die deze opdracht maakt heet `results/assets/pulse.avi`.

### Meetresultaten

In [de vertraagde proef](stress.json) met 96 frames kwamen 31 aanvragen binnen. De worker voltooide 18 analyses en voegde 13 opdrachten samen. Bij 95 frames was er sterk contrast, bij vijf ontstond een nieuwe uitschieter buiten de vorige omgeving. Er gingen geen beschermde opdrachten verloren. De wachtrij bevatte maximaal twee opdrachten.

| Meetpunt | P99 in deze run |
| --- | ---: |
| Van aanlevering van een gedecodeerd beeld tot vergelijkingsresultaat | 37,77 ms |
| Tot gereed beeldmodel, inclusief eventuele snapshot | 46,73 ms |
| Achterstand bij aanlevering ten opzichte van de afspeelklok | 18,28 ms |
| Van aanlevering tot klaar herkenningsresultaat, inclusief rij en 500 ms wachttijd | 1.254,10 ms |

P99 gebruikt de naar boven afgeronde rang. Bij minder dan 100 waarnemingen is dat hier het maximum. Verschillende meetpunten kunnen hun piek in verschillende frames bereiken. Er is geen fysieke camera gemeten.

[De vergelijking van de rasterstap](scan.json) draaide vijf keer de eerste honderd frames met beide implementaties in wisselende volgorde. Alle modelbytes, tegelrevisies, bewaarde tijden, signalen, selecties en aanvragen kwamen overeen.

| Rasterstap, inclusief modelonderhoud | Mediaan | P99 |
| --- | ---: | ---: |
| OpenCV met NumPy | 2,57 ms | 13,98 ms |
| Optionele C++-scan met hetzelfde modelonderhoud | 1,96 ms | 9,19 ms |

De timing sluit compilatie, videodecodering, controle van de uitkomsten en neurale inferentie uit. Het zijn x86_64-metingen. Op een ander apparaat of bij andere belasting kan de volgorde omslaan.

## Zelf de strategieën vergelijken

```bash
python demo.py vision-bench results/assets/vtest.avi --frames 96 --labels docs/vision/crossing.json --native --json results/crossing.json
python demo.py vision-bench results/assets/bikes.mp4 --frames 160 --labels docs/vision/bikes.json --native --json results/bikes.json
```

Gebruik voor eigen clips een JSON-bestand als [crossing.json](crossing.json) met de SHA-256 van het videobestand, een unieke naam, de klasse, de eerste en laatste frame-index vanaf nul en een genormaliseerd vak `[links, boven, rechts, onder]`. Het interval is inclusief. Een detectie telt als de klasse klopt en het centrum van het kader binnen het vak ligt. De labels worden uitsluitend bij de beoordeling gebruikt. Zonder labels blijven de scores leeg. De twee meegeleverde lijsten beschrijven tien handmatig gekozen vensters. Ze geven geen volledige annotatie van alle personen of voertuigen en meten geen precisie, identiteit of alarmfrequentie.

De offline vergelijking leest elk bestand per beleid opnieuw. Dezelfde opgewarmde detector ontvangt steeds een bevroren beeldversie. Het CPU-totaal omvat openen, decoderen, beeldbeheer, kopieën, voorbewerking, inferentie en nabewerking. Voor de **geschatte** tijd tot herkenning gebruiken we een seriële afspeelklok. Elk frame begint op het latere van de presentatietijd en het einde van het vorige frame. Tel daarin de gemeten decodeer- en verwerkingsduur op. De eerste correcte detectie moet binnen `--deadline-ms` na het eerste gelabelde frame klaar zijn, standaard 350 ms. Een late detectie kan inhoudelijk juist zijn en toch de deadline missen. Deze berekening gebruikt geen asynchrone worker. De afzonderlijke stresstest meet de worker rechtstreeks.

### Wat de vergelijking laat zien

Elke timer draait voor alle startfasen van een interval van 2, 3, 4 of 8 frames. Voor iedere timer nemen we de gemiddelde CPU-tijd en het gemiddelde aantal tijdige treffers over die fasen. De beste timer hieronder heeft de hoogste gemiddelde score binnen het CPU-plafond van de rasterproef op dezelfde clip. De werkelijk verbruikte tijden staan ernaast. De selectie is achteraf gedaan en de budgetten zijn niet exact gelijk.

| Opname en rapport | Analyses raster / volledig | Gevonden | Op tijd | CPU raster | Beste timer binnen plafond | Op tijd gemiddeld | CPU timer |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| [Kruispunt 1](crossing-results.json) | 31 / 96 | 7/7 | 6/7 | 2,38 s | 3 | 5,33/7 | 2,31 s |
| [Kruispunt 2](crossing-repeat.json) | 31 / 96 | 7/7 | 6/7 | 2,37 s | 4 | 4,75/7 | 1,31 s |
| [Fietsen 1](bikes-results.json) | 26 / 160 | 3/3 | 3/3 | 1,61 s | 8 | 2,50/3 | 1,29 s |
| [Fietsen 2](bikes-repeat.json) | 26 / 160 | 3/3 | 2/3 | 2,16 s | 8 | 2,38/3 | 1,25 s |

Beide meetseries draaiden op x86_64 met Python 3.12.16, OpenCV 4.12.0, ONNX Runtime 1.22.1 en de native scan. De eerste reeks gebruikte de vooraf aanwezige NumPy 2.3.5. De tweede gebruikte NumPy 2.2.6 volgens het installatiebestand. Het zijn losse runs op een gedeelde machine. De verschillen kunnen ook door belasting en volgorde ontstaan. In de tweede fietsproef won de timer op zowel tijdige treffers als CPU-tijd. Een bepaalde timerfase kan aanzienlijk beter of slechter uitvallen dan het gemiddelde.

In beide series vond voortdurend herkennen (`full`) ook alle tien vensters, met 256 analyses tegenover 57 voor `sentinel`. De eenvoudige verschilcontrole (`difference`) activeerde op beide clips elk frame. De variant `fresh` volgt de aanvragen van het raster precies en maakt daarvoor een volledig vers beeldmodel. Ook die vond alle tien vensters. De selectieve invoer ververste 23,16% van de pixels op het kruispunt en 74,64% in de gemonteerde fietsclip. Elke detectoraanroep verwerkt het volledige beeldmodel. Er is hier geen consistente extra snelheidswinst ten opzichte van `fresh` aangetoond.

Deze kleine verzameling is bedoeld voor regressies en voor het vinden van zwakke plekken. De metingen ondersteunen de scheiding tussen aandacht en herkenning. Ze zeggen weinig over andere camera's, daadwerkelijke energie, fysieke reactietijden of veiligheid van een robot.

## Herkomst

- [OpenCV Zoo, NanoDet-Plus 1.5× 416](https://github.com/opencv/opencv_zoo/tree/main/models/object_detection_nanodet) voor de model- en voorbewerkingsspecificatie. De [modelmap is Apache-2.0](https://github.com/opencv/opencv_zoo/blob/main/models/object_detection_nanodet/LICENSE). De gewichten worden apart opgehaald.
- [OpenCV vtest.avi](https://github.com/opencv/opencv/blob/4.x/samples/data/vtest.avi) voor de voetgangers, de afgeleide kleine voorbeeldweergaven, montageproef en dashboardanimatie.
- [scikit-video bikes.mp4](https://github.com/scikit-video/scikit-video/blob/master/skvideo/datasets/data/bikes.mp4) voor de tweede benchmark. [De drie fietsvensters](bikes.json) zijn handmatig gekozen.
