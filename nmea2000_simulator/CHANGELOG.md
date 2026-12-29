# Changelog

## 0.2.0 - 2026-12-30

- **Voorbeeldboot met wifi-gateway.** De Yacht Devices YDWG-02 staat er nu als zevende apparaat in.
- **Verbinden zoals aan boord.** De uitleg gebruikt voor Home Assistant nu type `text` op poort 1457,
  het formaat van de YDWG-02, in plaats van `ebyte`.
- **Eén gateway, zoals aan boord.** Poort 1457 laat hooguit drie TCP-verbindingen toe, net als een
  YDWG-02. De poorten 60002 en 8881 staan bij een nieuwe installatie uit; zet ze zo nodig aan bij de
  netwerkinstellingen van de app.

## 0.1.0 - 2026-12-30

- **Eerste versie.** Gesimuleerde boot met twaalf apparaten op een virtueel NMEA 2000-netwerk.
- **Alle PGN's uit canboat 10.2.0** zijn te zenden en te ontvangen: 647 definities van 346 PGN's.
- **Uitrusting "Alles" of "Voorbeeldboot"**: twaalf algemene apparaten, of zes bestaande modellen
  van Airmar, Garmin en B&G.
- **Gateways** voor Yacht Devices RAW (TCP en UDP), Actisense N2K ASCII en EBYTE CAN.
- **Webinterface** in het Nederlands en Engels: overzicht, zenden, ontvangen en verbindingen.
