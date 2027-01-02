# Een eigen aandachtslaag voor de camera

[grid_frontend.sv](grid_frontend.sv) is een synthetiseerbare SystemVerilog-kern. Hij vergelijkt op elke geldige klokflank één camerapixel met één verwachte modelpixel. Hij produceert tegelvlaggen voor het beeldmodel en een aparte interrupt voor snelle aandacht. De herkenner heeft geen ingang waarmee hij de scanner kan stilzetten.

```mermaid
flowchart TD
    C["Camerastroom"] --> P["Pixelvergelijking in RTL"]
    E["Verwacht beeld uit modelgeheugen"] --> P
    P --> I["Interrupt met tegeladres"]
    P --> G["Actief, urgent, gewijzigd"]
    C --> M["Model bijwerken"]
    G --> M
    M --> D["Herkenning op vaste kopie"]
    M --> S["Scenario’s en tegelkeuze"]
    D --> S
    S --> A["Adressen voor volgende beeld"]
    A --> P
    M --> E
```

De huidige co-simulatie levert beide pixelstromen uit software. De [software](../optimus_grid/vision/motion.py) schat beweging en belichting en berekent de verwachte pixels. De detector leest alleen de modelkopie. De terugkoppeling naar de kern bevat uitsluitend tegeladressen voor het **volgende** beeld. De proef gebruikt de interrupt als gemeten signaal. Hij stuurt geen motoren aan en wordt in deze opstelling niet naar een echte processor geleid.

## Interface

| Signaal | Afspraak |
| --- | --- |
| `clk`, `rst`, `valid` | Eén klokdomein. Synchrone reset, daarna linksboven beginnen. Alleen geldige pixelparen laten de rastertellers lopen. Per regel exact WIDTH geldige paren, per beeld HEIGHT regels. Na dataverlies opnieuw synchroniseren via reset aan de beeldgrens. |
| `camera_bgr`, `expected_bgr` | Gelijktijdig, blauw in bits 7–0, groen 15–8 en rood 23–16. De bron regelt uitlijning en tijdstip. Geen terugdruk. |
| `watch_ready`, `watch_set`, `watch_address` | Als ready hoog is, zet set één bit in de nieuwe kaart. Gebruik de index `rij * aantal_kolommen + kolom`. Herhalen mag. |
| `watch_commit` | Accepteer bij ready, desgewenst tegelijk met het laatste adres. De eerste geldige pixel neemt de kaart in één keer over. Tijdens die pixel is ready laag. Een ontbrekende of onafgemaakte kaart geeft alleen de normale scan. De afzender moet achterstallige opdrachten voor al begonnen frames laten vallen. |
| `tile_valid`, `tile_col`, `tile_row`, `flags` | Geldig bij het laatste pixelpaar van elke tegel. Bits 0, 1, 2 zijn respectievelijk actief, urgent en gewijzigd. Ook gedeeltelijke randtegels tellen mee. De ontvanger moet de uitgangen tijdig overnemen. |
| `wake`, `irq`, `irq_ack` | Wake pulseert op een drempelovergang. IRQ houdt de eerste oorzaak en coördinaten vast tot bevestiging. Een gelijktijdige nieuwe melding wint. Latere pulsen worden niet in een rij opgeslagen. |
| `irq_col`, `irq_row`, `irq_watched` | Locatie van de eerste melding. Watched duidt op de gevoeligere eerste treffer. |
| `frame_done` | Eén klok tegelijk met de laatste tegel van het beeld. |

Het maximum van de drie absolute kleurverschillen bepaalt de uitkomst. Standaard telt een verschil vanaf 38 mee en vanaf 128 als sterk. Vier gewone verschillen of één sterk verschil activeren een tegel. Bij minder dan vier pixels volstaat ook verandering van alle pixels boven de gewone drempel. Vier sterke verschillen maken de tegel urgent. Elk verschil zet de revisievlag.

