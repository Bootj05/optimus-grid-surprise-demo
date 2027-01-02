# Metrics en experimenten

Zie [Scenariolab](forecast/README.md) voor de vergelijking op gelijke detectorframes, werkelijk CPU-verbruik en de proef met twee ballen. De [hardwaremeting](../hardware/README.md) telt gesimuleerde klokflanken vanaf het eerste pixelpaar.

Deze definities gelden voor de rastersimulator. In het [bewegingslab](motion/README.md) staan de definities van afdekking, voorspellingsfout, spoorbehoud en vroege signalen. [De metingen van het videolab](vision/README.md) hebben eigen definities voor deadlines, tegelrevisies, wachtrijen en CPU-tijd.

## Een eerlijke vergelijking

Vergelijk strategieën binnen dezelfde run. Zij krijgen dan dezelfde framevolgorde, ruis en gebeurtenissen. Gebruik meerdere seeds en scenario's voor een conclusie die verder gaat dan één voorbeeld.

Een concrete run van deze versie staat in [Benchmarkresultaten](benchmark-results.md), met de onderliggende JSON en CSV. Deze pagina beschrijft hoe je die cijfers moet lezen.

```bash
python3 demo.py benchmark --seeds 1 2 3 --json results/benchmark.json --csv results/benchmark.csv
```

Bewaar de volledige configuratie bij de uitkomsten. De hoeveelheid berekend werk is reproduceerbaar met dezelfde invoer; gemeten verwerkingstijden kunnen wisselen door hardware, Python-versie en andere belasting.

De benchmark bewaart zowel afzonderlijke runs als een totaal per strategie. Totale recall en precisie worden berekend uit opgetelde aantallen, niet uit een ongewogen gemiddelde van percentages. Een run met veel gebeurtenissen weegt dus zwaarder mee dan een run met één gebeurtenis; een run zonder gebeurtenissen voegt geen fictieve recall toe.

`worst_run_processing_p99_ms` is de hoogste p99 van de afzonderlijke runs. Dit is uitdrukkelijk geen gepoolde p99 over alle frames. De afzonderlijke percentielen staan in de per-run-samenvattingen; gebruik een replay-export wanneer je de tijden per frame wilt bekijken.

## Gebeurtenissen en actuele detecties

De evaluator kent de relevante gebeurtenissen in de gegenereerde wereld. Een gebeurtenis is gevonden wanneer een **actuele detectie** overlapt met een op dat moment aanwezig gelabeld deel van die gebeurtenis. Een onthouden of getekend object uit een eerder frame telt niet opnieuw als een verse detectie.

| Grootheid | Betekenis |
| --- | --- |
| Gebeurtenisrecall | Aandeel gebeurtenissen dat minstens één keer wordt gevonden tijdens zijn aanwezigheid |
| Gemiste gebeurtenissen | Gebeurtenissen die tijdens de beoordeelde reeks nooit worden gevonden |
| Recall per gebeurtenisframe | Aandeel momenten met een aanwezige gebeurtenis waarop die gebeurtenis in datzelfde frame wordt gedetecteerd |
| Eerste detectievertraging | Aantal frames tussen het eerste beoordeelde verschijnen en de eerste detectie, maal `dt_ms` |
| Aantal uitgebreide analyses | Hoe vaak de synthetische detector wordt aangeroepen, op geselecteerde regio's of volledig; inclusief frame 0 |
| Zwaar geanalyseerde cellen | Aantal cellen dat daadwerkelijk aan de synthetische detector is aangeboden |
| Gecontroleerde cellen | Werk voor de goedkope verschilcontrole; bij de aandachtslaag betreft dit het volledige beeld en bij de sparse referenties geselecteerde punten |
| Oudste controle | Grootste aantal frames sinds een cel gecontroleerd is; een volledige analyse controleert alle cellen |
| Bijgewerkte modelcellen | Aantal cameracellen dat in dit frame daadwerkelijk is overgenomen in het visuele model |
| Oudste modelinhoud | Grootste aantal frames sinds een modelcel rechtstreeks uit de camera is ververst |
| Aandachtssignalen | Meldingen met niveau `notice` of `urgent`, inclusief de opstartmelding; dit is geen aantal herkende objecten |
| Urgente contrastsignalen | Aandachtssignalen die bovendien aan de ingestelde urgentiedrempel voldoen; dit is geen aantal bewezen gevaren |
| Pixelprecisie | Aandeel uitgegeven detectiecellen dat overeenkomt met de actuele doelobjecten |
| Frames met foutpositieve detecties | Frames waarin minstens één detectiecel buiten alle actuele doelobjecten ligt |
| Analyses zonder doelobject | Uitgebreide analyses in frames zonder gelabeld doelobject; inclusief opstart- en periodieke controles |

