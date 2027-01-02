# Vervolgstappen

Het [scenariolab van 0.5](forecast/README.md) verdeelt extra tegelcontroles over drie mogelijke bewegingen per spoor. De [hardwarekern](../hardware/README.md) verwerkt pixelparen en kan al tijdens een beeld een interrupt geven. De eerste proeven tonen ook vier extra meldingen. De volgende stap is het apart meten van die meldingen bij sensorruis en het bouwen van een zelfstandig geheugenpad op een bord.

Het [bewegingslab van 0.4](motion/README.md) test nu eigen camerabeweging, kort objectgeheugen en afwijkingen van een voorspelling. De [videoproeven van 0.3](vision/README.md) tonen afzonderlijke aandacht en neurale herkenning, inclusief een vertraagde worker, een gecontroleerde korte gebeurtenis en een CPU-vergelijking. De volgende vragen zijn nog open.

## Wanneer is selectief verversen beter?

Vergelijk op langere, vooraf apart gehouden opnamen een vaste timer, volledige verversing op aandachtsmomenten en selectief modelonderhoud. Gebruik meer camera's, een bewegende camera, weinig contrast, tijdelijke afdekking, drukke achtergronden en langdurige rust. Meet ook foutmeldingen per minuut, verdwenen doelen en verkeerde classificaties. Vergrendel drempels vóór de eindmeting. De huidige vensters meten alleen gewenste treffers. Een timer scoorde al eens beter bij minder CPU-gebruik.

## Beweging en onzekerheid

Test de huidige correctie bij verplaatsing met sterke parallax, weinig textuur, reflecties en bewegende voorgronden. Bepaal op vooraf gescheiden opnamen hoe vaak het signaal ten onrechte afgaat. Bij één van de vijf gewone doorgangen in 0.4 was er een onterechte melding. Meet ook hoe vaak twee kruisende objecten van spoor wisselen. Kalibreer de onzekerheidsstraal voordat je er een waarschijnlijkheid aan verbindt. Herhaal de budgetproef op andere videobronnen met wisselende starttijd en langere afdekkingen. Beoordeel hoe vaak de verkeerde identiteit behouden blijft.

## Python of C++?

De simulator blijft een Python-referentie. Het videolab gebruikt OpenCV of de optionele Linux C++17-kern voor de vergelijking. Draai `python -m optimus_grid.vision.compare_scan` voor de pariteitscontrole en meting. Meet vervolgens op de doelhardware ook decodering, kopieën, voorbewerking, overdracht, inferentie en energie. Alleen het tijdsverschil voor de scan rechtvaardigt nog geen port van de rest van de applicatie.

## Hardware en falen

Begin met één bord en dezelfde gelabelde clips. Een Radxa of een Pi met Hailo vraagt eigen metingen en een gecontroleerde modelconversie. Beperk de invloed van de browser en test ook overbelasting, een permanent vastgelopen worker, sensoruitval en herstel. De huidige thread kan na een exception verder, maar een vastgelopen native aanroep vereist onafhankelijke supervisie.

Aandacht is een aanwijzing voor nieuwe interpretatie. Posities, diepte, botsingsrisico en reacties van een fysiek regelsysteem vergen aparte validatie. De huidige software bestuurt geen motoren.
