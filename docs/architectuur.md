# Architectuur

```
Signal K, Home Assistant op de boot
        │ TCP / UDP
   gateway/            formaten en verbindingen
        │
     bus.py ───────── monitor.py    streams, geschiedenis, statistiek
        │                  │
   simulation/        web/server.py ── web/static/   API en webinterface
        │                  │
   protocol/           store.py     instellingen bewaren
```

Alles draait in één asyncio-proces. `application.py` maakt de onderdelen en verbindt ze.

| Laag | Verantwoordelijk voor | Kent niet |
| --- | --- | --- |
| `protocol/` | CAN-id's, frames, canboat-database, velden coderen en ontleden | de rest |
| `simulation/` | bootmodel, waarden, apparaten, planning | netwerk en web |
| `bus.py` | de kabel: snelheid, voorrang, buffers, zenden en ontvangen aan of uit | wat erin staat |
| `online/` | live weer, zee, diepte, AIS en kaartbeelden ophalen en omrekenen | bus en gateway |
| `gateway/` | bytes op de lijn, clients, wachtrijen | het bootmodel |
| `web/` | HTTP, WebSocket, toegang | de draadformaten |

## Keuzes

- **De database is de bron.** Geen code per PGN: `codec.py` leest de veldbeschrijvingen van
  canboat. Een nieuwe database geeft vanzelf nieuwe PGN's.
- **Eén bus.** Een bericht van een server gaat naar alle andere servers, zoals op een echte kabel.
  Bij Yacht Devices RAW krijgt de afzender zijn eigen bericht terug met `T`.
- **De gateway is instelbaar.** `gateway/settings.py` controleert de instellingen, `gateway/manager.py`
  past ze toe op een draaiende server. De poorten in de container liggen vast, omdat Home Assistant ze
  publiceert.
- **NMEA 0183 is een formaat als elk ander.** `gateway/nmea0183.py` onthoudt recente waarden, omdat een
  zin zoals RMC uit meer PGN's bestaat. AIS gaat via `gateway/aivdm.py`, bericht voor bericht en zonder
  tijdslimiet: elk bericht gaat over een ander schip.
- **Een trage client houdt niets op.** Elke client heeft een eigen wachtrij; is die vol, dan
  vervallen berichten en loopt de teller "Gemist" op.
- **De bus is een kabel.** `bus.py` rekent per frame uit hoe lang het onderweg is bij 250 kbit/s. Het
  laagste CAN-id gaat voor, ook tussen de frames van een lang bericht. Pas na het laatste frame krijgen
  de deelnemers het bericht. De app werkt de bus elke 5 ms bij, niet per frame; dat spaart de processor.
- **Elk apparaat heeft een eigen buffer.** Een PGN maakt geen nieuw bericht zolang het vorige nog wacht. Na een seconde
  wachten vervalt een waarde, ook als die half is verzonden; de bus kijkt dat elke 0,1 s na. De gateway krijgt vijf
  seconden, want haar volle buffer heeft op een drukke bus langer nodig. Adresclaims en antwoorden vervallen niet.
  De gateway is één apparaat: alle clients delen haar buffer van 1000 frames.
- **De echo volgt de bus.** Een server krijgt zijn eigen bericht pas met `T` terug als het over de bus is
  gegaan. Zo staat het in de handleiding van de YDWG-02.
- **Wat een aanname is.** De handleiding zegt niets over de grootte van de buffer of over een volle bus.
  De buffer, het afremmen via TCP en de volgorde op prioriteit binnen de gateway zijn onze keuze. Storingen
  op de kabel (foutframes, een apparaat dat zich afsluit) simuleert de app niet.
- **De app bewaakt zichzelf.** `watchdog.py` meet het eigen processorgebruik en zet het verkeer uit als
  dat te lang te hoog is. Home Assistant kent daar geen instelling voor.
- **Het debuglogboek staat in het geheugen.** `debug.py` bewaart gebeurtenissen en busverkeer apart, elk met
  een vaste grens. Zo verdringt het verkeer geen fouten en slijt de schijf niet.
- **Live gegevens staan naast de wensen.** `World.conditions`, `sounding` en `traffic` bevatten wat bekend is;
  `None` betekent: gebruik de instelling van de gebruiker. Zo gaat er bij een storing niets verloren.
- **Getij en kaartdiepte krijgen hetzelfde nulvlak.** De kaart telt vanaf LAT, het getijmodel vanaf gemiddeld
  zeeniveau. `tides.py` zoekt LAT in een jaar aan waterstanden van hetzelfde model, zonder het weer (gemiddelde
  over 25 uur). Zo valt een vaste afwijking van het model weg. Het echte LAT gaat over 19 jaar en ligt iets lager.
- **Stroming is een beweging van het water.** `World` telt door het water en stroming op als vectoren. Schijnbare
  wind hoort bij de beweging over de grond, ware wind bij het water.
- **AIS volgt de ontvangst.** `traffic.py` onthoudt schepen en wat er nog door moet. De simulator zendt hooguit
  twintig schepen per seconde, en wacht als de bus vol is. Een nieuwer bericht vervangt het wachtende.
- **Eén verbinding voor AIS.** Een Server-Sent Events-stream met een gebied van 55 zeemijl; na 5 zeemijl varen
  vraagt de app een nieuw gebied. Na een fout wacht ze steeds langer, en minstens zo lang als de dienst vraagt.
- **Tests gebruiken geen internet.** `tests/test_online.py` bootst de diensten na op de eigen computer.
- **Na een haperende klok geen inhaalslag.** De planning gaat verder vanaf nu.
- **Uitrusting als gegevens.** `profiles.py` beschrijft apparaten en hun PGN's; de rest van de
  code kent geen merken. De voorbeeldboot is een JSON-bestand in hetzelfde formaat als de import en export, en
  `boat.py` controleert alle drie op dezelfde manier. Een wijziging zendt altijd de hele boot.
