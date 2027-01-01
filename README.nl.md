# NMEA 2000 Simulator voor Home Assistant

[English](README.md) | **Nederlands**

Een app (add-on) die een boot met een NMEA 2000-netwerk nabootst. Gebruik hem om een Signal K-server
of een Home Assistant voor een boot thuis te testen en te ontwikkelen, via wifi.

- Zendt en ontvangt **alle openbaar bekende PGN's**: 647 definities van 346 PGN's.
- **Samenhangende waarden**: koers, wind, snelheid, helling, positie en diepte komen uit één
  bootmodel, elk PGN op zijn eigen interval.
- **Twee uitrustingen**: alles, of een voorbeeldboot met bestaande modellen van Airmar, Garmin,
  B&G, Raymarine en Yacht Devices.
- **Je eigen boot**: zet instrumenten aan en uit, voeg ze toe, wijzig ze, of importeer een JSON-bestand.
- **Een zeekaart** met de boot, vectoren voor snelheid, stroming en wind, en de schepen eromheen.
- **Sturen**: een koers of een hoek met de wind houden, naar een waypoint varen (om land en ondiep water heen, ook kruisend), slingeren, of een
  vaste roerhoek.
- **Herkomst van elke waarde**: verzonden door een instrument, ontvangen, van internet, of alleen berekend.
- **Je eigen polar**: laad een CSV-bestand, en stel in hoe goed de boot gezeild wordt.
- **Je eigen jacht**: geef afmetingen op, bekijk polar, helling en verlijering in grafieken, en bewaar alles in een
  JSON-bestand.
- **Meetfouten**: laat windmeter, log, kompas en hellingsensor verkeerd meten, en kijk of je server dat corrigeert.
- **Echte omstandigheden**: weer, golven, getij, stroming, diepte en AIS-schepen op de plek van de gesimuleerde
  boot. Uit te zetten.
- **Echt netwerkgedrag**: de apparaten claimen een adres en beantwoorden verzoeken.
- **Een wifi-gateway zoals aan boord**: drie servers zoals die van een Yacht Devices YDWG-02, met
  NMEA 0183 voor apps op telefoon of tablet en RAW voor Signal K en Home Assistant.
- **Zenden en ontvangen** hebben elk een eigen knop. Na de installatie staan ze uit.
- **De bus werkt als een echte kabel**: 250 kbit/s voor zenden en ontvangen samen, met voorrang op
  prioriteit.
- **Een melding als de bus overbelast is**, want dat kan aan boord dan ook gebeuren.
- **Bescherming** tegen overbelasting van je Home Assistant.
- **3D-beeld** van het jacht op zee, met golven, zeilen en kielzog. Je eigen apparaat tekent het.
- **Webinterface** in Home Assistant, in het Nederlands en Engels, met alle instellingen.

![Schema: een gesimuleerde boot, een gateway met drie servers, en de verbonden apps en servers](docs/images/setup-nl.svg)

**Alleen voor een testopstelling. Verbind de app nooit met een echte boot.**

## Installeren

1. Ga in Home Assistant naar **Settings** > **Apps** > **Install app**.
2. Open het menu, kies **Repositories** en voeg het adres van deze repo toe, met `#stable` erachter.
3. Installeer **NMEA 2000 Simulator** en start de app.
4. Open de webinterface en zet **Zenden** en **Ontvangen** aan.

Home Assistant bouwt de image op je eigen apparaat. De eerste installatie duurt enkele minuten.

De gatewaypoorten hebben geen wachtwoord, want dat kennen deze protocollen niet. Zet ze nooit open
naar internet.

## Webinterface

Bij **Kaart** zie je waar de boot vaart, en waar elke waarde vandaan komt:

![De boot op een zeekaart met vectoren, en ernaast elke waarde met zijn herkomst](docs/images/map-nl.png)

