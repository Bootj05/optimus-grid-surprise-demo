# Ontwikkelen

## Voorspeller en hardware

Draai `python3 -m unittest tests.test_forecast tests.test_rtl -v` voor de [0.5-proeven](forecast/README.md). De Python 3.12-taak installeert Verilator en Yosys, controleert de [RTL-kern](../hardware/README.md) en draait de willekeurige pixeltest. Voor de drie volledige hardwarescènes gebruik je `python3 -m hardware.check` en vervang je na controle `web/interrupts.json` door `results/rtl.json`. Voor een nieuwe preview draait `python3 -m tests.capture_motion --forecast` de zelfstandige HTML met Chromium en FFmpeg.

## Bewegingslab

De [meetopzet](motion/README.md) beschrijft de afgescheiden 3D-generator, beoordelaar en videovergelijking. De generator deelt alleen beeldpixels en presentatietijd met `Observer.step`. Een waarnemer houdt zijn eigen toestand bij. Houd de twee camerastandpunten en de testlabels gescheiden.

Met `python -m unittest tests.test_motion -v` controleer je de opgenomen proef en, met de videopakketten, ook de actuele berekening. De matrix in CI heeft één volledige configuratie met OpenCV, ONNX Runtime, FFmpeg en Chromium. De standaardbibliotheek kan de opgeslagen herhaling zonder die afhankelijkheden afspelen.

## Videolab

Zie de [reproduceerbare videoproeven](vision/README.md). De module `optimus_grid/vision` bevat de lezer, kleurvergelijking, modelbeheer, C++-kern, inferentieworker, CPU-detector, stresstest en timervergelijking. De gewone simulator en de HTML-export importeren die extra pakketten pas voor een nieuwe analyse.

De 3.12-taak installeert ook de optionele videopakketten en Playwright, haalt de gecontroleerde voorbeelden op en test de browser. Voor lokaal gebruik kun je na installatie van de videolaag `python -m pip install playwright` en `python -m playwright install chromium` uitvoeren. Start vervolgens `python -m tests.browser_check` of geef `--browser /pad/naar/chrome` mee. De test controleert bediening, veroudering, mobiel formaat en offline afspelen.

## Uitgangspunten

- Python 3.10 of nieuwer; de kern en lokale server gebruiken de standaardbibliotheek.
- De browser werkt zonder externe scripts, lettertypen of CDN.
- Wereld, strategie en beoordeling blijven afzonderlijke verantwoordelijkheden.
- De browser toont Python-resultaten en bevat geen tweede implementatie van de algoritmen.

## Lokaal werken

Voer opdrachten uit vanuit de hoofdmap van de repository.

```bash
python3 -m unittest discover -s tests -v
python3 demo.py
python3 demo.py serve
```

Open bij de laatste opdracht het getoonde adres. De server is bedoeld voor lokale experimenten, niet als gehoste dienst. Stop hem met `Ctrl+C`.

Herstart de server na wijzigingen aan Python-code; de server laadt modules niet automatisch opnieuw.

Voor een aanvullende interfacecontrole:

```bash
node tests/web_smoke.cjs
```

Deze optionele controle vereist Node.js 18 of nieuwer, zonder npm-pakketten. Ze start zelf een verse Python-server op een vrije poort en controleert API, modelweergavestatus, bediening, foutafhandeling en JSON-import/export met een lichte DOM-simulatie. Ze vervangt geen test van werkelijk tekenen, toegankelijkheid of mobiele weergave in een browser.

Controleer na een wijziging ook een export:

```bash
python3 demo.py benchmark --seeds 1 2 3 --json results/benchmark.json --csv results/benchmark.csv
python3 demo.py replay --scenario mixed --seed 7 --json results/replay.json
```

## Waar staat wat?