De normale interrupt volgt direct bij de vierde sterke pixel in een tegel. In een gekozen tegel komt er ook bij de **eerste** sterke pixel een puls. De normale drempel blijft intact. Eén hete pixel kan dus extra aandacht vragen. Dit is een afzonderlijk signaal naast de ruimtelijke verrassingsdetectie in software.

## Reproduceren

Installeer op Linux naast de [videopakketten](../requirements-vision.txt) ook een C++-compiler, Make, Verilator en Yosys. Voer in de projectmap uit.

```bash
verilator --lint-only -Wall hardware/grid_frontend.sv
yosys -p 'read_verilog -sv hardware/grid_frontend.sv; synth -top grid_frontend; check -assert; stat'
python3 -m unittest tests.test_rtl -v
python3 -m hardware.check
```

[sim.cpp](sim.cpp) klokt de uit de HDL gebouwde schakeling. [rtl.py](rtl.py) levert de pixelparen en leest de signalen. [check.py](check.py) voert elk paar beelden tweemaal door de kern, met en zonder kaart. Beide uitvoerreeksen moeten per tegel en per vlag overeenkomen met de OpenCV-referentie. Alleen de tweede stuurt de volgende modelupdate. De eerste opname per scène initialiseert het geheugen. Alle 100 volgende beelden worden vergeleken. Hier geldt het livebudget van 5 aanvragen per seconde met twee starttegoeden. Deze meting staat los van de CPU-vergelijking.

## Wat er gemeten is

Verilator 5.48.1 en generieke synthese met Yosys 0.72. Bij 576 × 324 en tegels van 24 × 24 geeft synthese 3.139 generieke cellen en nul structurele fouten bij `check -assert`. De logica bewaart 24 × 7 bits voor de lopende tegelrij en twee kaarten van 336 bits. De aantallen geven geen klokfrequentie, FPGA-bezetting of energieverbruik aan.

| Scène | Vergelijkingen | Gewone melding | Met kaart | Eerste melding eerder | Alleen met kaart |
| --- | ---: | ---: | ---: | ---: | ---: |
| Terugkaatsing | 100 | 73 | 74 | 65 | 1 |
| Twee ballen | 100 | 85 | 88 | 35 | 3 |
| Lege hal | 100 | 0 | 0 | 0 | 0 |

De 600 rasters leverden identieke tegelvlaggen op. Bij de terugkaatsing in frame 59 meldt tegel 179 zich op klok 98.185 met voorselectie en 98.761 zonder. Dat is één beeldregel eerder. Een raster telt hier 186.624 geldige klokflanken. De teller begint bij het eerste pixelpaar. De driver schrijft de kaart in een pauze vooraf, maximaal twaalf adressen en één commit. De [ruwe resultaten](../web/interrupts.json) vermelden deze extra kloktikken als `setup`. Ze tellen mee bij een berekening vanaf het begin van de schrijfpauze. De ingang kan ook tijdens de voorgaande scan worden geladen.

De vier extra meldingen zijn geen vier bewezen gevaren. De standaarddrempel werd in die frames nergens gehaald. De tests controleren afzonderlijk ruis, een felle pixel, onderbroken invoer, een onvolledige kaart, een nieuwe treffer bij bevestiging en tegels van één pixel.

## Grens van deze uitvoering

Een fysiek ontwerp heeft nog een camerabrug, een bron voor verwachte pixels, modelgeheugen, buffering, een besturingsbus en een interruptverbinding nodig. Voor een slapende hoofdprocessor moet ook het geheugenpad autonoom werken. De huidige bewegingscorrectie vereist nog CPU-werk aan het beeld. Bij een vaste camera kan een eerste bordproef direct de laatste modelversie uit geheugen lezen. Test vervolgens camerabeweging en de kosten van verversing.

Op een bord moeten kloksluiting, geheugenbandbreedte, uitlijning, foutafhandeling en de tijd tot daadwerkelijke softwareactie worden gemeten. In de simulator zijn de kosten voor pixeltransport, geheugen, OS en processorontwaken onbekend. Er is geen fysieke veiligheidsfunctie gevalideerd.