De noemer van gebeurtenisrecall is het aantal daadwerkelijk beoordeelde gebeurtenissen. De noemer van recall per gebeurtenisframe is de som van hun zichtbare momenten. Twee gebeurtenissen in hetzelfde frame leveren dus twee beoordelingsmomenten op. Pixelprecisie gebruikt de vereniging van de actuele doelobjectcellen: een overlappende cel wordt niet dubbel geteld.

De beoordeling gebruikt overlappende celmaskers, geen identificatie van afzonderlijke objectinstanties. Wanneer twee gebeurtenismaskers dezelfde cel bevatten, kan één detectiecel beide gebeurtenissen als gevonden laten meetellen. De labels en overlap blijven in de replay zichtbaar; interpreteer deze score niet als bewezen onderscheid tussen twee fysieke objecten.

Een analyse zonder doelobject is niet automatisch nutteloos: een periodieke controle kan juist nodig zijn om te bevestigen dat er niets veranderd is. Zij is ook geen foutpositieve detectie. Een detector kan na een onnodig geactiveerde analyse terecht nul objecten teruggeven.

De ouderdom van een controle maakt weinig bekeken gebieden zichtbaar. Het is geen gekalibreerde kans op een object en geen garantie dat een eerder gecontroleerde cel nog veilig is.

Modelouderdom is een andere grootheid. Bij `sentinel` worden alle cameracellen goedkoop vergeleken, maar alleen geselecteerde delen in het model ververst. De controleouderdom kan dus nul zijn terwijl sommige modelwaarden ouder zijn. `model_version` is een versienummer per verwerkte waarneming, geen teller van uitsluitend directe cameraverversingen.

In een samenvatting is `model_updated_cells` het totaal aantal rechtstreeks overgenomen cameracellen; `model_update_fraction` deelt dit door alle mogelijke cel-frames. `max_model_age_frames` is de hoogste modelouderdom in de reeks. Voorspelde verschuivingen en het kopiëren van buffers kunnen daarnaast rekenwerk kosten zonder als nieuwe cameraverversingen te tellen. De vijf referenties hebben deze modelmetrics niet en rapporteren daarvoor `null`.

`analysis_source` legt de detectorinvoer vast: `visual_model` bij `sentinel` en `observation` bij de referenties. Het verschijnen van een object in het ruwe camerabeeld is bij de hoofdstrategie op zichzelf dus nog geen bewijs dat herkenning het via het model ontvangen heeft.

### Aandacht en detectie worden afzonderlijk beoordeeld

Voor `sentinel` telt de evaluator ook of een geselecteerde aandachtsregio een actueel gebeurtenismasker raakt. `attended_events` telt gebeurtenissen die minstens eenmaal zo worden bereikt; `attention_event_recall` deelt dat aantal door het aantal gebeurtenissen. Dit zegt dat de juiste regio aandacht kreeg, niet dat de detector daar een object herkende. De afwijking die de tegel activeerde kan ook elders in diezelfde tegel zitten.

Per gebeurtenis staan `first_attention_frame` en `attention_delay_ms` naast `first_detection_frame` en `delay_ms`. De eerste twee beschrijven het eerste overlappende aandachtssignaal; de laatste twee het eerste daadwerkelijke detectorresultaat. Een gemist aandachtssignaal wordt niet achteraf ingevuld omdat een periodieke detectoranalyse het object toch vindt.

`first_attention_median_ms` en `first_attention_p95_ms` vatten de **gesimuleerde** vertragingen van bereikte gebeurtenissen samen. Niet bereikte gebeurtenissen hebben `null` als aandachtvertraging. De vijf referenties hebben geen afzonderlijke aandachtslaag; hun aandachtsrecall en aandachtslatency zijn niet van toepassing. Lees dit niet als slechte objectdetectie.

Deze twee soorten recall beantwoorden verschillende vragen. Een object dat eenmaal wordt gevonden kan later in de verwachting zitten. De gebeurtenis is dan gevonden, ook wanneer er niet ieder volgend frame een nieuwe uitgebreide analyse plaatsvindt. De recall per gebeurtenisframe meet juist verse bevestiging en is geen maat voor de kwaliteit van een tracker.

### Gemiste gebeurtenissen krijgen geen verzonnen vertraging

Detectievertraging is alleen bekend voor gebeurtenissen die zijn gevonden. Een gemiste gebeurtenis krijgt geen nul en ook niet automatisch de lengte van de simulatie als vertraging. Lees vertragingscijfers daarom altijd naast recall en het aantal missers. Alleen de snelste, gemakkelijkste gebeurtenissen vinden kan anders een misleidend lage gemiddelde vertraging geven.