| Bestand of map | Verantwoordelijkheid |
| --- | --- |
| [`demo.py`](../demo.py) | Korte CLI-ingang |
| [`optimus_grid/core.py`](../optimus_grid/core.py) | Configuratie, datacontracten en gevalideerde rasterhulpen |
| [`optimus_grid/scenarios.py`](../optimus_grid/scenarios.py) | Onafhankelijke, seeded wereld en gebeurtenislabels |
| [`optimus_grid/attention.py`](../optimus_grid/attention.py) | Volledige beeldcontrole, geselecteerde regio's en vroege aandachtssignalen |
| [`optimus_grid/model.py`](../optimus_grid/model.py) | Onderhouden beeldmodel, snapshots, versies en ouderdom |
| [`optimus_grid/strategies.py`](../optimus_grid/strategies.py) | Waarnemingsbeleid en synthetische detector |
| [`optimus_grid/experiment.py`](../optimus_grid/experiment.py) | Gelijke invoer aanbieden, scoren en aggregeren |
| [`optimus_grid/cli.py`](../optimus_grid/cli.py) | Argumenten, consoleuitvoer en atomische exports |
| [`optimus_grid/server.py`](../optimus_grid/server.py) | Lokale HTTP-server en invoergrenzen |
| [`optimus_grid/video_tests.py`](../optimus_grid/video_tests.py) | Optionele MP4-encode/decodeproef op dezelfde modelketen |
| [Bewegingscorrectie](../optimus_grid/vision/motion.py) | Model naar huidige cameracoördinaten, belichting en geldigheid |
| [Sporen](../optimus_grid/vision/tracks.py) | Associatie op brontijd, voorspellen en extra controles |
| [3D-opstelling](../optimus_grid/rig/) | Gescheiden camerabeelden, vormdetector, evaluatie en NanoDet-vergelijking |
| [`web/`](../web/) | Offline interface en Canvas-weergave |
| [`tests/`](../tests/) | Regressie- en integratietests |

De GitHub Actions-workflow is ingesteld voor Python 3.10, 3.12 en 3.13. De Python 3.12-taak installeert FFmpeg en voert daardoor ook de echte MP4-encode/decode-tests uit; de aanvullende DOM/API-interfacecontrole draait in dezelfde taak. De andere versies mogen de optionele codec-tests overslaan wanneer de hulpmiddelen ontbreken. Een geconfigureerde workflow is nog geen bewijs van een geslaagde run; bekijk de checks bij de betreffende commit.

## Lokale API en uitvoerformaat

De standaardserver luistert op `127.0.0.1:8765`. Een andere poort kies je met `python3 demo.py serve --port 8766`.

| GET-endpoint | Uitvoer |
| --- | --- |
| `/motion` | Vier opgenomen bewegingsproeven met tijdlijn en onafhankelijke controlecamera |
| `/rig.json` | Gecomprimeerde opnamen, camerabeelden en uitkomsten voor `/motion` |
| `/watch` | Opgenomen videoproeven bij `serve` of nieuwe verwerking bij `watch` |
| `/api/watch-info` | Actieve modus, videonaam en gebruik van de C++-kern |
| `/api/watch?delay=500` | Eén actieve NDJSON-stream bij `watch`, met 0 of 500 ms extra wachttijd |
| `/api/health` | Beschikbaarheid en versie |
| `/api/catalog` | Versie, standaardconfiguratie, scenario's en strategieën |
| `/api/run?scenario=mixed&seed=7&frames=180` | Volledig experiment met framehistorie |

Queryparameters gebruiken de Python-veldnamen, bijvoorbeeld `refresh_frames` en `heavy_cost_ms`. Onbekende, dubbele en ongeldige parameters worden afgewezen. De server rekent één experiment tegelijk uit; een gelijktijdige tweede aanvraag krijgt HTTP 503 en kan na afronding opnieuw worden aangeboden.

De browser-API begrenst een run tot maximaal 360 frames, een raster van maximaal 64×48 en maximaal 216.000 cel-frames. De drie grenzen gelden tegelijk. Voor grotere experimenten gebruik je de CLI. Ook die valideert de configuratie: maximaal 128×128, 5.000 frames en 8.000.000 cel-frames per run; een CLI-benchmark heeft bovendien een totale grens van 100.000.000 cel-frames.

**Open replay** leest een experiment-JSON lokaal in de browser, zonder het bestand naar de server te uploaden. De import heeft afzonderlijke grenzen: maximaal 64 MiB, 1.000 frames, afmetingen tot 128 per as en 1.000.000 cel-frames. Alle grenzen gelden tegelijk. Een benchmarkbestand zonder framehistorie wordt afgewezen. Maak een geschikte export met `python3 demo.py replay --json results/replay.json`.

JSON gebruikt `schema_version: 1`. Een experiment bevat `config`, `scenario`, `strategies`, `summary` en `events`; `frames` is gevuld bij een replay of API-run. Een benchmark bevat `base_config`, `seeds`, `scenarios`, `runs` en `aggregate`. De JSON-velden met `processing` zijn werkelijk gemeten en kunnen tussen identieke runs verschillen. Bewaar bij verwerking ook `version` en de configuratie.

Een beslissing bevat voor `sentinel` ook `attention` met `level`, `urgent`, `regions`, `processing_ms` en `reason`. Regio's bevatten coördinaten, afmetingen, maximale afwijking en aantal gewijzigde cellen. `analysis_scope` is `none`, `regions` of `full`; `analysis_cell_count` telt de daadwerkelijk door de detector geanalyseerde cellen. De aandachtsscores en de detectoruitvoer blijven afzonderlijk.

