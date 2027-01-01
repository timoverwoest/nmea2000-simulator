# NMEA 2000 Simulator for Home Assistant

**English** | [Nederlands](README.nl.md)

An app (add-on) that simulates a boat with an NMEA 2000 network. Use it to test and develop a
Signal K server or a Home Assistant for a boat at home, over Wi-Fi.

- Sends and receives **all publicly known PGNs**: 647 definitions of 346 PGNs.
- **Consistent values**: heading, wind, speed, heel, position, and depth come from one model of a
  boat, and every PGN has its own interval.
- **Two sets of equipment**: everything, or an example boat with real models of Airmar, Garmin,
  B&G, Raymarine, and Yacht Devices.
- **Your own boat**: switch instruments on and off, add and change them, or import a JSON file.
- **A sea chart** with the boat, vectors for speed, current, and wind, and the vessels around it.
- **Steering**: keep a heading or an angle to the wind, sail to a waypoint (around land and shallows, with tacks when needed), zigzag, or a
  fixed rudder angle.
- **Origin of each value**: sent by an instrument, received, from the internet, or only calculated.
- **Your own polar diagram**: load a CSV file, and choose how well the boat is sailed.
- **Your own yacht**: enter its dimensions, view the polar diagram, heel, and leeway in charts, and keep it all in a
  JSON file.
- **Sensor errors**: let the wind sensor, log, compass, and heel sensor measure wrongly, and see whether your server
  corrects them.
- **Real conditions**: weather, waves, tide, current, depth, and AIS vessels at the place of the simulated
  boat. You can switch them off.
- **Real network behavior**: the devices claim an address and answer requests.
- **A Wi-Fi gateway as on board**: three servers like those of a Yacht Devices YDWG-02, with NMEA 0183
  for apps on a phone or tablet and RAW for Signal K and Home Assistant.
- **Sending and receiving** each have their own switch. After the installation, both are off.
- **The bus works like a real cable**: 250 kbit/s for sending and receiving together, and the priority
  decides what goes first.
- **A warning when the bus is overloaded**, because that can then happen on board as well.
- **Protection** against overload of your Home Assistant.
- **3D view** of the yacht at sea, with waves, sails, and wake. Your own device draws it.
- **Web interface** in Home Assistant, in English and Dutch, with all settings.

![Diagram: a simulated boat, a gateway with three servers, and the connected apps and servers](docs/images/setup-en.svg)

**For a test setup only. Never connect it to a real boat.**

## Installation

1. In Home Assistant, go to **Settings** > **Apps** > **Install app**.
2. Open the menu, select **Repositories**, and add the address of this repository followed by
   `#stable`.
3. Install **NMEA 2000 Simulator** and start it.
4. Open the web interface and switch on **Sending** and **Receiving**.

Home Assistant builds the image on your device. The first installation takes a few minutes.

The gateway ports have no password, because these protocols do not have one. Never open them to the
internet.

## Web interface

Under **Map**, you see where the boat sails, and where each value comes from:

![The boat on a sea chart with vectors, and next to it each value with its origin](docs/images/map-en.png)

Map data © [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors, sea marks ©
[OpenSeaMap](https://www.openseamap.org/) contributors (CC BY-SA).

Below the map, you open the 3D view:

![The yacht at sea in 3D, heeling close to the wind with full sails and a wake](docs/images/scene.jpg)

When there is more traffic than the bus can carry, every page shows a warning:

![The warning about an overloaded bus, with the delay and the PGNs which miss values](docs/images/overload-en.png)

Under **Connections**, you set up the gateway. **As on board** restores the default:

![The settings of the three servers and of UDP](docs/images/connections-en.png)

## Status

| Part | Status on 2027-01-01 |
| --- | --- |
| Version | 0.12.0 |
| Tests | 632 passed on macOS and in the CI, including real TCP and UDP connections |
| Web interface | checked in a browser: wide and phone, light and dark, English and Dutch |
| Load | measured on a Mac: about 4% of a processor core with three clients, 26% when two clients flood the app; on an Intel NUC with Home Assistant 7 to 8% of a core and 39 MB of memory with only Signal K connected |
| Build as an app | the CI builds the image for amd64, starts it, and checks every port; version 0.2.0 runs on an Intel NUC with Home Assistant; **not tested yet** on aarch64 |
| Real Signal K | works in both directions over RAW on TCP port 1457; Signal K sends back true wind (130306) and performance (130824), among others; the sensor errors are **not tested yet** with a real Signal K |
| App on iOS | works; vessels (AIS) in the app **not tested yet** |
| Live weather, waves, tide, current, and depth | tested with the real services; tide and current were **not compared** with measurements |
| Live AIS | tested with a recording of 1646 real messages; **not tested yet** with a lasting connection |
| Home Assistant as a client | **not tested yet** |
| PGNs of the example boat | from the documentation of the manufacturers; some intervals are an **assumption** |

## Documentation

The documentation is in Dutch.

| Subject | Document |
| --- | --- |
| Using the app and connecting servers | [DOCS.md](nmea2000_simulator/DOCS.md) |
| Installing, updating, and releasing | [docs/releasen.md](docs/releasen.md) |
| The equipment of the example boat | [docs/voorbeeldboot.md](docs/voorbeeldboot.md) |
| Which PGNs, and how realistic | [docs/pgns.md](docs/pgns.md) |
| Structure of the code | [docs/architectuur.md](docs/architectuur.md) |
| The API of the web interface | [docs/api.md](docs/api.md) |
| Sources | [docs/bronnen.md](docs/bronnen.md) |
| Ideas for later | [docs/backlog.md](docs/backlog.md) |

## Development

```bash
pip install -r requirements-dev.txt
```

```bash
python3 nmea2000_simulator/main.py --dev --data /tmp/n2ksim
```

The web interface is then on port 8099 of your computer. With `--dev`, the app only listens locally.
Before a commit, run:

```bash
ruff format . && ruff check . && python3 -m pytest
```

The CI also checks Prettier and ESLint with the rules of the Home Assistant frontend, and builds and
starts the image.

## License

[Apache License 2.0](LICENSE).

The PGN database is an unchanged copy of `canboat.json` from
[canboat](https://github.com/canboat/canboat), also under the Apache License 2.0. See
[LICENSE-canboat.txt](nmea2000_simulator/n2ksim/data/LICENSE-canboat.txt).

This project is not affiliated with Airmar, B&G, Garmin, Raymarine, Yacht Devices, or the National Marine
Electronics Association. Product names are only used to describe the simulated equipment.
