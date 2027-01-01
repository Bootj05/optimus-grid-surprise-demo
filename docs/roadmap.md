# Vervolgstappen

Dit lab maakt de afweging tussen detectie en verwerkingswerk zichtbaar. De volgende stap hangt af van wat de experimenten aantonen. Meer complexiteit is pas nuttig als een eenvoudigere strategie tekortschiet.

## Python of C++?

Voor deze demonstrator blijft Python de referentie. De simulator, beoordelaar, exports en browserbediening zijn zo direct uitvoerbaar en controleerbaar. De huidige tijdmetingen meten deze Python-implementatie; ze voorspellen niet hoe snel dezelfde strategie in C++ of op een accelerator wordt.

Een native backend wordt interessant wanneer een meting op de beoogde hardware laat zien welk onderdeel de vertraging veroorzaakt. De volledige aandachtslaag — beeldverschuiving, verschilcontrole en selectie van tegels — is daarvoor een logische kandidaat om te meten. Verplaats daarna het werkelijk gemeten knelpunt, terwijl scenario's, evaluatie en rapportage in Python kunnen blijven.

Een zinvolle implementatie gebruikt aaneengesloten beeldbuffers en beperkt onnodige kopieën. Neem bij de vergelijking ook framevoorbereiding, conversies en overdracht over de taalgrens mee: alleen een snelle losse C++-lus meten zegt weinig over de volledige keten.

De grens blijft `Observation -> Decision`, met eigen toestand per strategie. Behoud binnen de hoofdstrategie ook de route via `VisualModel`: herkenning krijgt de modelsnapshot, niet ongemerkt een tweede directe camera-invoer. Een native variant krijgt geen gebeurtenislabels of toekomstige frames. Draai Python en native op dezelfde opnamen of dezelfde gesimuleerde seeds en controleer dat modelupdates, aandachtssignalen, detecties en beleidsbeslissingen equivalent blijven. Vergelijk daarna de gemeten ketenvertraging en het geheugenverbruik op de doelhardware.

Deze versie bevat geen C/C++-backend. Er is geen gemeten snelheidswinst geclaimd en geen automatische herbouw van de hele applicatie nodig.

## 1. De huidige vergelijking verbreden

Vergelijk een vooraf gekozen verzameling seeds, scenario's, objectgroottes en zichtbaarheidsduren. Varieer rasterafstand en controlemomenten. Bewaar ook resultaten waarin de voorgestelde strategie slechter presteert.

Stel per toepassing eerst de eisen vast: welke gebeurtenissen moeten worden gevonden en hoe lang mogen ze onopgemerkt blijven? Kies daarna pas een instelling. Beoordeel het tijdstip van het vroege aandachtssignaal afzonderlijk van objectherkenning. Een lage gemiddelde detectievertraging compenseert geen gemiste korte gebeurtenissen.

## 2. Opgenomen camerabeelden gebruiken

De bestaande [videoproef](video-tests.md) encodeert en decodeert gecontroleerde, zelfgegenereerde clips. Breid dat uit met een algemene invoeradapter voor echte opgenomen frames en tijdstempels. Gebruik afzonderlijke annotaties voor de evaluatie. De kern moet dezelfde invoer aan iedere strategie kunnen blijven aanbieden.

Benodigde uitbreidingen:

- Een concrete definitie van een relevante gebeurtenis in het beeld.
- Kalibratie voor ruis, belichting en bewegingsonscherpte.
- Camerabeweging schatten in plaats van de exacte simulatiebeweging aangeleverd krijgen.
- Een vaste, ongebruikte evaluatieset naast ontwikkelbeelden.

Een goede score in de numerieke simulatie voorspelt niet automatisch een goede score op camerabeelden.

## 3. Een echte detector aansluiten

Vervang de synthetische analyse door een geselecteerd visionmodel dat in de hoofdstrategie het onderhouden beeldmodel leest. Meet de volledige keten: inlezen, eventuele decodeerstap, goedkope controle, modelupdates, voorbewerking, overdracht naar de accelerator, inferentie en nabewerking.

Laat dezelfde detector zowel voortdurend als op aanvraag draaien. Zo blijft het verschil in aanroepbeleid te onderscheiden van een verschil in modelkwaliteit. Onderzoek daarnaast hoe uitsnijden en schalen van een regio de modeluitvoer veranderen: een echte detector behoudt niet vanzelf zijn kwaliteit of halveert zijn rekentijd wanneer het gekozen beeldgebied kleiner wordt. Analyse die op aanvraag wordt gestart kan gebeurtenissen missen voordat zij actief wordt; dat moet in de evaluatie zichtbaar blijven.

Maak in een volgende uitvoeringslaag de aandachtsuitvoer onafhankelijk van een bezette detector. De huidige synchrone callback bewijst de volgorde binnen een simulatiestap, maar verwerkt tijdens één langlopende detectoraanroep geen volgende cameraframes. Definieer daarom wachtrijgrenzen, de omgang met verouderde frames en een afgesproken deadline voor aandacht. Test die eigenschappen ook terwijl de detector bewust traag is of faalt.

## 4. Op embedded hardware meten

Een mogelijke opstelling is een Radxa voor simulatie en regie, een Raspberry Pi met Hailo voor modelinferentie en een ESP32 voor een afzonderlijke regeltaak. Dit zijn uitbreidingsrichtingen; de repository bevat hiervoor nog geen adapters of firmware.

Meet pas op die opstelling het werkelijke vermogen, de vertraging en het gedrag bij overbelasting. Leg apparaat, besturingssysteem, model, inputresolutie en meetmethode bij de uitkomsten vast. Neem ook de vaste kosten van camera en accelerator mee: minder modelaanroepen betekenen niet automatisch een evenredige energiebesparing.

## 5. Regelgedrag afzonderlijk ontwerpen

Het lab beoordeelt visuele detectie, geen botsingsvrije besturing. Een toekomstige robot heeft een expliciete omgang nodig met onbekende gebieden, oude waarnemingen, ontbrekende sensordata en uitgevallen verwerking. Die eisen horen bij een afzonderlijk regel- en veiligheidsontwerp, voordat de waarnemingsstrategie motorcommando's beïnvloedt.

## Nog geen onderdeel van deze versie

Eventcamera's, neurale wereldmodellen, stereodiepte, fysische botsingssimulatie, echte robotbesturing en gemeten energieverbruik zijn niet geïmplementeerd. Het lab biedt een gecontroleerd vertrekpunt om te bepalen welke uitbreiding werkelijk iets toevoegt.