Kaartgegevens © [OpenStreetMap](https://www.openstreetmap.org/copyright)-bijdragers, zeetekens ©
[OpenSeaMap](https://www.openseamap.org/)-bijdragers (CC BY-SA).

Onder de kaart open je het 3D-beeld:

![Het jacht op zee in 3D, hellend aan de wind met bolle zeilen en een kielzog](docs/images/scene.jpg)

Is er meer verkeer dan de bus aankan, dan staat er op elke pagina een melding:

![De melding over een overbelaste bus, met de vertraging en de PGN's die waarden missen](docs/images/overload-nl.png)

Bij **Verbindingen** stel je de gateway in. **Zoals aan boord** zet de standaard terug:

![De instellingen van de drie servers en van UDP](docs/images/connections-nl.png)

## Stand van zaken

| Onderdeel | Stand op 2027-01-01 |
| --- | --- |
| Versie | 0.12.0 |
| Tests | 633 geslaagd op macOS en in de CI, ook over echte TCP- en UDP-verbindingen |
| Webinterface | bekeken in de browser: breed en telefoon, licht en donker, Nederlands en Engels |
| Belasting | gemeten op een Mac: ongeveer 4% van een processorkern met drie clients, 26% als twee clients de app overspoelen; op een Intel NUC met Home Assistant 7 tot 8% van een kern en 39 MB geheugen met alleen Signal K verbonden |
| Bouwen als app | de CI bouwt de image voor amd64, start hem en controleert elke poort; versie 0.2.0 draait op een Intel NUC met Home Assistant; **nog niet getest** op aarch64 |
| Echte Signal K | werkt in beide richtingen over RAW op TCP-poort 1457; Signal K stuurt onder meer ware wind (130306) en prestaties (130824) terug; de meetfouten zijn **nog niet getest** met een echte Signal K |
| App op iOS | werkt; schepen (AIS) in de app **nog niet getest** |
| Live weer, golven, getij, stroming en diepte | getest met de echte diensten; getij en stroming zijn **niet vergeleken** met metingen |
| Live AIS | getest met een opname van 1646 echte berichten; **nog niet getest** met een doorlopende verbinding |
| Home Assistant als client | **nog niet getest** |
| PGN's van de voorbeeldboot | uit de documentatie van de fabrikanten; een deel van de intervallen is een **aanname** |

## Documentatie

| Onderwerp | Document |
| --- | --- |
| Gebruiken en servers verbinden | [DOCS.md](nmea2000_simulator/DOCS.md) |
| Installeren, updaten en uitbrengen | [docs/releasen.md](docs/releasen.md) |
| De uitrusting van de voorbeeldboot | [docs/voorbeeldboot.md](docs/voorbeeldboot.md) |
| Welke PGN's, en hoe realistisch | [docs/pgns.md](docs/pgns.md) |
| Opbouw van de code | [docs/architectuur.md](docs/architectuur.md) |
| De API van de webinterface | [docs/api.md](docs/api.md) |
| Bronnen | [docs/bronnen.md](docs/bronnen.md) |
| Ideeën voor later | [docs/backlog.md](docs/backlog.md) |

## Ontwikkelen

```bash
pip install -r requirements-dev.txt
```

```bash
python3 nmea2000_simulator/main.py --dev --data /tmp/n2ksim
```

De webinterface staat dan op poort 8099 van je computer. Met `--dev` luistert de app alleen lokaal.
Draai voor een commit:

```bash
ruff format . && ruff check . && python3 -m pytest
```

De CI controleert daarnaast Prettier en ESLint met de regels van de Home Assistant-frontend, en
bouwt en start de image.

## Licentie

[Apache License 2.0](LICENSE).

De PGN-database is een ongewijzigde kopie van `canboat.json` van
[canboat](https://github.com/canboat/canboat), ook onder de Apache License 2.0. Zie
[LICENSE-canboat.txt](nmea2000_simulator/n2ksim/data/LICENSE-canboat.txt).

Dit project is niet verbonden aan Airmar, B&G, Garmin, Raymarine, Yacht Devices of de National Marine
Electronics Association. Productnamen dienen alleen om de nagebootste apparaten te beschrijven.
