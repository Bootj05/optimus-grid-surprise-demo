# Architectuur van de rastersimulator

De [0.5-voorspeller](forecast/README.md) verdeelt de extra controles over bewegingsscenario’s. De [hardware-interface](../hardware/README.md) verwerkt gelijktijdige camera- en modelpixels en kan een interrupt geven.

Dit document beschrijft de zes gesimuleerde strategieën. Het [bewegingslab](motion/README.md) gebruikt een aparte 3D-testwereld en schat de beweging uitsluitend uit model- en camerapixels. [Het videolab](vision/README.md) heeft een aparte uitvoering met BGR-beelden, een begrensde wachtrij, NanoDet en een optionele C++-scan.

## Doel van het experiment

De hoofdstrategie onderzoekt **herkenning uit een onderhouden visueel model**. Volledige beeldinvoer wordt goedkoop met de modelverwachting vergeleken. De aandachtslaag signaleert afwijkingen vroeg en kiest waar camerawaarden in het model worden bijgewerkt. Herkenning leest vervolgens dat model. De andere strategieën zijn referenties voor de afweging tussen dekking, detectie en verwerkingswerk. Het lab implementeert een numeriek beeldgeheugen, geen geleerd neuraal of fysisch 3D-wereldmodel en geen robotbesturing.

Er zijn drie gescheiden verantwoordelijkheden:

1. De simulator maakt een wereld, waarnemingen en gebeurtenislabels.
2. Iedere strategie ziet dezelfde waarnemingen en houdt haar eigen toestand bij. Bij `sentinel` loopt de detectorinvoer uitsluitend via het beeldmodel.
3. De beoordelaar vergelijkt de resultaten met de gebeurtenislabels.

```mermaid
flowchart TD
    S["Scenario en seed"] --> W["Onafhankelijke wereld"]
    W --> O["Waarneming en eigen beweging"]
    W --> T["Gebeurtenislabels"]
    O --> P["Zes waarnemingsstrategieën"]
    P --> D["Actuele detecties en werklast"]
    D --> E["Beoordeling"]
    T --> E
    E --> U["Browser en exports"]
```

De pijl van de gebeurtenislabels loopt uitsluitend naar de beoordelaar. Een strategie kan daardoor niet alvast weten waar een nieuw object zal verschijnen. Ook een gemiste verandering blijft in de wereld bestaan zolang het scenario dat bepaalt; het interne model van de strategie kan haar niet laten verdwijnen.

## Wereld en waarnemingen

De wereld is een rechthoekig numeriek raster. De browser projecteert dit raster als een draaibaar ruimtelijk beeld. De extra hoogte en het perspectief zijn visualisatie: er is geen 3D-fysica, dieptecamera of bewegend robotlichaam.

De simulator maakt de volledige beelden voordat de strategieën starten. Ook de aandachtslaag controleert het volledige beeld. De sparse referenties verminderen alleen hun aantal vergelijkingen, niet de hoeveelheid vastgelegde of aangeleverde beelddata. Een besparing op sensorbandbreedte is geen doel of aangetoonde uitkomst van deze implementatie.

Een seed bepaalt de willekeur in de simulatie. De seed, configuratie en scenarioselectie horen daarom bij ieder bewaard experiment. Iedere strategie doorloopt dezelfde reeks waarnemingen in dezelfde volgorde; zij genereert niet haar eigen toevalsreeks voor de wereld.

| Scenario-ID | Onderzoeksvraag |
| --- | --- |
| `quiet` | Hoeveel verwerking vraagt een wereld zonder relevante gebeurtenissen? |
| `blind_spot` | Wordt een klein object tussen vaste meetpunten alsnog gevonden? |
| `transient` | Worden kort zichtbare veranderingen op tijd waargenomen? |
| `crossing` | Wat gebeurt er wanneer objecten door het beeld bewegen? |
| `lighting` | Kan een belichtingsverandering onnodige analyse uitlokken? |
| `ego_motion` | Wat levert compensatie voor eigen camerabeweging op? |
| `mixed` | Hoe gedragen strategieën zich bij een combinatie? |

