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
- **Volle bus:** een PGN slaat een beurt over zolang zijn vorige bericht nog wacht. Een waarde die
  langer dan een seconde wacht, vervalt. Voor berichten van je servers en apps is dat vijf seconden. Beide grenzen
  zijn een aanname. Wat een apparaat maar één keer zegt, zoals zijn adres, blijft wachten. Een server via TCP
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
MWV, MWD en MTW, hooguit eenmaal per seconde. Schepen gaan als `!AIVDM` naar de app, zoals de echte YDWG-02
dat doet. Motorgegevens zitten er niet bij.

Onder **Verbindingen** zie je meteen of een server verbonden is, en of er berichten gemist zijn.
Een server die via Signal K én rechtstreeks verbindt, krijgt alles dubbel.

## De webinterface

Bij de meeste onderdelen staat rechtsboven **Uitleg**, een link naar het juiste stuk van deze handleiding.
Onderaan elke pagina staan links naar de overige documentatie. Bij elk PGN staat een link naar de
beschrijving van Canboat.

- **Overzicht:** kies de uitrusting en het scenario, stuur de boot, verander wind en diepte, en
  bedien het schakelpaneel. Een kleine kaart toont waar de boot is.
  - *Alles*: twaalf algemene apparaten met 37 PGN's, van motor en accu's tot AIS.
  - *Voorbeeldboot*: acht apparaten van Airmar, Garmin, B&G, Raymarine en Yacht Devices, met log,
    diepte, helling, trim, watertemperatuur, wind, kompas, roer, gps en AIS. De windmeter zendt alleen
    schijnbare wind; ware wind moet de server zelf berekenen.
