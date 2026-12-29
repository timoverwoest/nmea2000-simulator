# NMEA 2000 Simulator

De app doet zich voor als een NMEA 2000-gateway op je wifi. Je servers verbinden ermee zoals aan
boord met een echte gateway. Ze krijgen de gegevens van een gesimuleerde boot, en wat ze zelf
zenden zie je in de webinterface.

> **Alleen voor een testopstelling.** Verbind de app nooit met het netwerk van een echte boot. De
> gegevens zijn verzonnen en lijken echt, ook voor een stuurautomaat.

## Zoals aan boord

Aan boord loopt alle NMEA 2000-data via één wifi-gateway, in beide richtingen. Zo bootst de app dat na:

```
gesimuleerde apparaten ── NMEA 2000 ── YDWG-02 (poort 1457) ── wifi ─┬─ Signal K
                                                                     └─ Home Assistant op de boot
```

1. Kies in het **Overzicht** de uitrusting *Voorbeeldboot*.
2. Verbind beide servers met poort 1457, zoals hieronder.
3. Laat de poorten 60002 en 8881 uit; zo staan ze standaard.

Wat een server zendt, komt op het gesimuleerde netwerk en bij de andere server. De zender krijgt het
terug met een `T`, net als bij de echte gateway.

## Je servers verbinden

Gebruik als adres dat van Home Assistant thuis. Elke server kiest één van deze ingangen:

| Poort | Formaat | Voor |
| --- | --- | --- |
| 1457 TCP | Yacht Devices RAW | Signal K en Home Assistant (`text`), aanbevolen |
| 60002 TCP (standaard uit) | Actisense N2K ASCII | Signal K of Home Assistant (`text`) |
| 8881 TCP (standaard uit) | EBYTE CAN | Home Assistant (`ebyte`), als er aan boord een EBYTE zit |
| 1457 UDP | Yacht Devices RAW | alleen als TCP niet kan; vul de UDP-doelen in |

**Signal K:** maak bij de dataverbindingen een NMEA 2000-verbinding met een Yacht Devices
YDWG-02 (RAW) via TCP, met het adres van Home Assistant en poort 1457.

**Home Assistant op de boot:** gebruik de integratie `nmea2000` (tomer-w/ha-nmea2000) met type
`text`, het adres van Home Assistant thuis en poort 1457. De integratie herkent het formaat zelf. Ze
ontvangt alleen; zenden test je met Signal K.

**Net als aan boord met een YDWG-02:** zet op de echte gateway een server op TCP, dataprotocol RAW,
poort 1457 en richting **Both**. Standaard zendt hij NMEA 0183 op poort 1456. Daarna verschilt tussen
thuis en aan boord alleen het adres. De echte gateway laat per server hooguit drie TCP-verbindingen
toe, en de simulator op poort 1457 ook.

Onder **Verbindingen** zie je meteen of een server verbonden is, en of er berichten gemist zijn.
Een server die via Signal K én rechtstreeks verbindt, krijgt alles dubbel.

## De webinterface

- **Overzicht:** kies de uitrusting en het scenario, stuur de boot, verander wind en diepte, en
  bedien het schakelpaneel.
  - *Alles*: twaalf algemene apparaten met 37 PGN's, van motor en accu's tot AIS.
  - *Voorbeeldboot*: zeven apparaten van Airmar, Garmin, B&G en Yacht Devices, met log,
    diepte, helling, trim, watertemperatuur, wind, kompas, roer en gps. De windmeter zendt alleen
    schijnbare wind; ware wind moet de server zelf berekenen.
- **Zenden:** alle PGN's, met zoeken en filteren. Per PGN zet je het zenden aan of uit, en stel je
  het interval in. Klik op de naam om velden vast te zetten, of om het hele bereik te doorlopen.
  Onderaan zend je je eigen bytes.
- **Ontvangen:** wat de servers zenden, met alle velden ontleed. Als laatste waarde per PGN of als
  logboek.
- **Verbindingen:** de verbonden servers, de poorten en de gesimuleerde apparaten.

Instellingen blijven bewaard na een herstart. De positie van de boot begint dan opnieuw.

## Configuratie

- **Logniveau:** hoeveel details het logboek toont.
- **UDP-doelen:** servers die de gegevens via UDP krijgen, als `host:poort`. Leeg bij TCP.
- **Netwerk:** de poorten op Home Assistant. Is een poort bezet, kies dan een andere, en gebruik
  die ook in je server.

## Veiligheid

De gatewaypoorten hebben geen wachtwoord: dat kennen deze protocollen niet. Iedereen op je
thuisnetwerk kan dus meelezen en berichten zenden. Stel de poorten nooit open naar internet. De
webinterface is alleen via Home Assistant te openen.

## Problemen

| Verschijnsel | Oorzaak |
| --- | --- |
| Server verbindt niet | De app is gestopt, of adres of poort klopt niet. Zie het logboek van de app. |
| Verbonden, maar geen gegevens | De simulatie is gepauzeerd, of het formaat past niet bij de poort. |
| Teller "Gemist" loopt op | De server of de wifi is te traag. Zet PGN's uit of verhoog de intervallen. |
| Teller "Fouten" loopt op | De server zendt een ander formaat dan bij de poort hoort. |
