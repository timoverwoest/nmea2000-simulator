# Welke PGN's, en hoe realistisch

## Wat "alle" betekent

De officiële NMEA 2000-database is niet openbaar. De simulator gebruikt de database van canboat
10.2.0, die ook Signal K gebruikt: 655 definities, waarvan 8 alleen opvangen wat onbekend is. De
overige 647 definities, van 346 PGN's, kan de simulator zenden en ontvangen. Niet-gepubliceerde
PGN's van fabrikanten ontbreken; die zend je als eigen bytes en zie je bij ontvangst als
"onbekend".

Van 540 definities is volgens canboat iets niet volledig bekend. De webinterface meldt dat.

## Waar de waarden vandaan komen

1. **Bootmodel** (`simulation/world.py` en `providers.py`): de gangbare PGN's. De waarden hangen
   samen: meer wind geeft meer helling en snelheid, de motor laadt de accu en verbruikt brandstof.
2. **Afgeleid** (`synthesis.py`): de overige PGN's. Elk veld krijgt een rustig bewegende waarde die
   past bij de eenheid en binnen het bereik van de database. Geldig, maar niet samenhangend.
3. **Hele bereik:** elk veld loopt van laagste naar hoogste waarde. Om grenzen te testen.

Een vaste waarde gaat altijd voor.

## Hoe vaak

Het interval komt uit canboat. Staat het daar niet in, dan gebruikt de simulator een vaste keuze:
AIS volgens de gebruikelijke meldtijden, en anders 1 seconde voor een enkel frame, 2,5 seconde
voor een fast packet en 5 seconden voor fabrikant-PGN's. De webinterface meldt zo'n aanname.

Netwerkbeheer (zoals 59904, 60928 en 126996) zendt de simulator nooit op een vast interval, want
dat verstoort het netwerk. De apparaten zenden het op het juiste moment, en je kunt het los zenden.

De **busbelasting** is een schatting voor een echte bus van 250 kbit/s. Over wifi geldt die grens
niet, maar boven ongeveer 50% is de situatie aan boord niet realistisch meer.

## De database vernieuwen

Download de nieuwe `canboat.json` van een release van canboat en vergelijk:

```bash
python3 tools/check_database.py pad/naar/canboat.json
```

Vervang daarna `nmea2000_simulator/n2ksim/data/canboat.json` en draai de tests. Die bouwen,
splitsen en ontleden elke definitie.