Bij een lege noemer rapporteert JSON `null`: bijvoorbeeld recall zonder gebeurtenissen, precisie zonder detecties en vertraging zonder gevonden gebeurtenissen. De interface toont dan een streepje. Een lege proef krijgt zo geen kunstmatige score van 100%.

De berekende vertraging is **simulatietijd**. Bij `dt_ms=50` betekent een verschil van vier frames 200 ms, ongeacht of de computer het experiment sneller dan realtime uitvoert. Een aandacht- of detectievertraging van 0 ms betekent “in hetzelfde simulatieframe”, niet dat de berekening letterlijk geen tijd kostte. Het lab modelleert geen wachtrij van inferentieverzoeken of vertraging door een bezette accelerator.

## Drie grootheden die je gescheiden moet houden

### 1. Getelde werklast

Aantallen gecontroleerde cellen, detectoraanroepen en zwaar geanalyseerde cellen volgen rechtstreeks uit de gekozen strategie. Ze zijn geschikt om identieke runs te vergelijken. De uitgebreidere analyse bestaat in deze versie uit een eenvoudige synthetische detector, uitgevoerd op geselecteerde regio's of op het hele beeld.

Bij `full` en bij de opstartanalyse wordt de goedkope poort overgeslagen: het aantal poortvergelijkingen is daar nul, terwijl de detector wel alle cellen bekijkt. De afzonderlijke fracties voor de goedkope controle, detectoranalyse en geobserveerde cellen helpen om die soorten werk uit elkaar te houden. Een cel die in één frame zowel wordt vergeleken als geanalyseerd, telt voor geobserveerde dekking slechts eenmaal.

`analysis_cell_fraction` deelt het totale aantal door de detector geanalyseerde cellen door `frames × width × height`. Voor `sentinel` is dit dus niet eenvoudig het aandeel frames met een detectoraanroep: een aanroep kan maar enkele tegels verwerken. De volledige aandachtscontrole blijft afzonderlijk geteld. Minder zwaar geanalyseerde cellen betekent niet dat de rest van het beeld onbewaakt was.

### 2. Gemeten Python-verwerkingstijd

De gemeten p50-, p95- en p99-tijden beschrijven de uitvoering van de strategie, inclusief de synthetische detector wanneer die wordt aangeroepen. Wereldgeneratie, evaluatie, export, transport en browserweergave vallen buiten deze meting.

`attention_processing_p99_ms` beschrijft afzonderlijk de Python-berekening van de goedkope aandachtslaag, vóór de detectoranalyse. Aflevering aan een andere taak of via hardware valt niet onder die laagmeting. Vergelijk deze waarde met de totale strategietijd. Het is geen gemeten tijd vanaf een fysieke camerabelichting of tot een onderbroken motorcommando. Het aantal urgente signalen vertelt evenmin of die signalen in de echte wereld terecht zouden zijn.

De benchmark gebruikt `worst_run_attention_processing_p99_ms` voor de hoogste aandachts-p99 van de afzonderlijke runs; ook dit is geen gepoold percentiel.

Percentielen gebruiken de nearest-rank-methode: sorteer de `n` waarnemingen en neem rang `ceil(p × n)`, met rang 1 als eerste element. De mediaan van detectievertragingen gebruikt de gebruikelijke mediaan, inclusief het gemiddelde van de twee middelste waarden bij een even aantal detecties. De uitvoer is beschrijvend; er worden geen betrouwbaarheidsintervallen of statistische significantietoetsen berekend.

Het zijn geen tijden voor een echt visionmodel. In deze kleine simulatie kan de administratie van adaptieve sampling meer Python-tijd kosten dan een eenvoudige volledige scan. Dat is een geldige uitkomst en mag niet worden verstopt achter het kostenmodel.

### 3. Hypothetisch kostenmodel

Om te onderzoeken bij welke detectorprijs een andere aanroepstrategie interessant kan zijn, heeft de configuratie twee aannames:

| Instelling | Eenheid | Betekenis |
| --- | --- | --- |
| `comparison_cost_us` | Microseconden per gecontroleerde cel | Veronderstelde kostprijs van de goedkope controle |
| `heavy_cost_ms` | Milliseconden per detectoraanroep | Vaste veronderstelde kostprijs, zowel voor een regio-aanroep als voor een volledig beeld |

Het model rekent:

```text
modelkosten_ms = gecontroleerde_cellen × comparison_cost_us / 1000
              + aantal_uitgebreide_analyses × heavy_cost_ms
```

Dit model rekent niet automatisch alle kosten van voorspelling, geheugen, camera, datatransport of acceleratorinitialisatie mee. De voorspellende strategie kan bijvoorbeeld het hele raster doorlopen om het beeld te verschuiven of de belichting te corrigeren. Dat werk zit wel in de gemeten Python-tijd, maar niet als afzonderlijke post in het vereenvoudigde kostenmodel.