De modelroute is zichtbaar in `model_values`, `model_version`, `model_updated_cells`, `model_max_age_frames` en `analysis_source`. Bij `sentinel` is de bron `visual_model`; bij de vijf directe-beeldreferenties is zij `observation`. Een nieuwe native backend moet die scheiding behouden, ook wanneer zijn interne geheugenrepresentatie verandert.

## De aandachtslaag los gebruiken

`FullFieldAttention.process(observation)` werkt zonder objectdetector en kan in deze zelfstandige vorm het vorige frame als referentie gebruiken. `SentinelStrategy` levert daarentegen zijn modelreferentie aan, onderhoudt het model en accepteert een `attention_sink`. Bij een melding wordt die sink aangeroepen vóór de detector. Die detector leest vervolgens de modelsnapshot. Dit is een synchrone callback; een blokkerende sink vertraagt de daaropvolgende verwerking. Voor echte onafhankelijke of tijdkritische taakonderbreking is een afzonderlijk uitvoeringsontwerp nodig.

Een volledig uitvoerbaar voorbeeld vanuit de repository:

```bash
python3 - <<'PY'
from optimus_grid.core import Config
from optimus_grid.scenarios import generate_scenario
from optimus_grid.strategies import SentinelStrategy

config = Config(scenario="blind_spot", frames=40, seed=7)

def receive_attention(signal):
    regions = [(r.x, r.y, r.width, r.height) for r in signal.regions]
    print("Aandacht vóór analyse:", signal.level, regions)

strategy = SentinelStrategy(config, attention_sink=receive_attention)
for frame in generate_scenario(config):
    decision = strategy.process(frame.observation)
    if decision.escalated:
        print("Analyse:", frame.observation.index,
              decision.analysis_source, decision.analysis_scope,
              len(decision.detections), "detecties")
PY
```

Deze callback ontvangt alleen het aandachtssignaal. Gebeurtenislabels horen uitsluitend in de aparte evaluatie; de strategie krijgt hier alleen `frame.observation`.

## Een strategie toevoegen

Gebruik dezelfde waarnemingen als de bestaande strategieën. Geef een strategie geen toegang tot toekomstige frames, gebeurtenislabels of de interne generator van de wereld. Houd alle eigen toestand per strategie-instantie bij.

Registreer het daadwerkelijke aantal controles, detectoraanroepen en geanalyseerde cellen. Laat de evaluator de detecties beoordelen. Houd vroege aandachtssignalen afzonderlijk van die detecties. Definieer bij nieuwe statistieken eerst de noemer en de omgang met lege runs en gemiste gebeurtenissen.

Voeg de strategie toe aan de catalogus, terminaluitvoer en relevante documentatie. Controleer dat de browser de nieuwe strategie kan selecteren en dat export en terminal dezelfde uitkomsten beschrijven.

## Een scenario toevoegen

Maak de wereld deterministisch voor dezelfde configuratie en seed. Gebeurtenissen moeten hun eigen begin, duur en zichtbare locaties hebben. Ze mogen niet verdwijnen omdat een strategie ze mist of zijn verwachting bijwerkt.

Kies minstens één duidelijk resultaat dat je onafhankelijk van de implementatie kunt voorspellen. Voorbeelden zijn een object op een nooit bezocht punt of een gebeurtenis die slechts één frame zichtbaar is. Leg die verwachting in een regressietest vast.

## Wat goede tests hier controleren

- Dekking en blinde vlekken, ook bij niet-deelbare rasterafmetingen.
- Verschil tussen “nog nooit gevonden” en “in dit frame bevestigd”.
- Afzonderlijke toevals- en modeltoestand per run.
- Geldige vorm en uitlijning van waarnemingen en meetpunten.
- Gedrag bij nul gebeurtenissen, geen detecties en ongeldige invoer.
- De scheiding tussen simulatietijd, werkelijke verwerkingstijd en modelkosten.

Gebruik voor vergelijkingen van detecties en werklast exacte, deterministische verwachtingen. Gebruik geen harde millisecondegrens als algemene test voor Python-prestaties: die hangt af van de machine en haar belasting.

## Documentatie bijwerken

Een nieuwe standaardwaarde of metric is ook een documentatiewijziging. Controleer de opdrachten in de README, de strategietabel in [Architectuur](architecture.md), de definities in [Metrics](metrics.md) en de [Changelog](../CHANGELOG.md). Beschrijf toekomstige hardwareondersteuning pas als geïmplementeerd nadat de benodigde adapter en een controleerbaar resultaat aanwezig zijn.