## De hoofdstrategie: `sentinel`

De verwerking bestaat uit drie verschillende taken:

1. **Aandacht:** vergelijk alle cameracellen met de modelverwachting, geef zo nodig direct een signaal en bepaal welke tegels moeten worden bijgewerkt.
2. **Modelonderhoud:** neem de geselecteerde camerawaarden over in het beeldmodel; bewaar voor andere cellen hun bestaande modelwaarde en ouderdom.
3. **Interpretatie:** voer de synthetische detector uit op een snapshot van het bijgewerkte model, voor geselecteerde gebieden of voor het hele model.

```mermaid
flowchart TD
    I["Volledig camerabeeld"] --> A["Vergelijking en aandacht"]
    M["Bestaand beeldmodel"] --> A
    A --> S["Vroeg aandachtssignaal"]
    A --> U["Geselecteerde modelupdates"]
    I --> U
    U --> B["Bijgewerkt beeldmodel"]
    B --> H["Herkenning uit model"]
```

Er loopt bij `sentinel` geen directe verbinding van het camerabeeld naar de herkenner. Bij een volledige verversing neemt het model wel alle actuele camerawaarden over; ook dan blijft de snapshot van het model de invoer voor herkenning. Zonder geselecteerde regio's of aanleiding voor volledige hercontrole wordt de detector overgeslagen. De aandachtslaag blijft het volgende volledige beeld verwerken.

De aandachtslaag vergelijkt de huidige waarneming met de modelverwachting, rekening houdend met bekende beeldverschuiving. Een mediaanschatting uit maximaal 128 gelijkmatig verdeelde verschillen schat de algemene belichtingsverandering. Alleen een verschuiving groter dan `max(0.02, 3 × noise)` en maximaal `0.25` wordt hiervoor gecorrigeerd. Een grotere globale verandering blijft dus zichtbaar voor de aandachtslaag.

Daarna wordt de overgebleven afwijking voor **iedere beeldcel** gecontroleerd. De beperkte steekproef voor belichtingsschatting vervangt die volledige verschilcontrole niet. Per tegel wordt de maximale afwijking bewaard. Een opvallende cel kan zo een tegel activeren zonder te verdwijnen in een gemiddelde over veel onveranderde cellen.

Een geselecteerde regio met een maximale afwijking vanaf `urgent_threshold` levert een afzonderlijk urgent aandachtssignaal op vóór de detectoranalyse. De standaardwaarde is `0.5`. Het programma kan dit signaal via een callback aanbieden voordat het de synthetische detector aanroept. Dat signaal is nog geen objectherkenning en geen vaststelling dat iets gevaarlijk is. De simulator implementeert geen onderbreking van een lopende fysieke regel- of plannertaak.

Bij opstarten en periodiek vindt volledige modelverversing en analyse plaats. De periodieke teller loopt vanaf de laatste volledige analyse; tussentijdse regioanalyses schuiven die hercontrole niet op. Ook wanneer de geselecteerde tegels samen minstens 60% van het beeld beslaan, wordt het hele model bijgewerkt en geanalyseerd. Anders blijven update en detectoranalyse beperkt tot de vereniging van de geselecteerde tegels. Randtegels worden op de beeldafmetingen begrensd. De volledige dekking van de aandachtslaag, de modelupdates en de omvang van detectoranalyse zijn verschillende soorten werk.

Een kleine algemene helderheidsverandering kan zowel door belichting als door een werkelijk veranderd object worden veroorzaakt. De mediaancorrectie kan die oorzaken niet betrouwbaar onderscheiden. Dit is een beperking van de eenvoudige aandachtslaag; de urgente signalen zijn geen zelfstandige gevarenclassificatie.

## Zes strategieën

Iedere strategie begint met een volledige analyse in frame 0. Die opstartkosten tellen mee. De verwachting ontstaat dus uit een waarneming; zij ontvangt geen verborgen kopie van de actuele wereld.

