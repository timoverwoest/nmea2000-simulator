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
| `PATCH /api/controls` | `profile`, `running`, `scenario`, `target_heading`, `wind_speed`, `wind_direction`, `depth`, `switches` |
| `POST /api/raw` | `pgn`, `data` (hexadecimaal), `source`, `destination`, `priority` |
| `GET /api/streams` | laatste bericht per PGN, bron en richting |
| `DELETE /api/streams` | streams en geschiedenis wissen |
| `GET /api/streams/{id}` | één stream, ontleed |
| `GET /api/history?after=0` | berichten na dit nummer |

Een `key` is het PGN met de canboat-id, zoals `127250:vesselHeading`. Een veld in een herhaalde
groep heeft een pad, zoals `list1.0.voltage`:

```json
{ "interval_ms": 500, "overrides": { "heading": 1.57 } }
```

`mode` is `realistic` of `sweep`. Wind is in knopen, koers in graden, diepte in meters. De waarden
van PGN-velden staan in de eenheid van canboat, meestal SI.

Een wijziging geldt helemaal of niet: is één waarde ongeldig, dan verandert er niets.
