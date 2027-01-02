# Changelog

## 0.5.0 — Gedeelde aandacht en een eigen hardwarekern

- Drie bewegingen per spoor met concurrerende tegelcontroles op basis van onzekerheid, lokaal bewijs en mogelijke gevolgen. Brongebonden koppeling van vertraagde metingen.
- Nieuwe opties `--predict`, `--tiles` en `--hz` voor watch en stress. De bestaande routes en hun instellingen blijven bruikbaar.
- [Scenariolab](docs/forecast/README.md) met zes proeven, een zelfstandig afspeelbare export en een tijdlijn van werkelijke aanvragen.
- `forecast-bench` vergelijkt 0.4, dezelfde modelkopieën en adaptieve planning. Een aparte serie meet zes niveaus van reservering.
- [Hardwarekern](hardware/README.md) met eenmalige prioriteitskaart, normale en vervroegde interrupt, Verilator-co-simulatie en generieke synthese.

## 0.4.0 — Voorspellen bij bewegende camera

- Schatting van camerabeweging en belichting uit de pixels. Nieuw zichtbare randen krijgen een eigen masker.
- Tijdelijke objectsporen met bronklok, verplaatsing, schijnbare groei, oplopende onzekerheid en een begrensde geschiedenis voor late resultaten.
- `--motion` toont sporen op eigen video. `--feedback` voegt gewone hercontroles en beschermde aanvragen bij onverwachte afwijkingen toe.
- [Bewegingslab](docs/motion/README.md) met twee onafhankelijke virtuele camera’s, vier scenario’s, vijf seeds, een controle zonder terugkoppeling, een offline export en een proef met NanoDet op twee opnamen en een verschuivende uitsnede.
- Tests voor onder meer vertraagde resultaten, scènewissels, kleurverandering bij gelijke helderheid, afdekking, terugkaatsing, pariteit met de native scan en bediening in Chromium.

## 0.3.0 — Aandacht vóór herkenning

- Volledige BGR-invoer uit lokale video, bronklok, regionale revisies en onveranderlijke beeldversies voor NanoDet.
- Onafhankelijke inferentieworker met een begrensde rij voor plotselinge veranderingen, vervanging van gewoon werk en registratie van fouten en verlies.
- Videolab met twee opgenomen proeven, een live verwerking van bestanden, een offline HTML-export en een Chromium-test.
- Linux C++17-vergelijking naast OpenCV, plus vijf gepaarde rondes met controle op identieke uitkomsten.
- Twee opgenomen video’s, handmatige vensters, timerfasen, een montage van 100 ms en een stresstest met 500 ms extra wachttijd. Zie [Videolab](docs/vision/README.md).


## 0.2.0 — Predictive Vision Lab

Deze uitbreiding bouwt voort op de oorspronkelijke repositorysnapshot `9db5e3a9b1685c23d62cfe4db3dfecb033c7ae1d`.

- De losse consoleproef uitgebreid tot een reproduceerbaar experiment met meerdere waarnemingsstrategieën.
- Een hoofdstrategie met volledige beelddekking, een vroege aandachtslaag, geselecteerde updates van een visueel model en herkenning uit dat model toegevoegd; de vijf eerdere benaderingen blijven beschikbaar als directe-beeldreferenties.
- De gesimuleerde wereld gescheiden van het interne model van iedere strategie.
- Gebeurtenislabels alleen beschikbaar gemaakt voor de beoordeling, niet voor de detector.
- Interactieve browserweergave en export voor het vergelijken en terugkijken van experimenten toegevoegd.
- Een optionele videoproef toegevoegd die drie eigen stille MP4's encodeert, decodeert en de gedecodeerde pixels via dezelfde modelketen beoordeelt.
- Verwerkingstijd, detectie en een hypothetisch kostenmodel afzonderlijk benoemd.
- Regressietests en documentatie voor gebruik, architectuur en vervolgstappen toegevoegd.

## Oorspronkelijke demonstrator — `9db5e3a`

De oorspronkelijke versie bestaat uit `README.md` en `demo.py`: een 10×10-raster, willekeurig ingevoegde afwijkingen, een vast meetraster en tekstuitvoer. Deze versie maakt het basisidee zichtbaar, maar heeft geen reproduceerbare vergelijking of afzonderlijke evaluatie.