- **Kaart:** de boot op een zeekaart, met alle verzonden en ontvangen gegevens. Van hier open je ook het
  [3D-beeld](#3d-beeld).
- **Instrumenten:** de voorbeeldboot aanpassen, importeren en exporteren.
- **Jacht:** de afmetingen, de polar, de meetfouten van de sensoren, en grafieken daarvan.
- **Zenden:** alle PGN's, met zoeken en filteren. Per PGN zet je het zenden aan of uit, en stel je
  het interval in. Klik op de naam om velden vast te zetten, of om het hele bereik te doorlopen.
  Onderaan zend je je eigen bytes.
- **Ontvangen:** wat de servers zenden, met alle velden ontleed. Als laatste waarde per PGN of als
  logboek. Bij **Gegevens** kies je tussen hexadecimaal en leesbare waarden, zoals graden, knopen en °C.
- **Verbindingen:** de gateway instellen, de verbonden servers en apps, de gesimuleerde apparaten en de
  foutopsporing.

Instellingen blijven bewaard na een herstart. De boot begint dan weer op de gekozen positie.

## De kaart

De kaart van OpenStreetMap en OpenSeaMap toont de boot, de gevaren route en de schepen van AIS. Vanuit de boot
lopen deze vectoren:

| Vector | Betekenis |
| --- | --- |
| Door het water, groen | koers voorligging met verlijering, en de snelheid van het log |
| Stroming, blauw | waar het water heen gaat; begint aan de punt van de groene |
| Over de grond, rood | grondkoers en snelheid; de som van de vorige twee |
| Ware wind, paars | waait naar de boot toe |
| Schijnbare wind, paars gestreept | zoals gevoeld aan boord |

De lengte hoort bij de snelheid, niet bij een afstand op de kaart. Zeer hoge snelheden worden korter getekend.

- **Verschuiven en zoomen:** sleep de kaart, of gebruik de knoppen, de pijltjestoetsen en plus en min. Met
  ◎ volgt de kaart de boot weer. Kies je een plek zonder muis, dan neemt Enter het midden van de kaart en stopt Escape.
- **Schepen:** hooguit de 300 dichtstbijzijnde. Houd de muis stil op een schip voor de naam. Staat er **0, hier
  niets bekend**, dan werkt de verbinding met de AIS-bron, maar kent die hier geen schepen. Dat komt voor op zee,
  ver van een ontvanger. Zet **Echte schepen** uit voor de gesimuleerde schepen.
- **Startpositie:** kies het bootje en tik op de kaart. De boot ligt meteen op die plek en begint daar ook na een
  herstart. Vaart hij naar een waypoint, dan blijft dat staan.
- **Waypoint:** kies ⚑ en tik op de kaart. Zie [Sturen](#sturen).
- **Alle gegevens:** onder de kaart staat elk PGN dat is verzonden of ontvangen, met leesbare waarden.
- **Zonder kaartbeeld** blijven de boot en de vectoren zichtbaar. Zet **Zeekaart van OpenStreetMap en
  OpenSeaMap** bij **Positie en live gegevens** uit als je geen kaartbeeld wilt ophalen.

Gebruik de kaart nooit om te navigeren.

### 3D-beeld

Met **Open het 3D-beeld** onder de kaart zie je het jacht varen, met golven, boeggolf, kielzog en buiswater.

- **Het jacht** heeft de afmetingen en [de vorm](#de-vorm-van-het-jacht) die je bij **Jacht** invult, ook onder water. Met
  een helmstok zit de stuurman aan de hoge kant, met een stuurwiel staat hij erachter.
- **De zeilen** staan aan lij en volgen de schijnbare wind. Te hoog aan de wind klapperen ze, en bij harde wind zijn ze
  kleiner. Op de motor, voor anker en in de haven zijn ze gestreken.
- **Helling, koers, roer en snelheid** komen uit de simulatie. Stampen en rollen horen bij de getekende golven en kunnen
  verschillen van wat de sensoren zenden.
- **De golven** hebben de hoogte, periode en richting van de echte golven. Zijn die niet bekend, dan schat het beeld ze uit
  de wind.
- **Zon en nacht** kloppen met de plek en het moment. Van zonsondergang tot zonsopkomst voert de boot
  lichten: onder zeil het driekleurige toplicht, op de motor de boordlichten, het heklicht en het stoomlicht. Een jacht
  van 20 meter of langer heeft ook onder zeil aparte lichten.

Sleep om rond de boot te draaien, ook onder water. Knijp of scrol om te zoomen. De knop **≈** brengt je naar de kiel en het roer, en terug. Het kan ook met de
knoppen in het beeld, of met de pijltjestoetsen, plus en min; Home gaat terug naar het eerste beeld. Met **Pauze** staat
alles stil.

Je telefoon, tablet of computer tekent het beeld zelf, dus Home Assistant heeft er geen extra werk aan. Het kost op een
telefoon wel batterij. Gaat het tekenen te langzaam, dan wordt het beeld vanzelf minder scherp. Vraagt je apparaat om minder
beweging, dan zijn de golven lager en is er geen buiswater. Zonder WebGL 2 meldt de pagina dat het niet kan.

## Waar een waarde vandaan komt

De app rekent een hele boot uit, ook wat jouw instrumenten niet meten. Daarom staat bij elke waarde en elk bericht
de herkomst:

| Label | Betekenis |
| --- | --- |
| Verzonden | een instrument van de boot zendt het over het netwerk; de naam staat erachter |
| Ontvangen | het komt van een verbonden server of app |
| Internet | het volgt uit live weer, zee, getij, diepte of AIS |
| Berekend | alleen de simulator kent het; geen instrument van deze boot zendt het |

Labels kunnen samen voorkomen: de diepte komt van internet, en de dieptemeter zendt hem. Ware wind heeft bij de
voorbeeldboot alleen het label Internet, want de windmeter zendt alleen de schijnbare wind.

Waarden waarvoor de boot geen instrument heeft en die ook niet van internet komen, staan niet in het overzicht. Bij de
voorbeeldboot zijn dat motor, accu, brandstof, drinkwater en het schakelpaneel. Voeg een instrument toe dat ze zendt,
en ze verschijnen. Dat gebeurt ook als een server of app ze zendt.

### Ontvangen waarden

Zendt Signal K of een andere server zelf waarden van de boot, dan staan die bij **Boot** onder de waarde van de
simulator, met het label Ontvangen en het adres van de afzender. Ze veranderen niets aan de gesimuleerde boot. Na tien
seconden zonder nieuw bericht verdwijnen ze.

- **Ware wind** toont de app als hoek vanaf de boeg. Zendt een server alleen de windrichting ten opzichte van het
  noorden, dan rekent de app die om met de koers van de simulator. Dat is de wind over de grond, die door de stroom een
  paar graden kan afwijken.
- **Prestatiegegevens van B&G** (130824) zijn onder meer polarsnelheid, prestatie, doelsnelheid, doelwindhoek en VMG.
  "Wind Angle True" uit dit bericht staat er niet bij, omdat afzenders dat veld verschillend vullen.
- Al het andere staat op het tabblad **Ontvangen**.

**Wijkt een berekende waarde van Signal K af?** De gesimuleerde sensoren hebben geen meetfouten door een scheve
windmeter, de helling of beweging van de mast, de zeilen (upwash) of een afwijkend log. Een plugin die daarvoor
corrigeert, zoals [Advanced Wind](https://github.com/Asw1n/advancedwind), geeft hier dus juist een verschil.
[Speed and Current](https://github.com/Asw1n/speedandcurrent) leert een correctietabel: laat die niet leren van de
simulator als dezelfde server ook aan boord gaat.

Onderaan het tabblad **Instrumenten** staat welke andere afzenders de laatste twee minuten iets zonden, en welke PGN's.

## Sturen

Kies onder zeil of op de motor hoe de boot stuurt:

| Manier | Wat er gebeurt |
| --- | --- |
| Koers houden | De stuurman houdt de koers en dwaalt daar willekeurig omheen, binnen de **variatie op de koers** (0 tot 45°). Bij 0 vaart de boot kaarsrecht. |
| Op de wind | De boot houdt de ingestelde **hoek met de ware wind**, over bakboord of stuurboord. Draait de wind, dan draait de boot mee. Hij volgt de gemiddelde wind over ongeveer 15 seconden, niet elke vlaag. |
| Naar een waypoint | De boot vaart naar een punt dat je kiest op de kaart of invult als breedte en lengte. Zie hieronder. |
| Slingeren | Het roer staat op de **roerhoek** en gaat naar de andere kant zodra de koers zover afwijkt als de variatie. Zo test een werf hoe een schip stuurt. |
| Vast roer | Het roer blijft op de **roerhoek** staan (35° bakboord tot 35° stuurboord), dus de boot vaart rondjes. |

### Naar een waypoint

Kies op het tabblad **Kaart** de knop ⚑ en tik op de plek van het waypoint. Of kies **Naar een waypoint** en vul de
positie in. De kaart toont het punt met een vlag en een stippellijn vanaf de boot.

- **Verlijering en stroming** worden gecorrigeerd, zodat de boot recht over de grond naar het punt vaart.
- **Ligt het punt te hoog aan de wind,** dan kruist de boot onder zeil op de beste hoek uit de polar. Recht voor de
  wind gijpt hij op dezelfde manier. Op de motor vaart hij altijd recht.
- **Aankomst:** binnen 100 meter gaat de boot over op **Koers houden** en vaart hij door, tot het te ondiep wordt.
- **Op het netwerk** staat het waypoint in PGN 129283, 129284 en 129285, als de uitrusting die zendt.
- **Een nieuwe positie** bij **Vaar vanaf hier** wist het waypoint. Kies je de
  startpositie op de kaart terwijl de boot naar het waypoint vaart, dan blijft het staan. Zonder keuze ligt er een punt
  vijf mijl van het begin.

#### Wanneer overstag

| Keuze | Wat de boot doet |
| --- | --- |
| Zo min mogelijk | Hij gaat pas overstag als hij het waypoint over de andere boeg haalt. Bij gelijke wind is dat de snelste manier, maar op een lang traject duurt één slag soms uren. |
| Vaste maximale lengte | Hij gaat ook overstag na de **maximale slaglengte** (0,2 tot 10 zeemijl). Zo test je vaak hoe je servers op een overstag reageren. |

Voor ondiep water gaat hij in beide gevallen eerder overstag.

#### De route om land en ondiep water

De app zoekt de snelste veilige route op de dieptekaart van EMODnet, met jouw polar, de wind en de stroming van nu. Hij
telt daarbij ook de tijd van het kruisen mee. De stippellijn op de kaart toont de route, zonder de slagen.

- **Nieuwe route:** na elke 2 zeemijl, en als de wind meer dan 25° draait. De app gebruikt de wind van nu en geen
  weersverwachting.
- **Niet bereikbaar:** dan vaart de boot naar het dichtstbijzijnde punt dat hij wel kan bereiken. De pagina meldt hoe
  diep de ondiepste plek op de beste weg is, en hoeveel water je tekortkomt.
- **Nauwkeurigheid:** de kaart heeft cellen van ongeveer 115 meter, en verder dan 5 zeemijl grotere. Smalle geulen,
  bruggen, sluizen en havens kunnen ontbreken. Van dichtbij rekent de app opnieuw met de fijne kaart.
- **Lukt de kaart van de hele route niet,** dan vaart de boot recht op het waypoint af en ontwijkt hij alleen ondiep water
  in de buurt. De pagina meldt dat, en de app probeert het opnieuw.
- **Verder dan 500 zeemijl** zoekt de app geen route. De boot vaart dan recht op het waypoint af en wijkt uit waar dat
  kan.

### Ondiep water

De boot kijkt steeds een minuut vooruit, met zijn draai, verlijering en de stroming. Wat hij bij ondiep water doet, hangt
af van de manier van sturen:

| Manier | Bij ondiep water |
| --- | --- |
| Koers houden, op de wind, slingeren, vast roer | De boot stopt en gaat voor anker. Hij vaart pas verder als je iets aan de besturing verandert en de nieuwe koers veilig is. |
| Naar een waypoint | De boot gaat overstag of wijkt uit, en zoekt zo nodig een nieuwe route. Hij stopt als hij niet dichter bij het waypoint kan komen, en zolang het rondom te ondiep is. |

Ook na aankomst bij een waypoint stopt de boot dus voor ondiep water. De pagina meldt waarom hij stilligt. Op het
netwerk is hij dan voor anker, ook in de AIS-status; je keuze voor zeilen of motoren blijft staan.

**Diep genoeg** is de diepgang bij **Jacht** plus het **water onder de kiel** dat je instelt. Je kiest met welk getij de
boot rekent:

| Keuze | Wat de boot doet |
| --- | --- |
| Laagste getij | Hij vaart alleen waar het ook bij het laagste getij diep genoeg is. Ondiepe zeegaten blijven dus altijd dicht. |
| Verwacht getij | Hij rekent met het voorspelde getij op het moment dat hij ergens aankomt. De route heeft daarbij twintig minuten speling. Voor een drempel op de route wacht hij voor anker op hoger water. De pagina meldt tot hoe laat. |

- **Het getij** is dat van de plek van de boot, ook voor de rest van de route. Onderweg rekent de app opnieuw.
- **Zonder voorspelling,** of meer dan twee dagen vooruit, rekent hij met het laagste getij. Dat doet hij ook als het
  water door het weer nog lager staat.
- **Begint de boot op een plek die volgens de kaart te ondiep is,** zoals in een haven, dan mag hij wegvaren zolang het
  niet ondieper wordt.
- **Wanneer niet:** als je **Land en ondiep water ontwijken** uitzet, zonder **Echt weer, zee, getij en diepte**, en
  buiten het gebied van EMODnet (Europa en omgeving).

Zet **Land en ondiep water ontwijken** uit als je de computer wilt ontlasten. De app haalt dan geen dieptekaart op, zoekt
geen route en kijkt niet vooruit. De boot vaart recht op een waypoint af, ook over land. Lag hij stil voor ondiep water,
dan vaart hij verder. De gemeten diepte blijft wel echt.

De boot ontwijkt geen schepen, windparken, boeien of verkeersbanen. Gebruik dit dus nooit om echt te varen.

### Roer en draaien

De roerhoek bepaalt hoe snel de boot draait: twee keer zoveel roer of snelheid is twee keer zo snel. Koers,
draaisnelheid, roerstand, wind en positie veranderen samen mee. Bij slingeren schiet de koers iets door
voordat hij omkeert. De formule is die van een gemiddeld jacht van 11 meter; een echte boot kan anders draaien.

Afgemeerd en voor anker doet het roer niets.

## De voorbeeldboot aanpassen

Kies in het **Overzicht** de uitrusting *Voorbeeldboot* en open **Instrumenten**.

- **Aan en uit:** haal het vinkje weg, en het instrument verdwijnt van het netwerk. Zendt een ander instrument
  hetzelfde, zoals een tweede gps, dan blijft die dat doen.
- **Toevoegen:** kies een voorbeeld, zoals een motor of een accumonitor, of begin met een leeg instrument. De
  app kiest een vrij adres.
- **Wijzigen:** kies de naam. Je stelt model, fabrikant, adres en PGN's in, en hoe vaak hij een PGN zendt. Een
  leeg interval is het gewone. Zenden twee instrumenten hetzelfde PGN, dan geldt het kortste interval voor
  allebei.
- **Naam:** elk model begint met SIM, zodat niemand het voor een echt apparaat aanziet.

Wat je onder **Zenden** zelf aan- of uitzet, blijft zo als je een instrument wijzigt. Een PGN dat geen enkel
instrument kent, komt van de plotter, of anders van het eerste instrument.

### Naam, roepnaam en MMSI

De app begint met algemene gegevens: SIM YACHT, roepnaam SIM en geen MMSI. Vul je bij **Schip** een MMSI in, dan
meldt de AIS700 naam, roepnaam en MMSI als gegevens van het eigen schip, zoals een echte transponder. Gebruik
dezelfde MMSI als in Signal K; bij een andere MMSI ziet Signal K een tweede boot. Accenten vallen weg, want AIS kent ze niet.

Signal K toont ook zonder deze app een naam en roepnaam: die uit zijn eigen serverinstellingen.

Deze gegevens wijzen naar jou. Ze staan alleen in de opslag van de app, in een geëxporteerd bestand en mogelijk in
het foutopsporingslog. Haal ze eruit voordat je zo'n bestand deelt.

### Importeren en exporteren

**Exporteren** geeft een JSON-bestand met de hele boot. **Importeren** vervangt de huidige boot; klopt er iets
niet, dan verandert er niets en zegt de app wat er mis is. **Voorbeeldboot herstellen** zet de standaard terug.

```json
{
  "format": "nmea2000-simulator-boat",
  "version": 1,
  "vessel": { "name": "MIJN BOOT", "callsign": "", "mmsi": null },
  "instruments": [
    {
      "model": "Windmeter",
      "manufacturer": 229,
      "address": 51,
      "pgns": [
        { "pgn": "130306:windData", "interval_ms": 200, "only": { "reference": [2] } }
      ]
    }
  ]
}
```

| Sleutel | Betekenis |
| --- | --- |
| `vessel` | naam (hooguit 20 tekens), roepnaam (hooguit 7) en MMSI (of `null`) van het schip |
| `model` | de naam, hooguit 32 tekens; verplicht |
| `id`, `address` | verschillend per instrument; zonder kiest de app ze |
| `enabled` | `false` haalt het instrument, of een PGN, van het netwerk |
| `manufacturer`, `device_class`, `device_function` | de codes van NMEA 2000 |
| `heartbeat` | of het instrument elke minuut een heartbeat zendt |
| `pgn` | nummer en Canboat-id, zoals in de lijst van de app |
| `interval_ms` | 50 tot 3600000; zonder geldt het gewone interval |
| `only` | welke meting, bijvoorbeeld `reference` 2 voor alleen schijnbare wind |
| `fixed` | velden met een vaste waarde; `null` is "niet beschikbaar" |

`only` en `fixed` stel je alleen in het bestand in. De afmetingen, de meetfouten en de polar staan in een
[eigen bestand](#het-jacht-importeren-en-exporteren). De positie en wat je onder **Zenden** hebt
gewijzigd, staan er niet in.

## Zeilen met een polar

Bij **Zeilsnelheid** kies je een CSV-bestand met de polar van je boot. Zonder polar gebruikt de app de
snelheden van een gemiddeld jacht. In de eerste rij staan de windsnelheden in knopen, in de eerste kolom
de windhoeken in graden, en in de cellen de bootsnelheden in knopen:

```
twa/tws;6;10;14
0;0;0;0
45;4,8;6,1;6,6
90;5,9;7,1;7,6
150;4,4;6,2;7,2
```

Een puntkomma, tab of komma scheidt de kolommen. Tussen de punten rekent de app met een rechte lijn, en
boven de hoogste windsnelheid geldt de laatste kolom.

- **Prestatie:** welk deel van de polarsnelheid de boot haalt, van 10 tot 150%.
- **Willekeurige variatie:** hoeveel procentpunten de prestatie daar omheen zweeft. Prestatie 90 met
  variatie 5 geeft 85 tot 95% van de polar. Ze verandert geleidelijk, zoals bij een echte bemanning.

De polar werkt alleen in het scenario *Zeilen*. Hij blijft op je Home Assistant staan.

Het tabblad **Jacht** tekent de polar: een lijn per windsnelheid, de lijn van de wind van nu, de boot, en de
beste hoeken aan de wind en voor de wind. De app zoekt die hoeken per halve graad.

## Het jacht

Op het tabblad **Jacht** staan de afmetingen. De standaard is een Beneteau First 36.7 met diepe kiel en
helmstok.

| Gegeven | Wat de simulator ermee doet |
| --- | --- |
| Romplengte en breedte | hoe snel de boot draait; ook in het AIS-bericht van het eigen schip |
| Lengte van de waterlijn | rompsnelheid, en daarmee de snelheid op de motor en zonder polar |
| Waterverplaatsing | hoe ver de boot helt, en hoe snel hij op de wind reageert |
| Zeiloppervlak, diepgang en stabiliteit | hoe ver de boot helt |
| Helling waarbij de bemanning reeft | de grootste helling; dicht daarbij neemt de helling steeds minder toe |
| Verlijeringsfactor | verlijering = factor × helling ÷ snelheid², in graden en knopen |
| Windmeter boven het water | invloed van de mast op de windmeting, en het aangrijpingspunt van de zeilen |
| Besturing | helmstok of stuurwiel in het [3D-beeld](#3d-beeld) |

De **stabiliteit** (metacenterhoogte), de **helling waarbij de bemanning reeft** en de **verlijeringsfactor** zijn zo
gekozen dat de standaardboot aan de wind helt en verlijert zoals de ontwerper voorspelt, met hooguit 2 graden verschil. De
grafiek **Helling en verlijering aan de wind** laat meteen zien wat een wijziging doet. Onder zeil tonen twee punten
de helling en verlijering van dit moment.

### De vorm van het jacht

Het [3D-beeld](#3d-beeld) tekent het jacht met de lijnen bij **Vorm in 3D**. De standaard is gemeten in het zijaanzicht en
het bovenaanzicht van de First 36.7. Vul je een ander jacht in, pas dan ook de vorm aan. Zolang je dat niet doet, tekent de
app de First 36.7 in jouw afmetingen, en staat dat erbij.

Meet in een tekening van je jacht, bijvoorbeeld met een liniaal, en reken om naar procenten:

- **Plaats:** de afstand vanaf het voorste punt van de boeg, in procenten van de romplengte.
- **Hoogte:** boven de waterlijn, ook in procenten van de romplengte. Onder water is negatief.
- **Kiel en roer:** de diepte in procenten van de diepgang, dan de plaats van de voorkant en de achterkant, en de dikte in
  procenten van de afstand daartussen.
- **Voorstag en zalingen:** de hoogte aan de mast, in procenten van de mast boven het dek.

In een tabel is elke regel een rij, met het eerste getal oplopend. De tekening erboven verandert mee. De vorm verandert
alleen het beeld, niet hoe de boot vaart.

### Het jacht importeren en exporteren

**Exporteren** geeft een JSON-bestand met de afmetingen, de vorm, de meetfouten en de polar. Wat je in een bestand weglaat,
krijgt bij **Importeren** de standaardwaarde. Alleen de polar blijft dan zoals hij was; `"polar": null` haalt hem weg.

```json
{
  "format": "nmea2000-simulator-yacht",
  "version": 1,
  "name": "Beneteau First 36.7",
  "design": { "displacement": 5870, "sail_area": 78.5, "helm": "tiller" },
  "shape": { "drive": "shaft", "propeller": 80, "keel": [[19, 40, 52, 15], [100, 48, 57, 5]] },
  "errors": { "wind_angle": { "enabled": true, "offset": 3 } },
  "polar": { "name": "mijn-polar.csv", "text": "twa/tws;6;10\n0;0;0\n90;5;7\n" }
}
```

## Meetfouten van de sensoren

Echte sensoren meten niet perfect. Op het tabblad **Jacht** zet je per sensor fouten aan. Ze veranderen alleen wat
de sensor zendt, niet hoe de boot vaart. Na de installatie staan ze uit.

| Fout | Wat de sensor zendt |
| --- | --- |
| Scheve windvaan | een vaste afwijking van de schijnbare windhoek |
| Verkeerde windsnelheid | een percentage te veel of te weinig |
| Onrustige windmeter | een willekeurige afwijking per meting; je stelt de standaardafwijking in |
| Helling van de mast | te weinig wind: opzij × cos(helling), vooruit × cos(trim) |
| Beweging van de mast | extra wind door slingeren en stampen: draaisnelheid × hoogte van de windmeter |
| Upwash | een grotere windhoek: (lijn × hoek + afwijking) × cos(hoek), gelijk over beide boegen |
| Windgradiënt | meer wind dan op 10 meter: (hoogte ÷ 10) tot de macht van de exponent |
| Afwijkend log | een vast percentage, een percentage per 10° helling, en een verschil tussen de boegen |
| Vastgelopen log | precies nul, ook in de afgelegde afstand |
| Afwijkend kompas | een vaste afwijking, en een die met de sinus van de koers verandert |
| Scheve hellingsensor | een vaste afwijking van helling en trim, bij alle instrumenten die ze zenden |

Bij **Boot** blijft de echte waarde staan, met daaronder wat de sensor zendt. De ware wind in PGN 130306 blijft ook
de echte; de voorbeeldboot zendt die niet.

### Meetfouten testen met Signal K

De tabel **Werkelijkheid, sensor en server** toont drie waarden naast elkaar, met het verschil. Zet één fout tegelijk
aan, wacht tot de server zijn gemiddelden heeft bijgewerkt, en kijk of de ontvangen waarde naar de werkelijkheid gaat.

| Fout in de simulator | Instelling in Signal K |
| --- | --- |
| Scheve windvaan | Advanced Wind, *Misalignment*, dezelfde hoek |
| Helling van de mast | Advanced Wind, *Mast Heel* |
| Beweging van de mast | Advanced Wind, *Mast Movement*, dezelfde hoogte |
| Upwash | Advanced Wind, *Upwash*, dezelfde *slope* en *offset* |
| Windgradiënt | Advanced Wind, *Height*, dezelfde hoogte en exponent |
| Afwijkend log | Speed and Current, *Update Correction Table*, met een nieuwe tabel |
| Vastgelopen log | Speed and Current, *Groundspeed Fallback* |

Let op bij het vergelijken:

- **Zet een correctie uit als de fout uit staat.** Anders corrigeert de plugin iets wat er niet is.
- **Leeway** in Advanced Wind geeft de windhoek ten opzichte van de koers door het water, niet van de boeg. De ware
  windhoek verschilt dan de verlijering, 4 tot 5 graden aan de wind.
- **Beweging van de mast:** Advanced Wind 2.11.0 trekt volgens de broncode de beweging door stampen af met hetzelfde
  teken als de trim. Komt de boeg omhoog, dan gaat de masttop juist naar achteren. De fout door stampen wordt zo groter;
  die door slingeren verdwijnt wel.
- **Upwash:** diezelfde versie telt de *offset* over beide boegen dezelfde kant op. Met wind over stuurboord klopt de
  correctie, over bakboord niet.
- **Speed and Current** ziet stroming aan voor een fout van het log. Vaar daarom ook dezelfde koers terug, of zet
  **Echt weer, zee, getij en diepte** uit: dan is de stroming vast 0,3 knoop.

## Positie en live gegevens

Vul bij **Positie en live gegevens** in waar de boot begint, of kies de plek op de [kaart](#de-kaart).

Zet je **Zenden** uit, dan staat de simulatie stil. De boot, het weer, het getij en de route blijven zoals ze zijn, en de
app vraagt niets nieuws op. De echte schepen maken plaats voor de gesimuleerde, tot je zenden weer aanzet.

Zolang **Zenden** aan staat, haalt de app de echte omstandigheden op de positie van de boot op:

| Wat | Bron | Wanneer opnieuw |
| --- | --- | --- |
| Wind, windstoten, temperatuur, luchtdruk en luchtvochtigheid | Open-Meteo | elk kwartier, of na 5 zeemijl |
| Golven en watertemperatuur | Open-Meteo Marine | elk kwartier, of na 5 zeemijl |
| Getij en stroming, voor twee dagen vooruit | Open-Meteo Marine | elke 6 uur, of na 5 zeemijl |
| Diepte | EMODnet Bathymetry, alleen rond Europa | elke 250 meter |
| Dieptekaart rond de boot en voor de route | EMODnet Bathymetry | elke 2 zeemijl |
| Schepen binnen 50 zeemijl | Open Waters AIS | doorlopend |

- **De golven** laten de boot rollen, stampen en rijzen, afhankelijk van hun hoogte, periode en richting.
- **Wind en diepte** kun je niet zelf kiezen zolang er live gegevens zijn. Zet **Echt weer, zee, getij en
  diepte** uit om dat wel te doen.
- **Zonder verbinding** gelden de laatste waarden, en anders je eigen instellingen. De app probeert het
  steeds minder vaak opnieuw, tot eens per kwartier.
- **De diepte** is de kaartdiepte plus het getij, van het wateroppervlak tot de bodem. Is de kaartdiepte
  onbekend, zoals vaak in havens, dan geldt je eigen instelling.

### Getij en stroming

- **Kaartdiepte:** EMODnet telt vanaf het laagste astronomische getij (LAT), dus zonder getij.
- **Getij:** Open-Meteo geeft de waterstand met getij en de invloed van het weer, maar ten opzichte van
  gemiddeld zeeniveau. De app haalt daarom ook een jaar aan waterstanden op en zoekt daarin het laagste getij.
  Het overzicht toont de kaartdiepte en het getij apart.
- **Droogvallende platen** hebben alleen water als het getij hoog genoeg is; de diepte is minstens 0,5 meter.
- **Stroming** neemt de boot mee: koers en snelheid over de grond veranderen, het log niet. De boot zeilt in de
  wind ten opzichte van het water, en dat is ook de ware wind die de instrumenten tonen.
- **Verlijering:** onder zeil drijft de boot enkele graden van de wind af.
- **Voor anker** ligt de boot in de richting van wind en stroming, en meet het log het water dat langs stroomt.
  **Afgemeerd** is er wel getij, maar geen stroming.
- **Nauwkeurigheid:** het model heeft vakken van ongeveer 8 kilometer. Bij de kust, in geulen en op
  riviermondingen wijkt het af. Gebruik het nooit om te navigeren.
- **Zonder live gegevens** is er geen getij, en een vaste stroming van 0,3 knoop.

### Echte schepen

Open Waters AIS wil weten wie de gegevens opvraagt. Vul daarom bij de **Configuratie** van de app een
**contactadres** in: je e-mailadres of website. Zonder dat adres vaart de boot tussen vier verzonnen
schepen, met een naam die met SIM begint. Een token is niet nodig; een gratis token van
[openwaters.io](https://openwaters.io/ais/) geeft ruimere limieten. De dienst is gratis voor persoonlijk
gebruik.

De app zendt een schip op het moment dat er een bericht van binnenkomt, zoals een echte ontvanger,
hooguit twintig per seconde. Hoeveel schepen je ziet, hangt af van de ontvangers in de buurt. Bakens,
walstations en reddingsmiddelen laat de app weg.

**Let op:** zet in Signal K geen plugin aan die AIS of je positie doorstuurt naar een dienst op internet.
Anders komt de verzonnen boot daar terecht.

## Configuratie

- **Logniveau:** hoeveel details het logboek van de app in Home Assistant toont. Het staat los van de
  foutopsporing in de webinterface.
- **Contactadres en token voor live AIS:** zie [Echte schepen](#echte-schepen). Beide zijn niet verplicht.
- **Netwerk:** de poorten op Home Assistant. Is een poort bezet, kies dan een andere, en gebruik
  die ook in je server.

## Veiligheid

De gatewaypoorten hebben geen wachtwoord: dat kennen deze protocollen niet. Iedereen op je
thuisnetwerk kan dus meelezen en berichten zenden. Stel de poorten nooit open naar internet. De
webinterface is alleen via Home Assistant te openen.

Voor live gegevens gaat de **gesimuleerde** positie naar Open-Meteo, EMODnet en Open Waters. Op weg naar een waypoint
vraagt de app bij EMODnet ook het gebied tussen de boot en dat punt op. Die diensten
zien daarbij het IP-adres van je internetverbinding, zoals elke website. Je contactadres en token gaan alleen
naar Open Waters. Vul als positie liever niet je eigen ligplaats in. Wil je geen verkeer naar internet, zet dan
alle drie de keuzes bij **Positie en live gegevens** uit.

De kaartbeelden haalt de app zelf op bij OpenStreetMap en OpenSeaMap, alleen als je een pagina met een kaart
open hebt en de zeekaart aanstaat. Je browser praat dus niet met die diensten, en ze zien het adres van je Home Assistant niet. De app
bewaart een beeld hooguit zeven dagen in het geheugen, en je browser doet dat ook.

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

De positie van de gesimuleerde boot en het waypoint staan er ook in. Deel het bestand dus niet als je daar je eigen ligplaats
hebt ingevuld. Heb je een MMSI ingevuld, dan staan naam, roepnaam en MMSI in de bytes van de AIS-berichten.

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
| Bij AIS staat "Vul een contactadres in" | Zie [Echte schepen](#echte-schepen). Start de app daarna opnieuw. |
| Live gegevens: "Geen verbinding" | Home Assistant heeft geen internet, of de dienst werkt niet. De reden staat in het logboek van de app. |
| De zeekaart ontbreekt | Home Assistant heeft geen internet, of de kaartdienst werkt niet. De app probeert het na een minuut opnieuw. |
| Importeren wordt geweigerd | De melding noemt het instrument, het PGN of de sleutel die niet klopt. |
| Teller "Fouten" loopt op | De server zendt een ander formaat dan bij de poort hoort. |
