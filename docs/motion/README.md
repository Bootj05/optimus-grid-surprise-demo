# Bewegingslab · 0.4

**Een bal rolt naar rechts achter een kist en komt aan dezelfde kant terug.** De laatste meting ligt links van de kist. De voorspelling ligt inmiddels rechts. Wanneer links opnieuw tegels veranderen, kan het raster daar al aandacht vragen terwijl de vormdetector nog te weinig van de bal ziet.

## Zelf kijken

Start in de projectmap `python3 demo.py serve` en open [het bewegingslab](http://127.0.0.1:8765/motion). Python 3.10+ volstaat. Maak met `python3 -m optimus_grid.vision.export --motion` één zelfstandig afspeelbaar bestand in `results/Optimus-Grid-0.4.html`. De browser speelt opgeslagen uitkomsten af. Tijdens afspelen draait er geen detector in de browser.

1. Bij **Rechtdoor** staat het beeld stil op frame 50. De laatste meting is 700 ms oud. Het paarse kruis corrigeert alleen voor de camera. De groene cirkel gebruikt ook de snelheid van de bal. De witte stip komt uit de onafhankelijke beoordeling. Klik op **Zichtbaar** om de controle te verbergen.
2. Kies **Terugkaatsing** en **Afwijking**. Op frame 59 lichten links vier tegels roze op. De witte stip wijkt 84,17 pixels af van de voorspelling. De robot heeft nog geen nieuwe meting.
3. Bij **Terug in beeld** op frame 66 opent de tracker spoor 2. Het nieuwe kader past onvoldoende bij spoor 1. De stippellijn rechts blijft nog even zichtbaar als oude hypothese.
4. Vergelijk bij **Lege hal** de rasterlagen **Ruw** en **Gecorrigeerd** op hetzelfde moment. De oranje tegels zijn veranderingen. Blauw betekent dat een deel van de tegel vóór de draaiing buiten beeld lag. De knop wisselt de getoonde laag. Het getekende spoor blijft dat van de gecorrigeerde route.
5. Bij **Nadering** groeit de projectie van de bal. De tracker meet hoe snel het kader in beeld groeit. Ook zoom, houding, afdekking en een verspringend detectiekader kunnen die waarde veranderen.

De [animatie](preview.gif) speelt beide routes op halve snelheid en houdt enkele momenten langer vast. De tijdstempels in het scherm geven steeds de oorspronkelijke simulatietijd aan.

## Wie ziet wat?

```mermaid
flowchart TD
    W["3D-wereld"] --> C["Robotcamera"]
    W --> V["Controlecamera en labels"]
    C --> A["Raster en bewegingsschatting"]
    M["Beeldmodel"] --> A
    A --> S["Vroege ruimtelijke melding"]
    A --> M
    M --> D["Detector op vaste kopie"]
    D --> T["Sporen op brontijd"]
    T --> A
    S --> E["Beoordeling"]
    T --> E
    V --> E
```

[De generator](../../optimus_grid/rig/world.py) projecteert een hal en een kist vanuit twee cameraposities. Hij berekent welk deel van een rollende bol zichtbaar is met snijpunten van kijkstralen en de bol. De positie volgt een opgelegde baan. Bij de aanslag keert de snelheid om met factor 0,88. Belichting, schaduw en contact zijn vereenvoudigd. De robotcamera draait horizontaal. De tweede camera kijkt van boven. Op beide beelden neemt de helderheid in frames 16 t/m 31 met 44 niveaus toe.

De twee camera’s worden **afzonderlijk** doorgerekend. [Observer.step](../../optimus_grid/rig/trial.py) ontvangt uitsluitend één BGR-beeld en de presentatietijd. Alleen de beoordelaar krijgt de werkelijke coördinaten. Het bovenaanzicht is een controle voor de kijker. Er is geen stereofusie. De browser toont de fout in het beeldvlak van de robotcamera.

In de 3D-proef leest een eenvoudige [kleur- en vormdetector](../../optimus_grid/rig/detector.py) de onveranderlijke modelkopie. Deze herkent voldoende complete, ronde, oranje vormen. De score is de vulling van het kader. De videovergelijking gebruikt het afzonderlijke [NanoDet-model](../vision/README.md). De opstelling test de volgorde van waarnemen en herkennen onder gecontroleerde omstandigheden.

## Wat de aandachtslaag doet

[De bewegingsschatting](../../optimus_grid/vision/motion.py) zoekt maximaal 200 hoekpunten tussen het vorige model en de nieuwe camera. Heen-en-terugcontrole van optische stroming verwerpt onbetrouwbare koppelingen. Bij vrijwel gelijke verplaatsing volstaat een translatie. Anders schat RANSAC één projectieve transformatie. De controle gebruikt onder meer de spreiding van de punten, de steun voor de transformatie en de vervorming van de beeldhoeken. Bij te weinig steun volgt de gewone vergelijking. Bij een onzekere uitlijning én minstens 60% actieve tegels vervallen ook de oude sporen en hun referentiebeelden.

Een consistente helderheidssprong van 5 tot en met 60 niveaus wordt gecompenseerd als minstens 65% van de geldige steekproef binnen acht niveaus van de mediaan valt. Na subpixelverschuiving verdraagt de vergelijking een lokale kleurmarge op basis van de directe buren. Dat beperkt ruis aan randen en kan zeer kleine veranderingen verbergen. Het volledige BGR-beeld blijft beschikbaar voor het raster. Een nieuw zichtbare rand heeft geen geldig verleden. Ze wordt apart gemeld, direct geïmporteerd en telt mee voor een gewone controle.

[Het raster](../../optimus_grid/vision/grid.py) publiceert vóór de modelupdate. Na een geslaagde verschuiving of lichtcorrectie leest het model het hele huidige beeld opnieuw in. Alle revisies schuiven op. Zo stapelen interpolatiefouten zich niet op. Bij de bewegende camera werd daarom ruim 96% van het beeld per frame geïmporteerd. Weinig actieve tegels zijn geen bewijs van minder geheugenkopieën.

[De tracker](../../optimus_grid/vision/tracks.py) koppelt kaders per klasse op voorspelde positie en schaal, in volgorde van oplopende kosten. Elk kader en spoor mag per meting één keer worden gebruikt. Hij bewaart maximaal 64 sporen en 128 cameratransformaties, met een horizon van 1.800 ms. Een later resultaat telt op het brontijdstip. Dubbele, te oude of inmiddels ingehaalde resultaten worden afgewezen. De snelheid wordt gefilterd na correctie voor camerabeweging. De onzekerheidsstraal is een vuistregel die toeneemt met tijd en snelheid. Het is geen gekalibreerd betrouwbaarheidsinterval. De relatieve groei is de gefilterde verandering per seconde van de logaritme van de wortel van het kaderoppervlak.

### Wanneer wordt er opnieuw gekeken?

- **Normaal** volgt de bestaande planning met opstarten, hoog contrast op een nieuwe plek, verandering na 300 ms of periodiek na 1.000 ms.
- **Hercontrole** kan met terugkoppeling vanaf 150 ms na de laatste gewone aanvraag. Een spoor heeft minstens twee metingen nodig. De regio moet wijzigen of de laatste meting moet minstens 450 ms oud zijn.
- **Onverwachte afwijking** vereist minstens drie metingen, minimaal 450 ms sinds de laatste meting en minstens twee tegels voorspelde verplaatsing. Een groep van drie of meer tegels met een gemeenschappelijke zijrand moet langs de afgelegde route liggen en buiten alle geschatte objectregio’s vallen. Bij onzekere uitlijning of meer dan 15% actieve tegels blijft dit specifieke signaal uit. De gewone contrastcontrole blijft actief. Het spoor geeft deze melding maximaal één keer tot een nieuwe koppeling.
- **Wachtrij** behandelt `surprise` als een beschermde aanvraag. Zo’n extra aanvraag stelt de volgende gewone controle niet uit. De twee beschermde plaatsen kunnen vol raken. De teller `overflow` registreert geweigerde aanvragen. De 3D-proef verwerkt de aanvragen synchroon. De videoroute gebruikt een onafhankelijke worker.

## Metingen

Elke serie telt vier scènes, twee camera’s, vijf seeds en 101 frames van 576 × 324 op 20 fps. Dat zijn 4.040 camerabeelden per serie. De twee standen gebruiken dezelfde beelden. De seeds variëren onder meer achtergrond, snelheid en beginhoek binnen dezelfde opstelling. Dit zijn ontwikkelproeven. De drempels zijn mede op deze scènes gekozen.

| Proef op de draaiende camera | Uitkomst over vijf varianten |
| --- | --- |
| Rechtdoor | In alle vijf gevallen bleef het spoor gelijk. Er was één onterechte afwijkingsmelding bij seed 42 in frame 61. |
| Terugkaatsing | Vijf meldingen in frame 59. In alle gevallen volgde een nieuwe herkenning met een ander spoornummer in frame 66. |
| Nadering | Alle 155 groeischattingen na minstens drie metingen waren positief. Op de gewone dwarsbaan waren 56 van 85 schattingen ook positief. Groei alleen is onvoldoende om een nadering vast te stellen. |
| Lege hal | Voor correctie 88.754 actieve tegels en erna 608, op 168.000 tegelvergelijkingen. Geen herkende bal of melding van onverwachte terugkeer. |

De zeven frames tussen melding en herkenning komen neer op **350 ms simulatietijd**. De eerste zichtbare pixels verschijnen in de getoonde terugkaatsing op frame 58, de melding op 59. De proef meet geen fysieke reactietijd. Ook [zonder terugkoppeling](no-feedback.json) vond de detector de terugkerende bal in frame 66. De winst hier is een **eerder ruimtelijk signaal**.

In de gewone doorgang waren alle 65 volledig afgedekte frames voorzien van een voorspelling en waren er nul nieuwe waarnemingen tijdens de afdekking. Per seed lag de mediane fout tussen 6,77 en 9,90 pixels. Vasthouden met cameracorrectie gaf 82,31 tot 83,28 pixels. Zonder extra controles daalde de mediane voorspellingsfout bij vier van de vijf seeds en waren er 85 in plaats van 152 analyses. Bij terugkaatsing ging de voorspelling juist fors mis. In de getoonde proef groeide de fout op frame 65 tot 145,81 pixels.

[Resultaten met terugkoppeling](results.json) en [zonder terugkoppeling](no-feedback.json) geven de afzonderlijke runs. De fout is de euclidische afstand tussen het geprojecteerde werkelijke middelpunt en het spoor met de meest recente meting. `hold` beweegt alleen mee met de camera. De medianen gebruiken dezelfde afgedekte frames met een geldig spoor. `covered` vermeldt hoeveel dat er zijn. `hidden_frames` vereist dat het middelpunt binnen het beeld valt en dat geen balpixel zichtbaar is. `clear_frames` vereist minimaal 98% zichtbaarheid. Bij `clear_within_15px` telt een ontbrekend spoor als misser. Identiteitsbehoud vergelijkt de laatste meting vóór en eerste meting na afdekking.

## Echte video met NanoDet

[Deze vergelijking](video.json) gebruikt de bestaande tien handmatig gekozen vensters uit het [videolab](../vision/README.md). Alle drie de routes ontvangen dezelfde frames. De aparte uitsnede van de fietsopname is 560 pixels breed en schuift over 80 kolommen. Alleen de beoordelaar rekent de kaders terug naar de originele coördinaten. De uitsnede is geen derde onafhankelijke opname.

| Clip | Actieve tegels zonder en met correctie | Aanroepen basis / correctie / terugkoppeling | Gevonden in elke route |
| --- | ---: | ---: | ---: |
| Kruispunt, 96 frames | 4.300 → 4.300 | 31 / 31 / 50 | 7 van 7 |
| Fietsen, 160 frames | 14.529 → 9.204 | 26 / 26 / 33 | 3 van 3 |
| Fietsen met verschuivende uitsnede | 21.678 → 9.640 | 25 / 31 / 36 | 3 van 3 |

De eerste treffer met terugkoppeling kwam bij vier van de tien originele vensters één tot vier bronframes eerder. Vijf waren gelijk. De fietser zelf kwam vier frames later, van 105 naar 109. Over beide originele clips gebruikte de basisroute 3,30 CPU-seconden, de correctie 7,79 en de route met terugkoppeling 9,82. De tijd is gemeten per strategie na decodering, met opgewarmde detector op een gedeelde CPU. De middelste route meet alleen correctie. De derde telt ook de tracker en hercontroles mee. Het zijn seriële vergelijkingen van bronframes. De tien vensters zeggen niets over alle ongewenste detecties. De verschuivende uitsnede leverde ondanks minder actieve tegels 18 sterke uitschieters op tegenover 9 in de basisroute.

[De afzonderlijke asynchrone montageproef](pulse.json) met C++-scan en 500 ms wachttijd per opdracht verwerkte alle 60 frames. Het resultaat van frame 3 kwam in deze run binnen bij frame 24. Beide toegevoegde personen waren al verdwenen en hun kaders waren verouderd. De p99 van de tijd tot aandacht bedroeg 122,731 ms, bij 60 frames ook het maximum. De piek lag boven het frame-interval van 50 ms. Er is geen realtimegarantie, dieptemeting of motorbesturing.

## Reproduceren

Voer de opdrachten uit vanaf de projectmap. De 3D-proef vereist de videopakketten en gebruikt geen modelgewichten. De eerste seed bepaalt de afspeelbare opname.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-vision.txt
python demo.py motion-lab --seeds 7 11 23 42 91 --record results/rig.json.gz --json results/motion.json
python demo.py motion-lab --seeds 7 11 23 42 91 --no-feedback --json results/no-feedback.json
python -m unittest tests.test_motion -v
```

Voor een nieuwe meegeleverde opname gebruik je `--record web/rig.json.gz`. De server leest dat bestand bij het volgende bezoek aan `/motion`. Het [opnamescript voor de animatie](../../tests/capture_motion.py) gebruikt Playwright met Chromium en FFmpeg. Draai `python -m tests.capture_motion` na installatie van de browser zoals beschreven in [Ontwikkelen](../development.md). Dat maakt `results/Optimus-Grid-0.4.mp4` en `results/motion.gif`.

Voor de videometingen zijn de gecontroleerde gewichten en voorbeeldbestanden nodig. De voorlaatste opdracht maakt de montage uit 0.3. De laatste opdracht gebruikt de Linux C++17-kern.

```bash
python demo.py vision-setup --sample
python -m optimus_grid.rig.replay
python demo.py watch results/assets/vtest.avi --motion --open
python demo.py watch results/assets/bikes.mp4 --feedback --open
python -c "from pathlib import Path; from optimus_grid.vision.record import pulse_clip; pulse_clip(Path('results/assets/pulse.avi'))"
python demo.py stress results/assets/pulse.avi --feedback --native --frames 60 --delay-ms 500 --json results/pulse.json
```

Stop de lokale server tussen de twee `watch`-opdrachten met Ctrl+C. De seriële vergelijking schrijft `results/motion-video.json`. De C++-optie versnelt uitsluitend de tegelvergelijking als die op de gekozen machine sneller blijkt. De schatting van beweging, het beheer van sporen en NanoDet hebben hun eigen kosten.
