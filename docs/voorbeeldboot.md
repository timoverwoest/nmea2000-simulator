# De uitrusting van de voorbeeldboot

De keuze **Voorbeeldboot** op het tabblad Overzicht bootst een zeiljacht met deze apparaten
na. Ze staan in `EXAMPLE_BOAT` in `nmea2000_simulator/n2ksim/simulation/profiles.py`.

| Apparaat | Naam in de simulator | Adres | PGN's |
| --- | --- | --- | --- |
| Airmar DST810 (via Garmin), met helling en trim | SIM Airmar DST810 | 50 | 127257, 128259, 128267, 128275, 130310, 130311, 130312, 130316 |
| Garmin gWind met kabel, via GND 10 | SIM Garmin GND 10 | 51 | 130306, alleen schijnbare wind |
| Garmin Reactor 40 Sail met SmartDrive: het CCU-kastje | SIM Garmin Reactor 40 | 52 | 127245, 127250, 127251, 127257 |
| Bedieningsdisplay van de stuurautomaat | SIM Garmin GHC 20 | 53 | alleen netwerkbeheer |
| Garmin GMI 20-display | SIM Garmin GMI 20 | 55 | alleen netwerkbeheer |
| B&G Vulcan 9-plotter met ingebouwde gps, zonder transducer | SIM B&G Vulcan 9 | 56 | 126992, 129025, 129026, 129029, 129539, 129540 |
| Yacht Devices YDWG-02, de wifi-gateway | SIM YDWG-02 | 57 | alleen netwerkbeheer |
| Raymarine AIS700 (E70476), AIS klasse B met eigen gps | SIM Raymarine AIS700 | 58 | 126992, 129025, 129026, 129029, 129038, 129039, 129040, 129794, 129809, 129810 |

Alle apparaten claimen een adres (60928) en zenden een heartbeat (126993), behalve de GMI 20, de
Reactor 40, de GHC 20 en de YDWG-02: hun documentatie noemt geen heartbeat. Ze gebruiken
de fabrikantcode van het echte merk, zodat Signal K en Home Assistant ze zo tonen. De naam begint met SIM, zodat niemand ze voor
de echte apparaten aanziet.

Andere PGN's kun je onder Zenden aanzetten. Die komen dan van de plotter.

## De Airmar DST810

Nagebootst volgens het gegevensblad (DST810_rI, 11 februari 2026):

- helling en trim 10 keer, snelheid 5 keer en diepte 1 keer per seconde;
- watertemperatuur in vier PGN's: 130310, 130311, 130312 en 130316;
- velden die hij niet meet zijn "niet beschikbaar": richting (yaw), snelheid over de grond,
  luchttemperatuur, luchtvochtigheid en luchtdruk.

Het gegevensblad geeft geen interval voor de log en de temperatuur; die volgen canboat. Met de
CAST-app van Airmar zijn PGN's uit te zetten en intervallen te wijzigen. Een echte sensor kan dus anders
staan ingesteld. De fabrikant-PGN's 65285, 65287, 65408, 65409, 65410 en 130944
staan niet op het blad van de DST810, wel op dat van zijn opvolger, de DST820. Ze staan standaard uit;
onder Zenden komen ze van dit apparaat.

Het blad beschrijft de uitvoering met het Gen2-schoepenrad en noemt de 5 snelheidsmetingen per seconde
een verbetering. Een oudere DST810 zendt de snelheid dus misschien minder vaak.

## De Garmin gWind met kabel

Deze windmeter zit zelf niet op NMEA 2000. Zijn mastkabel gaat naar een GND 10-kastje, en dat zet de
wind als 130306 op het netwerk. In Signal K en Home Assistant hoort de wind dus bij de GND 10.

Volgens de handleiding (februari 2021) zendt de GND 10 ook een heartbeat. Hij kan daarnaast koers,
stand, snelheid, diepte, positie en temperatuur doorgeven van andere Nexus-apparaten. Die zijn er
hier niet, dus de simulator zendt alleen de wind. Het interval staat niet in de handleiding en volgt
canboat.

