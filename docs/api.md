# API

De webinterface gebruikt deze API. Ze is alleen via Home Assistant ingress te bereiken, of lokaal
met `--dev`. Invoer en uitvoer zijn JSON; een fout geeft `{"error": "..."}`.

| Methode en pad | Doet |
| --- | --- |
| `GET /api/info` | versies, categorieën, uitrustingen, scenario's |
| `GET /api/live` | WebSocket: elke halve seconde de status |
| `GET /api/catalog` | alle PGN's met hun instellingen |
| `POST /api/catalog` | `{"action": "enable"\|"disable"\|"reset", "category": null}` |
| `GET /api/catalog/{key}` | één PGN met velden en huidige waarden |
| `PATCH /api/catalog/{key}` | `enabled`, `interval_ms` (50 tot 3600000), `mode`, `overrides` |
| `POST /api/catalog/{key}/send` | eenmaal zenden; optioneel `{"destination": 255}` |
| `PATCH /api/controls` | `profile`, `sending`, `receiving`, `scenario`, `target_heading`, `steering` (`keep_heading`, `wind_angle`, `waypoint`, `zigzag` of `fixed_rudder`), `steer_wind_angle` (-180 tot 180, stuurboord is positief), `waypoint` (`[breedte, lengte]`), `tacking` (`fastest` of `fixed`), `tack_length` (0,1 tot 20 zeemijl), `avoid_shallows`, `keel_clearance` (0 tot 20 m), `tide_use` (`lowest` of `expected`), `heading_variation` (0 tot 45), `rudder_angle` (-35 tot 35, stuurboord is positief), `wind_speed`, `wind_direction`, `depth`, `switches`, `position` (`[breedte, lengte]`), `performance` (10 tot 150), `performance_variation` (0 tot 50), `real_surroundings`, `real_ais`, `sea_map` |
| `PUT /api/polar` | `{"name": "...", "text": "..."}`: de inhoud van het CSV-bestand |
| `DELETE /api/polar` | weer zonder polar zeilen |
| `GET /api/boat` | de boot, of hij is gewijzigd, voorbeelden van instrumenten en de codes |
| `PUT /api/boat` | de hele boot, in het formaat van het JSON-bestand |
| `DELETE /api/boat` | de standaard voorbeeldboot |
| `GET /api/boat/file` | de boot als bestand |
| `GET /api/yacht` | het jacht met zijn vorm in 3D, of het is gewijzigd, of het nog de vorm van het standaardjacht heeft, de grenzen, de polar als tabel, en helling en verlijering aan de wind |
| `PUT /api/yacht` | het hele jacht, in het formaat van het JSON-bestand; zonder `polar` blijft de polar, `null` haalt hem weg |
| `DELETE /api/yacht` | het standaardjacht zonder meetfouten; de polar blijft |
| `GET /api/yacht/file` | het jacht met de polar als bestand |
| `GET /api/ships` | de 300 dichtstbijzijnde schepen |
| `GET /api/tiles/{map\|seamark}/{z}/{x}/{y}` | een stuk zeekaart, zoom 3 tot 18; status 503 als de zeekaart uitstaat |
| `PATCH /api/gateway/servers/{1-3}` | `enabled`, `protocol`, `direction`, `max_clients` (1 tot 10) |
| `PATCH /api/gateway/udp` | `enabled`, `protocol`, `direction`, `targets` (lijst van `host:poort`) |
| `POST /api/gateway/reset` | de gateway zoals aan boord |
| `POST /api/raw` | `pgn`, `data` (hexadecimaal), `source`, `destination`, `priority` |
| `GET /api/streams` | laatste bericht per PGN, bron en richting |
| `DELETE /api/streams` | streams en geschiedenis wissen |
| `GET /api/streams/{id}` | één stream, ontleed |
| `GET /api/history?after=0` | berichten na dit nummer, uit de laatste 1000 |
| `PATCH /api/debug` | `{"enabled": true}`: details vastleggen aan of uit |
| `GET /api/debug/log` | het debuglogboek als tekstbestand |

Een `key` is het PGN met de canboat-id, zoals `127250:vesselHeading`. Een veld in een herhaalde
groep heeft een pad, zoals `list1.0.voltage`:

```json
{ "interval_ms": 500, "overrides": { "heading": 1.57 } }
```

`protocol` is `ydwg_raw`, `nmea0183`, `n2k_ascii` of `ebyte`; bij UDP alleen de eerste twee. `direction`
is `both`, `transmit` (alleen naar de client) of `receive`. Bij `nmea0183` kan alleen `transmit`.

`mode` is `realistic` of `sweep`. Wind is in knopen, koers in graden, diepte in meters. De waarden
van PGN-velden staan in de eenheid van canboat, meestal SI.

`protection` in de status toont het processorgebruik (`cpu`), of de app zichzelf heeft gestopt
(`tripped`), en hoe vaak de volle bus berichten tegenhield (`skipped` en `refused`). Zenden met `send` of
`raw` geeft een fout als het zenden uit staat of de bus vol is.

`bus` in de status toont hoe het met de bus gaat: `state` (`calm`, `busy` of `overloaded`), het aantal
PGN's dat nu waarden mist (`skipping`) en hooguit vijf namen (`examples`). `traffic` bevat ook de langste
vertraging in milliseconden (`longest_delay_ms`).

`online` in de status toont elke bron van live gegevens: `state` (`off`, `waiting`, `live`, `nothing`, `error`
of `contact`) en `age` in seconden; bij `ais` ook `ships` en `credits`. `live` zegt of de wind en de diepte nu
van zo'n bron komen. `boat` bevat `depth` (oppervlak tot bodem), `chart_depth` (bij LAT) en `tide` (boven LAT),
in meters of `null`. `activity` is wat de boot nu doet (`moored`, `anchored`, `sailing` of `motoring`), ook als hij voor
ondiep water is gestopt. `heel` is de helling door de wind, `roll` die met de golven erbij; stuurboord is positief.
`wave_direction` is waar de golven vandaan komen, in graden of `null`. `polar` beschrijft de polar, of is `null`.

`values` in de streams en de geschiedenis bevat per veld met een waarde: naam, waarde, eenheid en
betekenis. De webinterface rekent de eenheden om, bijvoorbeeld van radialen naar graden.

Een wijziging geldt helemaal of niet: is één waarde ongeldig, dan verandert er niets.

`sources` in de status geeft per waarde welke instrumenten hem zenden (`sent`) en of hij van internet komt
(`internet`). Verzonden berichten in `/api/streams` en `/api/history` hebben dezelfde twee sleutels.

`received` in de status geeft per waarde wat andere apparaten de laatste tien seconden zonden: een lijst met
`address` en `values`, in dezelfde eenheden als `boat`. `measured` bevat per tegel wat een sensor met een meetfout
zendt; zonder fouten is het leeg.