- **Meetfouten zitten tussen de boot en de berichten.** `World` kent alleen de waarheid. `sensors.py` maakt daar de
  meting van, voor de berichten, de logstand en de webinterface. Zo kan een fout de vaart niet veranderen.
- **De fouten volgen uit de natuurkunde,** niet uit de formules van een plugin. Anders bleef een fout in zo'n formule
  onzichtbaar.
- **Jacht en instrumenten zijn twee bestanden.** `yacht.py` beschrijft de romp en de fouten, `shape.py` de vorm in 3D, `boat.py` de apparaten.
- **Wat iemand zendt, hoort bij het apparaat.** Twee apparaten kunnen van hetzelfde PGN een ander deel zenden,
  zoals water- en luchttemperatuur.
- **Het roer stuurt.** De draaisnelheid volgt uit snelheid maal roerhoek, gedeeld door de bootlengte, met een
  vertraging van anderhalve seconde (een model van Nomoto). De stuurautomaat kiest alleen het roer.
- **De stuurman rekent met de stroomdriehoek.** `pilot.py` leidt de koers naar een waypoint af uit stroming,
  verlijering en vaart, niet uit de grondkoers van dat moment: zonder vaart is die de richting van de stroom, en dan
  draait de boot daar achteraan.
- **De route en de slagen zijn gescheiden.** `router.py` kiest waarlangs, met de snelheid die de boot in elke richting
  gemiddeld haalt, kruisen inbegrepen (de bolle omhulling van de polar plus de stroming). `pilot.py` kiest wanneer de
  boot overstag gaat. `chart.py` weet hoeveel getij er op elke plek
  nodig is, in stappen van 10 cm. Zo past dezelfde kaart bij elk moment.
- **De planner wacht, de uitkijk stopt.** De router zoekt met het getij van het moment van aankomst en bepaalt waar en tot
  hoe laat de boot wacht. `lookout.py` voorspelt elke twee seconden de komende minuut. Hij wijkt uit op weg naar een
  waypoint en stopt de boot bij de andere manieren van sturen.
- **Stoppen verandert de keuze van de gebruiker niet.** `World.scenario` is de wens en `World.activity` wat de boot doet.
- **Twee dieptekaarten.** `online/routes.py` plant eerst het hele traject op een grove kaart en daarna de eerste vijf
  mijl op de fijne. Zo blijft het rekenen klein. Het zoeken draait in een eigen thread en rust langer dan het werkt,
  anders grijpt de beveiliging tegen overbelasting in. Een groot gebied haalt `depths.py` in stroken op, want EMODnet leest
  per verzoek hooguit 25,6 miljoen cellen uit de bron (gemeten). Tot het hele traject er is, let de boot op de fijne kaart.
- **De app haalt de kaart op, niet de browser.** Zo blijft de Content-Security-Policy dicht, blijft het adres van
  Home Assistant privé, en krijgt OpenStreetMap de herkenbare naam en de cache die het vraagt. De cache staat in
  het geheugen: hooguit 600 beelden.
- **Eigen kaartcode.** `map.js` tekent tegels en vectoren zonder Leaflet of een ander pakket.
- **Eigen 3D-code.** De modules `scene*.js` tekenen het jacht op zee met WebGL 2. Een bibliotheek zoals three.js is al snel
  honderden kilobytes en vraagt updates. De eigen code is zo'n 70 kB (23 kB gecomprimeerd) en heeft geen bouwstap nodig. De browser laadt haar
  pas als iemand het beeld opent.
  - Het apparaat van de kijker tekent en rekent. De server stuurt dezelfde status als anders, twee keer per seconde; de
    browser vult de beelden ertussen in.
  - De boot blijft in het midden en de golven schuiven langs. Zo blijft het beeld precies, hoe ver hij ook vaart.
  - Golven in het beeld zijn een som van tien, met de hoogte, periode en richting van de simulatie. Stampen en rollen
    volgen uit díe golven, zodat de boot op het getekende water ligt. De verzonden waarden kunnen daarvan verschillen.
  - De vorm komt alleen uit de afmetingen bij **Jacht**. Het is geen lijnenplan van een bestaand ontwerp.
- **Netwerkbeheer volgens ISO 11783-5.** Bij een adresconflict wint de laagste NAME; de verliezer
  kiest een vrij adres.
- **Geen bouwstap** voor de webinterface: gewone JavaScript-modules, zonder externe pakketten.
- **aiohttp** is de enige Python-afhankelijkheid.

## Beveiliging

- De webserver accepteert alleen het vaste adres van Home Assistant ingress; Home Assistant heeft
  de gebruiker dan al gecontroleerd.
- Wijzigingen vragen JSON, zodat een formulier op een andere website niets kan zenden. De
  Content-Security-Policy staat geen code van buiten toe.
- Vraagt een andere website om een wijziging of om de live gegevens, dan weigert de app dat. De browser meldt zelf
  welke site vraagt (`Sec-Fetch-Site`).
- Alle Python-pakketten staan vast op een versie, ook die `aiohttp` meebrengt. De bouw voert geen code van pakketten
  uit (`--only-binary`).
- Tekst uit het netwerk komt als tekst op de pagina, nooit als HTML.
- De app vraagt geen extra rechten in Home Assistant.
- Antwoorden van internet zijn invoer: elke waarde heeft grenzen, en wat niet past vervalt.
- Het contactadres en het token staan niet in de webinterface, de API of het logboek.
- De gatewaypoorten hebben geen toegangscontrole; dat kennen deze protocollen niet.
