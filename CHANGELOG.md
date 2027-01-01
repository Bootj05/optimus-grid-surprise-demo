# Changelog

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
