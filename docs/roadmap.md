# Vervolgstappen

De [videoproeven van 0.3](vision/README.md) tonen afzonderlijke aandacht en neurale herkenning, inclusief een vertraagde worker, een gecontroleerde korte gebeurtenis en een CPU-vergelijking. De volgende vragen zijn nog open.

## Wanneer is selectief verversen beter?

Vergelijk op langere, vooraf apart gehouden opnamen een vaste timer, volledige verversing op aandachtsmomenten en selectief modelonderhoud. Gebruik meer camera's, een bewegende camera, weinig contrast, tijdelijke afdekking, drukke achtergronden en langdurige rust. Meet ook foutmeldingen per minuut, verdwenen doelen en verkeerde classificaties. Vergrendel drempels vóór de eindmeting. De huidige vensters meten alleen gewenste treffers. Een timer scoorde al eens beter bij minder CPU-gebruik.

## Beweging en onzekerheid

De videoroute vergelijkt met een behouden kleurbeeld. Een bewegende camera kan bijna alle tegels veranderen. Schat de eigen beweging, publiceer een geldigheidskaart voor nieuw zichtbare randen en laat onzekere regio's opnieuw beoordelen. Maak later onderscheid tussen een waargenomen positie en een geschatte positie van een object. Houd rekening met gewijzigde context buiten de begrenzing van het object.

## Python of C++?

De simulator blijft een Python-referentie. Het videolab gebruikt OpenCV of de optionele Linux C++17-kern voor de vergelijking. Draai `python -m optimus_grid.vision.compare_scan` voor de pariteitscontrole en meting. Meet vervolgens op de doelhardware ook decodering, kopieën, voorbewerking, overdracht, inferentie en energie. Alleen het tijdsverschil voor de scan rechtvaardigt nog geen port van de rest van de applicatie.

## Hardware en falen

Begin met één bord en dezelfde gelabelde clips. Een Radxa of een Pi met Hailo vraagt eigen metingen en een gecontroleerde modelconversie. Beperk de invloed van de browser en test ook overbelasting, een permanent vastgelopen worker, sensoruitval en herstel. De huidige thread kan na een exception verder, maar een vastgelopen native aanroep vereist onafhankelijke supervisie.

Aandacht is een aanwijzing voor nieuwe interpretatie. Posities, diepte, botsingsrisico en reacties van een fysiek regelsysteem vergen aparte validatie. De huidige software bestuurt geen motoren.