Ook voor `sentinel` blijft de detectorprijs per logische aanroep gelijk. Het model verzint geen lineaire versnelling op basis van de oppervlakte van een regio. Het aantal geanalyseerde cellen laat wel zien hoeveel invoer de synthetische detector daadwerkelijk heeft verwerkt. Of een echt visionmodel van kleinere regio's profiteert, moet afzonderlijk worden gemeten.

Het model wordt niet als extra wachttijd uitgevoerd. Een genoemde besparing geldt dus **onder deze aannames** en is geen gemeten versnelling of energiebesparing. De besparing ten opzichte van `full` kan negatief zijn. Bij een referentiekostprijs van nul is deze verhouding ongedefinieerd en wordt zij `null`.

## Belangrijkste instellingen

| CLI-optie | Standaard | Betekenis |
| --- | ---: | --- |
| `--scenario` | `mixed` | Scenario voor één experiment |
| `--seed` | `7` | Seed voor wereldposities en sensorruis |
| `--frames` | `180` | Lengte van de gesimuleerde reeks |
| `--width` / `--height` | `30` / `20` | Afmetingen van het raster |
| `--step` | `3` | Afstand tussen de meetpunten van sparse strategieën |
| `--threshold` | `0.18` | Minimale afwijking voor een verrassing; de vergelijking gebruikt strikt groter dan |
| `--refresh-frames` | `30` | Periode voor volledige hercontrole bij `predictive` en `sentinel` |
| `--dt-ms` | `50` | Gesimuleerde tijd tussen frames |
| `--noise` | `0.01` | Uniforme sensorruis tussen de negatieve en positieve waarde |
| `--heavy-cost-ms` | `10` | Hypothetische kosten per detectorbatch, voor regio's of volledig |
| `--comparison-cost-us` | `0.5` | Hypothetische kosten per poortvergelijking |
| `--tile-size` | `6` | Zijde in cellen van een aandachtsregio voor `sentinel` |
| `--urgent-threshold` | `0.5` | Contrastdrempel voor een urgent signaal bij `sentinel` |

`benchmark` gebruikt `--scenarios` en `--seeds` om meerdere proeven te combineren. Standaard zijn dit alle zeven scenario's en de seeds `1 2 3`: 21 proeven. De enkelvoudsvormen `--scenario` en `--seed` werken als aliassen. Gebruik in gedeelde benchmarkopdrachten bij voorkeur de meervoudsvormen, zodat duidelijk is dat je een verzameling proeven kiest. Lees `benchmark --help` voor de toegestane opties.

De duur van scenario-gebeurtenissen wordt deels uit het aantal frames afgeleid. Meer frames betekent daardoor niet altijd exact hetzelfde scenario met alleen extra tijd aan het einde. Vergelijk voor een zuivere parameterproef dezelfde reeksduur en verander één relevante instelling tegelijk.

## Gerichte experimenten

### De blinde vlek zichtbaar maken

```bash
python3 demo.py replay --scenario blind_spot --step 3 --seed 7 --json results/blind-spot.json
```

Bekijk of het vaste raster het object overslaat en hoe lang andere strategieën nodig hebben om het te vinden. Een periodieke controle kan een blijvend object vinden; een kort zichtbaar object kan alweer weg zijn.

### De prijs van kortere verversing onderzoeken

```bash
python3 demo.py benchmark --scenarios mixed transient --seeds 1 2 3 --refresh-frames 10 --json results/refresh-10.json
python3 demo.py benchmark --scenarios mixed transient --seeds 1 2 3 --refresh-frames 30 --json results/refresh-30.json
```

Vergelijk detectie en aantal analyses samen. De instelling verandert het periodieke beleid van `predictive` en `sentinel`; de andere strategieën blijven referenties zonder deze verversing.

### Camerabeweging afzonderlijk bekijken

```bash
python3 demo.py benchmark --scenarios ego_motion --seeds 1 2 3 --json results/ego-motion.json
```

De simulator levert hier eigen bewegingsinformatie aan. Dit experiment meet het beleid mét die informatie, niet het vermogen om camerabeweging zelfstandig te schatten.

## Conclusies formuleren

Schrijf bijvoorbeeld: “Bij deze scenario's, seeds en instellingen vond strategie X zoveel gebeurtenissen en gebruikte zij zoveel detectoraanroepen.” Vermeld de configuratie en de missers. Gebruik afzonderlijke, expliciete bewoordingen voor gemeten Python-tijd en voor de hypothetische kosten.

Een conclusie over betrouwbare robotbesturing, bespaarde joules of prestaties van een bepaald visionmodel vereist andere metingen dan deze simulatie levert.