## De Garmin Reactor 40 Sail met SmartDrive

Het kompas en de roerstand zijn geen losse apparaten op het netwerk. Ze komen allebei uit de CCU, het
rekenkastje van de stuurautomaat. Volgens de handleiding (september 2026) zendt die:

- 127250 koers en 127251 draaisnelheid;
- 127245 roerstand;
- 127257 helling en trim, **net als de DST810**.

Helling en trim komen dus uit twee bronnen, en dat doet de simulator na. Kies in Signal K welke bron
voorgaat. De simulator geeft beide bronnen dezelfde waarde en hetzelfde interval; aan boord zal dat
verschillen. Yaw blijft bij beide leeg.

De CCU leest 127258, 127488, 128259, 129025, 129026, 129283, 129284 en 130306. Hij volgt routes dus
met 129283 en 129284 van een plotter.

Het bedieningsdisplay is het eenvoudige model met knoppen, de GHC 20. De handleiding van de GHP
Reactor (mei 2015) geeft zijn PGN's. Hij heeft geen heartbeat. Hij kan 128259, 129025, 129026,
129283, 129284, 129540 en 130306 zenden. Vermoedelijk geeft hij die alleen door van apparaten op zijn
NMEA 0183-aansluiting; de simulator zendt ze niet.

De stand van de automaat (standby, koers vasthouden) loopt niet via een PGN uit deze lijst. De
simulator bootst die dus niet na.

## De Garmin GMI 20

Volgens de handleiding (maart 2025) zendt hij alleen netwerkbeheer: 59392, 59904, 60928, 61184,
126208, 126464 en 126996. De simulator zendt 61184 niet: de inhoud is van Garmin zelf.

Hij leest 126992, 127245, 127250, 127488, 127489, 127508, 128259, 128267, 129025, 129026, 129029,
129283, 129284, 129285, 129539, 130306 en 130310 tot en met 130314. Helling en trim (127257), de log
(128275) en 130316 staan daar niet bij.

## De B&G Vulcan 9

Volgens de installatiehandleiding van de Vulcan-serie (2021) zendt hij een heartbeat en kan hij deze
meetwaarden zenden:

- positie en tijd: 126992, 129025, 129026, 129029, 129539 en 129540. Hij heeft een **ingebouwde gps**
  van 10 Hz;
- route: 129283, 129284, 129285 en 130074;
- koers en variatie: 127237, 127250 en 127258;
- metingen: 128259, 128267, 128275, 130306, 130310, 130311, 130312, 130577 en 130578;
- schakelaars: 127502.

De positie komt van de ingebouwde gps, dus positie en tijd staan aan. Er is geen sonar
aangesloten: diepte, snelheid en watertemperatuur komen alleen van de DST810.

De handleiding zegt niet welke PGN's hij altijd zendt en welke alleen in bepaalde gevallen. De rest
van de lijst staat daarom uit. Zet onder Zenden 129283, 129284
en 129285 aan om een actieve route na te bootsen, en 127258 voor de variatie. Die komen dan van de
Vulcan.

## De Yacht Devices YDWG-02

Deze gateway zet het netwerk op de wifi. De simulator bootst zijn drie servers na:

![Schema: een gesimuleerde boot, een gateway met drie servers, en de verbonden apps en servers](images/setup-nl.svg)

Volgens de handleiding (firmware 1.71, maart 2024):

- een regel per frame, met tijd, richting en CAN-id; een eigen bericht komt terug met `T`;
- hij kent alleen RAW en NMEA 0183, dus geen EBYTE en geen N2K ASCII;
- standaard staat alleen server 1 aan: NMEA 0183 op TCP-poort 1456. RAW stel je zelf in. De simulator
  heeft server 2 al op RAW staan;
