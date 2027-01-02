# Uitgevoerde referentieproeven

Deze resultaten horen bij versie **0.2.0** van het lab. Ze zijn werkelijk uitgevoerd op de meegeleverde synthetische scenario’s en MP4-bestanden. De hoofdstrategie is `sentinel`: volledige invoer, een vroege aandachtslaag, een bijgehouden beeldmodel en herkenning uitsluitend uit dat model.

## Reproduceren

```bash
python3 demo.py benchmark --seeds 1 2 3 --json results/benchmark.json --csv results/benchmark.csv
python3 demo.py video-tests --output results/video-tests --seed 7 --frames 120
```

De eerste opdracht heeft alleen Python nodig. Voor de tweede zijn ook FFmpeg en FFprobe met de libx264-encoder nodig.

## Numerieke benchmark

Instellingen: zeven scenario’s, seeds 1, 2 en 3, 180 frames per proef, 30×20 cellen, 50 ms gesimuleerde tijd per frame, rasterafstand 3, tegels van 6×6, verschilgrens 0,18, urgentiegrens 0,5 en volledige hercontrole na 30 frames. Iedere strategie verwerkt dezelfde 3.780 waarnemingen met in totaal 18 objectgebeurtenissen.

| Strategie | Gevonden events | Gemist | Detectoraanroepen | Deel van cellen door detector verwerkt |
| --- | ---: | ---: | ---: | ---: |
| Volledig beeld + aandachtslaag | 18/18 | 0 | 309 | 3.71% |
| Volledige analyse | 18/18 | 0 | 3,780 | 100.00% |
| Dichte vergelijking | 18/18 | 0 | 453 | 11.98% |
| Vast raster | 9/18 | 9 | 312 | 8.25% |
| Verschuivend raster | 15/18 | 3 | 382 | 10.11% |
| Voorspellend + adaptief | 15/18 | 3 | 304 | 8.04% |

Het aandeel in de laatste kolom is opgeteld over alle frames. De aandachtslaag zelf controleert bij sentinel het volledige logische beeld; 3,71% betekent dus **niet** dat slechts 3,71% van de invoer is bekeken. Het gaat om het gebied dat na de voorselectie door de afzonderlijke detector is verwerkt.

Sentinel vraagt in deze proef 309 detectoranalyses aan tegenover 3780 bij steeds volledig analyseren. Alle 18 gebeurtenissen zijn door de aandachtslaag geselecteerd en door de detector gevonden in hun eerste zichtbare simulatieframe. Dat is geen fysieke nulmillisecondenlatency: de camera-opname, overdracht en scheduling zijn hier geen gemeten real-time keten.

Het vaste raster is in deze benchmark goedkoop, maar mist negen gebeurtenissen. De twee verschuivende strategieën missen er ieder drie. De mediaan van alleen gevonden gebeurtenissen kan daardoor misleidend gunstig lijken; gemiste events blijven apart staan en krijgen geen verzonnen detectievertraging.

### Kosten en gemeten tijd

Met de expliciete aannames van 0,5 microseconde per vergelijking en 10 ms per detectorbatch komt het sentinel-kostenmodel uit op 4217.70 ms tegenover 37800.00 ms voor de volledige referentie (88.84% lager). Een kleine ROI krijgt dezelfde aangenomen batchprijs als een volledig beeld. Er is geen fictieve lineaire versnelling voor uitsneden ingerekend.

Dit model omvat geen echte neurale inferentie, alle geheugen- en modelupdatekosten, sensoroverdracht of energie. De afzonderlijke gemeten Python-rekentijd omvat wel de lokale uitvoering van de strategie, modelupdates en synthetische detector. Daardoor kunnen de gemeten rangorde en de rangorde van het kostenmodel verschillen.

De opgenomen run is uitgevoerd met Python 3.12.16 op x86_64. De hoogste gemeten aandachtslaag-P99 van de 21 losse sentinel-runs was 2.115 ms. Dit is een maximum van per-run P99’s, geen gepoolde P99. Het betreft 600 cellen op deze uitvoeromgeving en is geen prestatieclaim voor een Radxa, Raspberry Pi, Hailo, HD-camera of robot.

Bronbestanden: [benchmark-baseline.json](benchmark-baseline.json) en [benchmark-baseline.csv](benchmark-baseline.csv). De JSON bewaart configuraties, resultaten per proef en eventvertragingen; de CSV bevat één rij per strategie per proef.

## Werkelijke MP4-rondreis

Er zijn drie eigen, stille testanimaties gemaakt. Iedere animatie is opgeslagen als H.264 MP4, vervolgens weer gedecodeerd, en uitsluitend die gedecodeerde beeldwaarden vormen de invoer voor de gerapporteerde videotest. De oorspronkelijke gebeurtenismaskers zijn alleen beschikbaar voor de beoordelaar.

| Video | Duur / frames | Gevonden events uit het model | Detectoraanroepen | Geanalyseerd aandeel |
| --- | --- | ---: | ---: | ---: |
| [transient.mp4](video-tests/transient.mp4) | 6 s / 120 | 1/1 | 6 | 3.43% |
| [crossing.mp4](video-tests/crossing.mp4) | 6 s / 120 | 1/1 | 32 | 5.18% |
| [mixed.mp4](video-tests/mixed.mp4) | 6 s / 120 | 3/3 | 35 | 5.38% |

De korte verschijning duurt twee frames (100 ms bij 20 fps). De gemengde proef bevat daarnaast beweging, een blijvend object en veranderende belichting. In de drie gedecodeerde clips zijn alle vijf ingeplande gebeurtenissen in hun eerste zichtbare frame gevonden.

De beelden zijn 360×240 pixels en komen uit een logisch raster van 30×20. Bij teruglezen worden alle pixels per oorspronkelijk rastervak gemiddeld. Daardoor wordt de werkelijk gecomprimeerde video getest, inclusief kwantisatie en codecafwijkingen. Die reconstructie is geschikt voor deze vergrote rasteranimaties; het is geen algemene camera-adapter. Bij echte beelden kan een gemiddelde een object kleiner dan een rastervak verbergen. Het behoud van zulke details moet vóór resolutiereductie afzonderlijk worden ontworpen en getest.

Het rapport [video-tests/report.json](video-tests/report.json) bevat codecs, aantallen gedecodeerde frames, pixelafwijkingen, bron- en decode-resultaten, modelbron en eventuitkomsten. Zie [Videotests](video-tests.md) voor de precieze verwerking.

## Wat de tests verder bewijzen

- De herkenner van sentinel ontvangt de gepubliceerde modelsnapshot; een test controleert dat dit niet de camerabuffer is.
- Een cameraverandering buiten bijgewerkte tegels komt niet rechtstreeks in de modelsnapshot terecht.
- Kleine opeenvolgende veranderingen kunnen oplopen tegenover het bewaarde model en zo alsnog aandacht trekken.
- Het aandachtssignaal bereikt zijn callback vóór de detectoraanroep; het blijft afgegeven wanneer de daaropvolgende detector een fout geeft.
- Regelmatige lokale analyses stellen een geplande volledige modelverversing niet uit.
- Een aandachtssignaal wordt nooit automatisch als herkenningssucces geteld.

Deze gecontroleerde proeven ondersteunen de werking van de demonstrator. Ze bewijzen geen algemene objectherkenning, veiligheidsniveau, onafhankelijk draaiende hardware-interrupt of gegarandeerde reactietijd. Daarvoor zijn echte sensorbeelden, een werkelijk herkenningsmodel en metingen van de gehele keten nodig.