| ID | Goedkope controle | Uitgebreide analyse |
| --- | --- | --- |
| `sentinel` | Alle cameracellen tegenover de modelverwachting; maxima per tegel, vroeg aandachtssignaal en modelupdates | Snapshot van het beeldmodel, gericht of volledig |
| `full` | Geen poort nodig | Ieder frame |
| `dense` | Verschilcontrole van het hele raster | Bij een verschil boven de ingestelde drempel |
| `static` | Steeds dezelfde rasterpunten | Bij een verschil op een gecontroleerd punt |
| `rotating` | Een verschuivende rasterfase | Bij een verschil op een gecontroleerd punt |
| `predictive` | Verschuivend raster, bewegingcompensatie, belichtingscorrectie en lokale verdichting | Bij afwijkingen en periodiek via `refresh_frames` |

De vijf referenties voeren bij een analyse de actuele camerawaarden direct aan hun synthetische detector. `dense`, `static` en `rotating` hebben bewust geen periodieke verversing. Zo blijven hun eigenschappen als afzonderlijke referenties zichtbaar. De extra zekerheid van de periodieke controle bij `predictive` en `sentinel` kost extra werk en hoort bij de vergelijking. Het hoofdidee van deze versie is volledige beelddekking, een onderhouden beeldmodel en herkenning uit dat model.

## Wat het beeldmodel voorstelt

`VisualModel` bewaart numerieke beeldwaarden en wanneer die waarden uit de camera zijn bijgewerkt. Bekende camerabeweging en de beperkte belichtingscorrectie maken daar een verwachting voor het volgende beeld van. Lokale afwijkingen leveren nieuwe camerawaarden voor de geselecteerde tegels; periodiek wordt alles vernieuwd.

De hoofdstrategie vergelijkt met de bewaarde modelreferentie, niet automatisch met elk direct voorafgaand cameraframe. Een langzaam groter wordend lokaal verschil kan daardoor alsnog de drempel overschrijden; het wordt niet telkens als nieuwe referentie weggeschreven voordat er een modelupdate gekozen is. `FullFieldAttention` kan voor losse proeven ook zelfstandig met het vorige frame werken, maar `sentinel` levert expliciet de modelreferentie aan.

Dit model kent geen getrainde objectcategorieën, driedimensionale objectgeometrie of natuurkundige voorspelling. Het maakt de scheiding tussen sensorinvoer, modelonderhoud en herkenning concreet en controleerbaar. De herkenner krijgt uitsluitend de modelsnapshot. De gebeurtenislabels blijven ook voor het model verborgen.

Een zojuist goedkoop gecontroleerde cel kan nog steeds een oudere modelwaarde bevatten als geen update nodig werd gevonden. Daarom worden ouderdom van de goedkope controle en ouderdom van de modelinhoud afzonderlijk zichtbaar gemaakt. `model_updated_cells` telt alleen daadwerkelijk ingevoerde cameracellen. `model_max_age_frames` beschrijft de oudste cel sinds haar laatste directe verversing; een voorspelde verplaatsing of belichtingscorrectie maakt die bronwaarneming niet nieuwer.

`model_version` loopt bij iedere verwerkte waarneming op, ook wanneer alleen de verwachting is veranderd. De herkenner ontvangt een immutable snapshot met afzonderlijk opgebouwde rijen. Die snapshot is geen alias naar de ruwe camerawaarneming. `analysis_source` is voor `sentinel` altijd `visual_model`; de vijf referenties gebruiken `observation`.

### Wat de referentie `predictive` werkelijk weet

De voorspelling wordt opgebouwd uit eerder geanalyseerde waarnemingen. De simulatie levert de exacte eigen camerabeweging in hele cellen als bewegingsinformatie aan. De voorspellende strategie gebruikt die om de verwachting te verschuiven. Ze hoeft die beweging dus niet uit het beeld te schatten. Beeldranden lopen rond: wat rechts uit beeld schuift, verschijnt links. Deze gunstige en vereenvoudigde aannames gelden niet automatisch bij echte camerabeelden.

