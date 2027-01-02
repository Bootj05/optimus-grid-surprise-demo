# Videoproeven

## Wat deze proef toevoegt

De gewone simulator levert numerieke beelden rechtstreeks aan de waarnemingsketen. `video-tests` maakt daar eerst echte MP4-bestanden van en decodeert die bestanden vervolgens opnieuw. De beoordeling gebruikt de **gedecodeerde pixels**, zodat kwantisatie en videocompressie daadwerkelijk tussen de bron en het model zitten.

De inhoud bestaat uit zelfgegenereerde, stille grijswaardeanimaties. Dit is geen validatie op opnamen van echte mensen, objecten of omgevingen.

De repository bevat al een uitgevoerde standaardproef: [transient.mp4](video-tests/transient.mp4), [crossing.mp4](video-tests/crossing.mp4), [mixed.mp4](video-tests/mixed.mp4) en het [rapport](video-tests/report.json). De [benchmarktoelichting](benchmark-results.md) bespreekt de uitkomsten.

## Benodigd en starten

Naast Python zijn hiervoor `ffmpeg` en `ffprobe` op `PATH` nodig, met een FFmpeg-build die de `libx264`-encoder bevat. Deze afhankelijkheden zijn alleen nodig voor de videoproef; de browserdemonstrator en gewone simulator werken zonder.

```bash
python3 demo.py video-tests --output results/video-tests --seed 7 --frames 120
```

De opdracht maakt:

| Bestand | Inhoud |
| --- | --- |
| `transient.mp4` | Een object dat kort zichtbaar is |
| `crossing.mp4` | Een object dat door het beeld beweegt |
| `mixed.mp4` | Gecombineerde gebeurtenissen, belichting en eigen beweging |
| `report.json` | Bestandsmetadata, pixelverschillen en resultaten vóór en na videocompressie |

De standaardproef gebruikt 120 frames per clip bij 20 beelden per seconde: zes seconden per video. Het bronraster is 30×20 en wordt voor het videobestand tot 360×240 vergroot. De clips bevatten geen audiostream. `--frames` accepteert 12 tot en met 600 frames. Een herhaalde run op dezelfde uitvoermap vervangt de gelijknamige clips en het rapport.

## De volledige route

1. De seed en het scenario genereren beeldwaarden, tijdstempels en afzonderlijke gebeurtenislabels.
2. De beeldwaarden worden omgezet naar 8-bit grijswaarden. Iedere logische broncel wordt als een blok van 12×12 pixels weergegeven.
3. FFmpeg schrijft een stille H.264-MP4 met `libx264`, CRF 18 en pixelformaat `yuv420p`.
4. FFprobe leest de werkelijk geschreven metadata. FFmpeg decodeert vervolgens het MP4-bestand naar grijswaardepixels in presentatievolgorde.
5. Alle gedecodeerde pixels van elk oorspronkelijk blok dragen bij aan het gemiddelde voor die logische broncel.
6. De aldus gereconstrueerde beelden gaan door dezelfde `run_frames`-keten als de andere experimenten. Bij `sentinel` is de route: waarneming → vergelijking en aandacht → modelupdate → herkenning uit de modelsnapshot.
7. De evaluator vergelijkt de resultaten met de oorspronkelijke gebeurtenismaskers. Die maskers gaan niet naar de strategieën of de herkenner.

De procedure controleert het aantal gedecodeerde frames en de framerate. Een onverwacht aantal frames wordt niet stilletjes afgeknipt tot een passende lengte.

## Waarom blokgemiddelden hier passen

De video is bewust gemaakt uit vergrote, vrijwel uniforme cellen. Het gemiddelde van alle pixels in zo'n blok reconstrueert daarom de bedoelde logische invoer beter dan slechts één punt uit het videobeeld nemen.

Dit is **geen garantie voor kleine objecten in willekeurige video**. Een object van één fysieke pixel kan verdwijnen wanneer het met een groot blok wordt gemiddeld. De proef laat ook niet zien dat de huidige Python-kern volledige camerabeelden op hoge resolutie binnen een robotdeadline verwerkt. Zij test de daadwerkelijk geëncodeerde en gedecodeerde versie van deze specifieke rasteranimaties.

Eigen camerabeweging wordt nog steeds als ideale verschuiving vanuit het bronscenario aangeleverd. De software schat die beweging niet uit de MP4.

## Het rapport lezen

`video_pipeline` beschrijft bron, codec, framerate, vergroting, pooling en bewegingsinvoer. `tools` legt de gebruikte FFmpeg- en FFprobe-versies vast. Per clip staan:

| Veld | Betekenis |
| --- | --- |
| `video_metadata` | Gelezen codec, afmetingen, framerate, duur, aantal frames, audiostreams en bestandsgrootte |
| `pixel_roundtrip` | Gemiddelde en maximale absolute afwijking tussen de oorspronkelijke en gedecodeerde celwaarden, op schaal 0–1 |
| `source_summary` | Strategie-uitkomsten op de oorspronkelijke numerieke beelden |
| `decoded_summary` | Strategie-uitkomsten op de werkelijk gedecodeerde videobeelden |
| `decoded_events` | Aandachts- en detectie-uitkomsten per gebeurtenis en strategie na decodering |

Gebruik `decoded_summary` voor uitspraken over deze videoproef. Een aandachtssignaal telt ook hier niet automatisch als objectherkenning. Een verschil met `source_summary` kan veroorzaakt zijn door kwantisatie, compressie of de omzetting naar grijswaarden.

De gerapporteerde algoritmetijden zijn Python-metingen. Zij sluiten het maken, inlezen en decoderen van de video uit en zijn dus geen totale videovertraging. Modelkosten blijven aannames. Frames en bronwaarden zijn reproduceerbaar met dezelfde configuratie en seed; exacte MP4-bytes en verwerkingstijden kunnen tussen toolsversies en machines verschillen.
