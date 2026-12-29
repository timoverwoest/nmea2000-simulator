# NMEA 2000 Simulator voor Home Assistant

[English](README.md) | **Nederlands**

Een app (add-on) die een boot met een NMEA 2000-netwerk nabootst. Gebruik hem om een Signal K-server
of een Home Assistant voor een boot thuis te testen en te ontwikkelen, via wifi.

- Zendt en ontvangt **alle openbaar bekende PGN's**: 647 definities van 346 PGN's.
- **Samenhangende waarden**: koers, wind, snelheid, helling, positie en diepte komen uit één
  bootmodel, elk PGN op zijn eigen interval.
- **Twee uitrustingen**: alles, of een voorbeeldboot met bestaande modellen van Airmar, Garmin,
  B&G en Yacht Devices.
- **Echt netwerkgedrag**: de apparaten claimen een adres en beantwoorden verzoeken.
- **Webinterface** in Home Assistant, in het Nederlands en Engels.

**Alleen voor een testopstelling. Verbind de app nooit met een echte boot.**

## Installeren

1. Ga in Home Assistant naar **Settings** > **Apps** > **Install app**.
2. Open het menu, kies **Repositories** en voeg het adres van deze repo toe, met `#stable` erachter.
3. Installeer **NMEA 2000 Simulator** en start de app.

Home Assistant bouwt de image op je eigen apparaat. De eerste installatie duurt enkele minuten.

De gatewaypoorten hebben geen wachtwoord, want dat kennen deze protocollen niet. Zet ze nooit open
naar internet.

## Stand van zaken

| Onderdeel | Stand op 2026-12-30 |
| --- | --- |
| Versie | 0.2.0 |
| Tests | 185 geslaagd op macOS en in de CI, ook over echte TCP- en UDP-verbindingen |
| Webinterface | bekeken in de browser: breed en telefoon, licht en donker, Nederlands en Engels |
| Bouwen als app | de CI bouwt de image voor amd64, start hem en controleert elke poort; **nog niet getest** op een apparaat met Home Assistant |
| Echte Signal K en Home Assistant | **nog niet getest** |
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

Dit project is niet verbonden aan Airmar, B&G, Garmin, Yacht Devices of de National Marine
Electronics Association. Productnamen dienen alleen om de nagebootste apparaten te beschrijven.
