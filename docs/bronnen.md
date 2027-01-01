# Bronnen

Gelezen op 2026-12-29.

| Onderwerp | Bron |
| --- | --- |
| PGN-database 10.2.0 | [canboat](https://github.com/canboat/canboat) |
| Yacht Devices RAW, W2K-1, TCP- en UDP-gedrag | broncode van [canboatjs](https://github.com/canboat/canboatjs) en [Signal K-streams](https://github.com/SignalK/signalk-server) |
| EBYTE-frames en de types `ebyte` en `text` | broncode van [ha-nmea2000](https://github.com/tomer-w/ha-nmea2000) en de bibliotheek [nmea2000](https://github.com/tomer-w/nmea2000) |
| Configuratie van een app | [App configuration](https://contributors.home-assistant.io/apps/reference/configuration/) |
| Presentatie, ingress en beveiliging | [App documentation](https://contributors.home-assistant.io/apps/) |
| Url en branch van een repository | broncode van de [Supervisor](https://github.com/home-assistant/supervisor): `store/git.py`, `store/validate.py` |
| Welke sensor welke zeilgegevens levert | [Garmin, NMEA 2000 Sailing Data](https://www8.garmin.com/manuals/webhelp/GUID-1415AAD0-FE63-42A6-8F8D-DB713D616122/EN-US/GUID-60E4C046-EB6D-4EF2-9CE9-E8FF96D514BE.html) |
| Airmar DST810: PGN's en intervallen | [gegevensblad DST810_rI](https://airmarweb.com/uploads/brochures/DST810.pdf) |
| Garmin GMI 20: PGN's | [installatiehandleiding](https://static.garmin.com/pumac/GMI_20_INST_EN-US.pdf) |
| Garmin GND 10: PGN's | [installatiehandleiding](https://static.garmin.com/pumac/GND_10_Install_EN-US.pdf) |
| Garmin gWind met kabel | [installatiehandleiding](https://static.garmin.com/pumac/gWind_Install_ML.pdf) (alleen via zoekresultaat gelezen) |
| Garmin Reactor 40 Sail met SmartDrive: PGN's | [installatiehandleiding](https://productimageserver.com/literature/installations/115789IN.pdf) (kopie bij een winkel) |
| Garmin GHC 20: PGN's | [handleiding GHP Reactor Mechanical](https://static.garmin.com/pumac/GHP_Reactor_Mechanical_Install_EN-US.pdf), tabel "Helm Control" |
| B&G Vulcan 9: PGN's en gps | [installatiehandleiding Vulcan-serie](https://productimageserver.com/literature/installations/89965IN.pdf) (kopie bij een winkel) |
| Yacht Devices YDWG-02: RAW, servers, PGN's en omzetting naar NMEA 0183 | [handleiding](https://www.yachtd.com/downloads/ydwg02.pdf), firmware 1.71 |

## Live gegevens

Gelezen op 2026-12-30.

| Onderwerp | Bron |
| --- | --- |
| Weer, golven, getij en stroming | [Open-Meteo](https://open-meteo.com/en/terms), CC BY 4.0, gratis voor niet-commercieel gebruik |
| Waterstand: met getij, ten opzichte van gemiddeld zeeniveau en niet LAT; stroming: met getij, richting waarheen | [Open-Meteo Marine API](https://open-meteo.com/en/docs/marine-weather-api) (model SMOC van MeteoFrance, 0,08 graad) |
| Diepte ten opzichte van LAT | [productbeschrijving van EMODnet](https://emodnet.ec.europa.eu/geonetwork/srv/api/records/cf51df64-56f9-4a99-b1aa-36b8d7b743a1) |
| Diepte | [EMODnet Bathymetry](https://emodnet.ec.europa.eu/en/bathymetry), REST-dienst `depth_sample` en WCS-dienst (`emodnet__mean`, TIFF); de licentie is niet nagelezen |
| AIS-stream: formaat, limieten en User-Agent | [Open Waters AIS API](https://openwaters.io/api/ais/) en [User-Agent](https://openwaters.io/terms/user-agent/) |
| Licentie per AIS-bron | [Open Waters, licenses and attribution](https://openwaters.io/ais/faq/license/) |
| Betekenis van de AIS-velden | [modellen van aisstream](https://github.com/aisstream/ais-message-models) en ITU-R M.1371 |
| Raymarine AIS700: PGN's | [NMEA 2000 supported PGNs](https://docs.raymarine.com/87326/en-US/latest/NMEA2000SupportedPGNs-1AB0FC62.html), revisie 7 |

aisstream.io stopt op 31 december 2026 en is daarom niet gebruikt.

Wat nog een aanname is, staat bij [de voorbeeldboot](voorbeeldboot.md).

## Kaart en sturen

| Onderwerp | Bron |
| --- | --- |
| Kaartbeelden en gebruiksregels: naam van de app, zeven dagen bewaren, bronvermelding | [Tile Usage Policy van OpenStreetMap](https://operations.osmfoundation.org/policies/tiles/) |
| Zeetekens; de beelden vallen onder CC BY-SA. Eigen gebruiksregels zijn niet gevonden, dus gelden die van OpenStreetMap ook hiervoor | [OpenSeaMap op de wiki van OpenStreetMap](https://wiki.openstreetmap.org/wiki/OpenSeaMap) |
| Hoe de windrichting draait: 4° over minuten en 2,5° in vlagen (standaardafwijking), hooguit 15° | aanname; niet vergeleken met metingen |
| Hoe snel de boot draait | aanname: eigen model met de romplengte, niet vergeleken met metingen |

## Jacht en meetfouten

Gelezen op 2026-12-31.

| Onderwerp | Bron |
| --- | --- |
| Afmetingen van de First 36.7: waterlijn, breedte, diepgang, waterverplaatsing, zeiloppervlak | [boat-specs.com](https://boat-specs.com), [boats.com](https://www.boats.com), [Practical Sailor](https://www.practical-sailor.com) en [Good Old Boat](https://goodoldboat.com/saildata); de bronnen verschillen iets |
| Verlijering = factor × helling ÷ snelheid² | [Starpath](https://www.starpath.com/calc/WindCor.html) en [Sailboat Instruments](https://sailboatinstruments.blogspot.com) |
| Welke fouten Signal K corrigeert | broncode van [Advanced Wind](https://github.com/Asw1n/advancedwind) 2.11.0 en [Speed and Current](https://github.com/Asw1n/speedandcurrent) 2.6.0 |
| Teken van de trim: positief is boeg omhoog | [Signal K-schema](https://github.com/SignalK/specification), `navigation.attitude` |
| Zeiloppervlak 78,5 m², grootzeil, kluiver en kielgewicht | technische gegevens van de werf (Beneteau) |
| Metacenterhoogte 1,45 m, grootste helling 24° en verlijeringsfactor 9 | aangepast aan de snelheidsvoorspelling van de ontwerper (Farr Yacht Design) voor 4 tot 30 knopen ware wind |
| Aangrijpingspunten van zeil en kiel | aanname |
| Hoogte van de windmeter 17,2 m | masttop op 16,8 m in het zijaanzicht, plus de steun van de windmeter (schatting) |
| Lijnen van romp, kiel, roer, kajuit en tuigage (`example_shape.json`) | gemeten in het zijaanzicht en het bovenaanzicht van de werf |
| Dikte van kiel en roer, en de ronding van de spanten | niet op de tekening; zo gekozen dat het kielgewicht en de waterverplaatsing kloppen |
| Lichten onder zeil en op de motor | Bepalingen ter voorkoming van aanvaringen op zee, voorschrift 23 en 25 |
