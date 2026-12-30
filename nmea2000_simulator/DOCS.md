# NMEA 2000 Simulator

De app doet zich voor als een NMEA 2000-gateway op je wifi. Je servers verbinden ermee zoals aan
boord met een echte gateway. Ze krijgen de gegevens van een gesimuleerde boot, en wat ze zelf
zenden zie je in de webinterface.

> **Alleen voor een testopstelling.** Verbind de app nooit met het netwerk van een echte boot. De
> gegevens zijn verzonnen en lijken echt, ook voor een stuurautomaat.

## Zoals aan boord

Aan boord loopt alle NMEA 2000-data via één wifi-gateway. De app bootst er een na met drie servers,
zoals de Yacht Devices YDWG-02:

```
gesimuleerde boot
   │ NMEA 2000
gateway
   ├─ server 1, poort 1456, NMEA 0183 ── apps op telefoon of tablet
   ├─ server 2, poort 1457, RAW ──────── Signal K en Home Assistant op de boot
   └─ server 3, poort 1458, uit
```

1. Kies in het **Overzicht** de uitrusting *Voorbeeldboot*.
2. Kies bij **Verbindingen** de knop **Zoals aan boord**. Na de installatie staat het al zo.
3. Zet rechtsboven **Zenden** en **Ontvangen** aan.
4. Verbind je servers en apps, zoals hieronder.

Wat een server via RAW zendt, komt op het gesimuleerde netwerk en bij de andere servers. De zender
krijgt het terug met een `T`, net als bij de echte gateway.

## Je servers en apps verbinden

Gebruik als adres dat van Home Assistant thuis.

| Wat | Instelling | Poort |
| --- | --- | --- |
| Signal K | NMEA 2000, Yacht Devices YDWG-02 (RAW), via TCP | 1457 |
| Home Assistant op de boot | integratie `nmea2000` (tomer-w/ha-nmea2000), type `text` | 1457 |
| Apps op telefoon of tablet | NMEA 0183 via TCP | 1456 |

De integratie voor Home Assistant herkent het formaat zelf. Ze ontvangt alleen; zenden test je met
Signal K.

**De echte YDWG-02:** laat server 1 op NMEA 0183 staan, dan blijven je apps werken. Zet server 2 aan
met TCP, RAW, poort 1457 en richting **Both**. Daarna verschilt tussen thuis en aan boord alleen het
adres.

## Zenden en ontvangen

Rechtsboven staan twee knoppen, die je apart bedient:

- **Zenden:** uit betekent dat er niets naar je servers en apps gaat, ook geen antwoorden en geen
  berichten van een andere server. De boot staat dan stil.
- **Ontvangen:** uit betekent dat de simulator alles negeert wat je servers en apps zenden.

Na de installatie staan beide uit. Daarna onthoudt de app de stand, ook na een herstart. Verbindingen
blijven open als je een knop omzet.

## Bescherming tegen overbelasting

- **De kabel:** zenden en ontvangen delen 250 kbit/s, zoals aan boord. Er gaat één frame tegelijk over
  de bus, en het bericht met de hoogste prioriteit gaat voor. Meer dan een echte bus aankan, kan de
  simulator dus niet zenden of ontvangen.
- **Volle bus:** een PGN slaat een beurt over zolang zijn vorige bericht nog wacht. Een server via TCP
  moet langzamer zenden; via UDP vervalt wat niet past. Een server die de bus vult met berichten van
  hoge prioriteit, verdringt de rest, net als aan boord.
- **Melding:** bovenaan elke pagina staat een melding als de bus druk is (vanaf 50% belasting) of
  overbelast (vanaf 90%, of als er de laatste vijf seconden een bericht verviel). Ze noemt de langste
  vertraging en de PGN's die nu waarden missen. Met hetzelfde verkeer kan dat aan boord ook gebeuren. De
  grenzen zijn een vuistregel van deze app, geen norm.
- **Processor:** gebruikt de app gemiddeld over tien seconden meer dan de helft van een processorkern,
  dan gaan zenden en ontvangen uit. Ze blijven uit tot je ze zelf weer aanzet.
- **Te veel gegevens van een server:** de app leest hooguit 256 kB per seconde per verbinding.
- **Aantallen:** hooguit tien verbindingen per server, tien UDP-doelen en twintig open webpagina's.