Een belichtingscorrectie gebruikt de mediaan van de afwijkingen op gecontroleerde punten. Lokale verdichting richt zich op eerder gedetecteerde objecten en verloopt na een timeout. De extra meetpunten worden niet gekozen op basis van verborgen gebeurtenislabels.

Een stilstaand object kan onderdeel worden van de verwachting nadat het daadwerkelijk geanalyseerd is. Dat betekent niet dat het object verdwenen of veilig is. Dit lab maakt geen beslissingen over berijdbare ruimte.

### Waarom een verschuivend raster geen garantie geeft

Een raster van 10×10 cellen met stapgrootte 3 controleert de coördinaten 0, 3, 6 en 9 op beide assen: 16 van de 100 cellen. Een nieuw object van één cel op een uniform gekozen locatie heeft bij uitsluitend die controle 16% kans om op een meetpunt te liggen. De overige 84 locaties blijven bij een vast raster onbemonsterd. Een volledige opstartanalyse of een later door een andere verandering geactiveerde analyse is een afzonderlijk controlemoment.

Een verschuivend raster bezoekt na verloop van tijd meer locaties dan een vast raster. Een object dat kort tussen die bezoekmomenten zichtbaar is, kan nog steeds worden gemist. Ook bewegende objecten kunnen ongunstig ten opzichte van de meetpunten bewegen. De benchmark moet die gemiste gebeurtenissen laten zien.

## De synthetische detector

De uitgebreide analyse doorloopt de aangeleverde beeldwaarden en markeert cellen vanaf een intensiteit van `0.72`. Voor de vijf referenties is dat het volledige actuele camerabeeld. `sentinel` levert uitsluitend waarden uit het beeldmodel aan en kan de analyse beperken tot geselecteerde tegels. De scenario's bevatten kunstmatig herkenbare objecten. Deze eenvoudige detector zorgt voor een controleerbare proef van het aanroepbeleid en de modelroute; hij vervangt geen objectherkenningsmodel.

De detector ontvangt beeldwaarden, niet de labels van de evaluator. Zijn gekozen grens en de constructie van de scenario's maken de taak wel veel eenvoudiger dan echte vision. Een hoge recall toont dus vooral dat de strategie de detector op de juiste momenten van bruikbare invoer heeft voorzien. Bij hoge ruis kan ook deze detector foutpositieven of missers produceren. `full` is de referentie voor het aanroepbeleid, geen perfecte kopie van de ground truth.

## Eén rekenkern

De terminal, JSON/CSV-export en browser gebruiken dezelfde Python-kern. De browser rekent de strategie-uitkomsten niet opnieuw uit in JavaScript. Daardoor is de visualisatie terug te voeren op hetzelfde experiment als de cijfers in de terminal.

De server biedt een catalogus met scenario's en strategieën via `/api/catalog` en berekent experimenten via `/api/run`. De browser speelt de ontvangen resultaten af; afspeelsnelheid en schermverversing veranderen de simulatietijd of detecties niet.

## Grenzen van de simulator

- De rastersimulator gebruikt helderheidssegmentatie. Alleen het afzonderlijke videolab voert neurale inferentie uit.
- Geen livecamerakoppeling, sensorfusie of robotbesturing. De optionele [videoproef](video-tests.md) is ingericht voor de eigen gegenereerde rasterclips.
- Geen ruis- of belichtingsmodel dat alle eigenschappen van een camera nabootst.
- Geen garantie dat een onaangekeken cel leeg of veilig is.
- Geen bewijs dat sparse sampling op iedere hardware sneller is dan een volledige, gevectoriseerde vergelijking.

Zie [Metrics en experimenten](metrics.md) voor de betekenis van de gerapporteerde cijfers en [Vervolgstappen](roadmap.md) voor verdere validatie.
