# Backlog

Ideeën voor later. Er is nog niets van gebouwd en er staat geen datum bij.

## Instelbare meetfouten van de sensoren

**Waarom.** De gesimuleerde sensoren meten perfect. Plugins in Signal K die meetfouten corrigeren, zoals
[Advanced Wind](https://github.com/Asw1n/advancedwind) en
[Speed and Current](https://github.com/Asw1n/speedandcurrent), geven daardoor een verschil met de simulator. Met
instelbare fouten is te testen of zo'n correctie klopt: de plugin hoort dan weer uit te komen op de waarde die de
simulator kent.

**Welke fouten.** Elk apart in te stellen:

| Fout | Gevolg voor wat de sensor zendt |
| --- | --- |
| Scheve windmeter | vaste afwijking van de schijnbare windhoek |
| Helling van de mast | te lage schijnbare windsnelheid, volgens de cosinus van de helling |
| Beweging van de mast | extra wind door slingeren en stampen, afhankelijk van de hoogte van de windmeter |
| Upwash | andere windhoek aan de wind, door de zeilen |
| Fout van het log | afwijkende snelheid door het water, afhankelijk van snelheid en helling |

**Uitgangspunten.**

- Standaard staan alle fouten uit, zodat er zonder keuze niets verandert.
- De fouten veranderen alleen wat de sensoren zenden, niet hoe de boot vaart.
- Bij **Boot** blijft de juiste waarde zichtbaar, naast wat de sensor zendt en wat Signal K terugstuurt.

**Klaar als** Advanced Wind met dezelfde instellingen als de simulator een ware wind geeft die binnen een vooraf gekozen
marge gelijk is aan die van de simulator, en Speed and Current een ingestelde fout van het log terugvindt.

**Nog uitzoeken.** De rekenregels en de tekens (bakboord of stuurboord) die de plugins gebruiken, en welke marge haalbaar
is met de ruis en de golven van de simulator.
