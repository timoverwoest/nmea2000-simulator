# Installeren, updaten en uitbrengen

## Hoe het werkt

```
commit op main → CI groen → tag en GitHub-release → workflow zet "stable" op de tag
→ Home Assistant ziet de nieuwe versie → Update kiezen
```

Home Assistant volgt de branch `stable`. Een push naar `main` verandert thuis dus niets. De image
wordt op Home Assistant zelf gebouwd; dat duurt bij de eerste installatie enkele minuten.

## Installeren

1. Open in Home Assistant **Settings > Apps > Install app**, dan het menu en **Repositories**.
2. Voeg het adres van deze repo toe, met `#stable` erachter.
3. Installeer **NMEA 2000 Simulator**, start de app en zet eventueel **Show in sidebar** aan.

De branch `stable` bestaat pas na de eerste release. Dat een adres met `#stable` werkt, volgt uit de
broncode van de Supervisor en is nog niet op een apparaat getest.

## Een versie uitbrengen

1. Verhoog de versie op twee plaatsen: `nmea2000_simulator/config.yaml` en `__version__` in
   `n2ksim/__init__.py`. Een test bewaakt dat ze gelijk zijn.
2. Zet bovenaan `nmea2000_simulator/CHANGELOG.md` een blok `## X.Y.Z - JJJJ-MM-DD`. Home
   Assistant toont dat bij de update.
3. Werk "Status" in `README.md` en "Stand van zaken" in `README.nl.md` bij.
4. Commit `vX.Y.Z: <samenvatting>`, push naar `main` **zonder tag** en wacht tot de CI groen is.
5. Maak de tag `vX.Y.Z` en de GitHub-release, met de commitregel als titel en het CHANGELOG-blok
   zonder kopregel als tekst.
6. Controleer dat de workflow **Release** groen is. Die weigert als de tag niet bij de versie past.
7. Kies in Home Assistant **Check for updates** en werk bij.

**Terugdraaien:** Home Assistant kan een app niet naar een oudere versie zetten. Maak daarom voor
een update een back-up van de app, of breng een patchversie uit met de oude code.