- hooguit drie TCP-verbindingen per server;
- welke PGN's tot welke NMEA 0183-zinnen leiden, met `YD` als afzender en berekende ware wind;
- hij zet ook AIS om, als `!AIVDM` of `!AIVDO`: 129038 tot en met 129041, 129793, 129794, 129798, 129802, 129809
  en 129810. De simulator doet dat voor schepen (129038, 129039, 129040, 129794, 129809 en 129810);
- hij is zelf ook een apparaat op het netwerk en zendt 59392, 60928, 126464 en 126996.

De simulator maakt alleen de gangbare zinnen en neemt geen NMEA 0183 aan. Zie
[DOCS.md](../nmea2000_simulator/DOCS.md).

## De Raymarine AIS700

Volgens de documentatie van Raymarine (revisie 7) zendt hij de positie en gegevens van andere schepen, en
de tijd, positie, koers en snelheid van zijn eigen gps. Aan boord zijn er dus twee bronnen voor de positie:
de Vulcan en de AIS700. Een server moet daaruit kiezen; dat kun je hiermee testen.

De schepen zijn echt als live AIS aan staat, en anders verzonnen. Hij kan ook bakens (129041), walstations
(129793), reddingsvliegtuigen (129798) en berichten (129795 tot en met 129797, 129801 en 129802) doorgeven. De
simulator doet dat standaard niet.

## Wat zeker is en wat niet

- **Bevestigd:** de PGN's van de DST810 en drie van de intervallen, uit het gegevensblad.
- **Bevestigd:** de PGN's van de GMI 20, de GND 10, de Reactor 40, de GHC 20, de Vulcan 9 en de
  YDWG-02, uit de handleidingen.
- **Bevestigd:** de PGN's van de AIS700, uit de documentatie van Raymarine.
- **Aanname:** hoe vaak de AIS700 zijn eigen gps zendt, en dat 126992 daarbij hoort te staan; de intervallen
  volgen canboat.
- **Bevestigd:** volgens Garmin komt schijnbare wind (130306) van de windmeter, en leiden
  ontvangers ware wind af uit wind en snelheid. Zie [bronnen](bronnen.md).
- **Aanname:** de intervallen van alle Garmin-apparaten; die volgen canboat.
- **Aanname:** er zit niets op de NMEA 0183-aansluiting van de GHC 20.
- **Keuze:** de DST810 is de enige dieptebron. Er zijn twee gps'en: in de Vulcan en in de AIS700.
- **Aanname:** de positie staat op naam van de Vulcan zelf. De plotter kan zijn gps ook als een apart
  apparaat op het netwerk tonen.
- **Aanname:** de apparaatklasse en -functie van de YDWG-02; de handleiding noemt ze niet.
- **Aanname:** AIS-zinnen beginnen met `!AI` en niet met `!YD`; zo staat het in een voorbeeld in de handleiding.
- **Aanname:** elke NMEA 0183-zin hooguit eenmaal per seconde; de handleiding noemt geen interval.
- **Aanname:** een andere server ziet wat een server via de YDWG-02 zendt; de handleiding zegt er niets
  over.
- **Aanname:** wat de Vulcan van zijn lijst standaard zendt, en hoe vaak.

## Aanpassen aan een echte boot

Open aan boord in Signal K de databrowser en noteer per bron het PGN en het interval. Neem ook de
naam, de fabrikantcode en de apparaatfunctie over. Pas daarna `EXAMPLE_BOAT` aan:

- `devices`: de apparaten, met klasse, functie en fabrikantcode;
- `by_pgn`: welk apparaat welk PGN zendt;
- `enabled`: welke PGN's standaard aan staan;
- `also`: een tweede apparaat dat dezelfde meting zendt;
- `intervals`: hoe vaak, als dat afwijkt van canboat;
- `fixed`: velden die het apparaat anders vult of niet meet;
- `only`: welke metingen van een PGN het apparaat zendt, zoals alleen schijnbare wind.
