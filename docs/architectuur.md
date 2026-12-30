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
| `bus.py` | berichten doorgeven, zenden en ontvangen aan of uit, busbelasting begrenzen | wat erin staat |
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
  zin zoals RMC uit meer PGN's bestaat.
- **Een trage client houdt niets op.** Elke client heeft een eigen wachtrij; is die vol, dan
  vervallen berichten en loopt de teller "Gemist" op.
- **Begrenzen op één plek.** Elk bericht gaat door `bus.py`. Daar heeft elke richting een eigen budget
  in bits per seconde, zodat een drukke server de boot niet het zwijgen oplegt. Vaste berichten laten
  een vijfde van het budget vrij voor netwerkbeheer.
- **Niet bouwen wat niet weg mag.** Boven de grens maakt de simulator een bericht niet eens aan; dat
  spaart ook de processor.
- **De app bewaakt zichzelf.** `watchdog.py` meet het eigen processorgebruik en zet het verkeer uit als
  dat te lang te hoog is. Home Assistant kent daar geen instelling voor.
- **Na een haperende klok geen inhaalslag.** De planning gaat verder vanaf nu.
- **Uitrusting als gegevens.** `profiles.py` beschrijft apparaten en hun PGN's; de rest van de
  code kent geen merken.
- **Netwerkbeheer volgens ISO 11783-5.** Bij een adresconflict wint de laagste NAME; de verliezer
  kiest een vrij adres.
- **Geen bouwstap** voor de webinterface: gewone JavaScript-modules, zonder externe pakketten.
- **aiohttp** is de enige Python-afhankelijkheid.

## Beveiliging

- De webserver accepteert alleen het vaste adres van Home Assistant ingress; Home Assistant heeft
  de gebruiker dan al gecontroleerd.
- Wijzigingen vragen JSON, zodat een formulier op een andere website niets kan zenden. De
  Content-Security-Policy staat geen code van buiten toe.
- Tekst uit het netwerk komt als tekst op de pagina, nooit als HTML.
- De app vraagt geen extra rechten in Home Assistant.
- De gatewaypoorten hebben geen toegangscontrole; dat kennen deze protocollen niet.