## De gateway instellen

Bij **Verbindingen** stel je elke server in. Een wijziging geldt meteen en verbreekt de verbindingen
van die server.

- **Aan:** opent of sluit de poort.
- **Formaat:** Yacht Devices RAW, NMEA 0183, Actisense N2K ASCII of EBYTE CAN. De laatste twee kent
  een YDWG-02 niet; ze zijn er voor andere gateways.
- **Richting:** beide, alleen naar de server of app, of alleen ervandaan.
- **Maximaal aantal verbindingen:** 1 tot 10. Een YDWG-02 laat er drie per server toe.
- **UDP:** zendt naar de doelen die je invult, als `host:poort` met een komma ertussen. Ontvangen gaat
  via UDP-poort 1457.

**NMEA 0183** gaat alleen naar de app toe. Een route of stuuropdracht van een app komt dus niet op het
gesimuleerde netwerk. De app maakt RMC, GGA, GLL, VTG, ZDA, HDG, HDM, HDT, ROT, RSA, VHW, DPT, DBT, VLW,
MWV, MWD en MTW, hooguit eenmaal per seconde. AIS en motorgegevens zitten er niet bij.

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
  logboek. Bij **Gegevens** kies je tussen hexadecimaal en leesbare waarden, zoals graden, knopen en °C.
- **Verbindingen:** de gateway instellen, de verbonden servers en apps, de gesimuleerde apparaten en de
  foutopsporing.

Instellingen blijven bewaard na een herstart. De positie van de boot begint dan opnieuw.

## Configuratie

- **Logniveau:** hoeveel details het logboek van de app in Home Assistant toont. Het staat los van de
  foutopsporing in de webinterface.
- **Netwerk:** de poorten op Home Assistant. Is een poort bezet, kies dan een andere, en gebruik
  die ook in je server.

## Veiligheid

De gatewaypoorten hebben geen wachtwoord: dat kennen deze protocollen niet. Iedereen op je
thuisnetwerk kan dus meelezen en berichten zenden. Stel de poorten nooit open naar internet. De
webinterface is alleen via Home Assistant te openen.

## Foutopsporing

Onder **Verbindingen**, bij **Foutopsporing**:

1. Zet **Details vastleggen** aan en herhaal wat er misgaat.
2. Kies **Logboek downloaden**. Je krijgt een tekstbestand.
3. Zet **Details vastleggen** weer uit. Wat is vastgelegd, blijft te downloaden tot de app stopt.

| In het bestand | Wanneer |
| --- | --- |
| Versies, de status en gewijzigde PGN's | altijd, bovenaan |
| Starten, verbindingen, waarschuwingen en fouten | altijd, de laatste 5000 regels |
| Gewijzigde instellingen, gegevens die de app niet begrijpt, elke tien seconden een samenvatting | met details |
| Elk bericht op de bus: afzender, PGN, adressen, prioriteit, vertraging en bytes | met details, de laatste 20.000 berichten |

Dat zijn bij de voorbeeldboot ongeveer drie minuten verkeer, en op een volle bus ongeveer tien seconden.
Het logboek staat alleen in het geheugen, dus een herstart wist het. De schakelaar onthoudt zijn stand.

IP-adressen zijn vervangen door `<ip-1>`, `<ip-2>` enzovoort, en UDP-doelen door hun aantal. Een app op je
telefoon kan wel zijn echte positie zenden; die staat dan in het bestand.

## Problemen

| Verschijnsel | Oorzaak |
| --- | --- |
| Server verbindt niet | De app is gestopt, of adres of poort klopt niet. Zie het logboek van de app. |
| Verbonden, maar geen gegevens | **Zenden** staat uit, of het formaat of de richting van de server past niet. |
| Teller "Gemist" loopt op | De server of de wifi is te traag. Zet PGN's uit of verhoog de intervallen. |
| Melding "De bus is overbelast" | Zet PGN's uit, verhoog de intervallen of laat de server minder zenden. |
| Teller "Geweigerd" loopt op | De bus is te lang vol, of een bericht is te lang. |
| Zenden en ontvangen zijn vanzelf uitgegaan | De app gebruikte te veel van de processor. Zet PGN's uit en zet de knoppen weer aan. |
| Teller "Fouten" loopt op | De server zendt een ander formaat dan bij de poort hoort. |
