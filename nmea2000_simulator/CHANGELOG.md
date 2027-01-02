# Changelog

## 0.14.2 - 2027-01-02

- **Opgelost: de route verdween als je zenden uitzette.** De kaart toonde dan een rechte lijn naar het waypoint. Nu staat de
  simulatie op pauze: de route, de dieptes, het weer en het getij blijven bewaard, en de app vraagt niets nieuws op. Zet je
  zenden weer aan, dan vaart de boot meteen verder langs de route.
- **Duidelijker:** kies je een ander waypoint terwijl zenden uit staat, dan meldt de pagina dat de route komt zodra je het
  weer aanzet.

## 0.14.1 - 2027-01-02

- **Opgelost: geen route naar een ver waypoint.** Vanaf ongeveer 185 zeemijl, afhankelijk van de richting, weigerde
  EMODnet de dieptekaart, omdat het gebied te groot was. De app haalt een groot gebied nu in delen op.
- **Opgelost: de boot lette dan nergens meer op.** Lukt de kaart van de hele route niet, dan ontwijkt de boot nu wel het
  ondiepe water in de buurt. De pagina meldt dat, en de app probeert het opnieuw.
- **Opgelost: wachten na een fout.** Na een mislukte poging reageerde de app soms pas na een kwartier op een ander waypoint.
  Nu zoekt hij meteen opnieuw.

## 0.14.0 - 2027-01-01

- **Startpositie kiezen op de kaart.** Kies op het tabblad **Kaart** het bootje en tik op de plek waar de boot begint. Vaart
  hij naar een waypoint, dan blijft dat staan.
- **Opgelost: oude waarden na een overbelasting.** Was de bus lang vol, dan kwam een bericht met lage prioriteit soms na
  meer dan een minuut alsnog door. Nu vervalt een waarde die langer dan een seconde wacht, en een bericht van een server
  na vijf seconden. De melding noemt het PGN dat zo een waarde mist.

## 0.13.1 - 2027-01-01

- **Echter buiswater.** Aan de boeg spat rafelig schuim met fijne druppels op, precies waar de romp het water raakt, en het
  meest als de boeg in een golf valt. De zwevende witte bolletjes zijn weg.
- **Echter water bij het achterschip.** Het kielzog en de boeggolf zijn geen egale witte banen meer, maar schuim dat steeds
  verder openscheurt. Ook achter spat er water op als het achterschip in een golf zakt.

## 0.13.0 - 2027-01-01

- **De vorm hoort nu bij het jacht.** De lijnen van romp, kiel, roer, kajuit en tuigage staan bij **Jacht**, met een tekening
  die meeverandert, en in het exportbestand. Zo ziet ook een ander jacht er in 3D goed uit. Een ouder bestand zonder vorm
  blijft werken.
- **Een echt onderwaterschip.** De First 36.7 heeft de romp, de loden kiel, het roer en de saildrive van de tekeningen van de
  werf. Met de knop **≈** kijk je eronder.
- **Helmstok of stuurwiel.** Je kiest het bij **Besturing**; de standaard is een helmstok. De stuurman zit dan aan de hoge
  kant.
- **Toplicht onder zeil.** Korter dan 20 meter voert de boot onder zeil alleen het driekleurige licht in de mast.
- **Nieuwe standaardwaarden.** Zeiloppervlak, stabiliteit en hoogte van de windmeter volgen nu de gegevens van de werf en de
  ontwerper. De boot helt daardoor iets minder. Heb je zelf een afmeting gewijzigd, dan houdt je jacht al zijn eigen waarden.
- **Opgelost:** de lichten brandden al bij een lage zon.

## 0.12.0 - 2027-01-01

- **Je jacht in 3D.** Open onder de kaart een bewegend beeld van de boot op zee, en draai eromheen, ook onder water. Romp,
  kiel, mast en zeilen volgen de afmetingen bij **Jacht**. Helling, roer en zeilstand volgen de simulatie.
- **Met golven, kielzog, buiswater en daglicht.** De golven hebben de hoogte, periode en richting van de simulatie. In het
  donker voert de boot navigatielichten.
- **Zonder extra werk voor Home Assistant.** Je telefoon of computer tekent het beeld, en alleen zolang het open is.

## 0.11.0 - 2027-01-01

- **Ontwijken van land en ondiep water kan uit.** Onder **Ondiep water** zet je het uit om de computer te ontlasten. De app
  haalt dan geen dieptekaart op, zoekt geen route en kijkt niet vooruit. De boot let dan niet op de diepte en kan over land
  varen. Standaard staat het aan.

## 0.10.0 - 2027-01-01

- **De boot let op ondiep water, hoe je ook stuurt.** Bij koers houden, op de wind, slingeren en vast roer stopt hij en gaat
  hij voor anker. Kies een veilige koers, en hij vaart verder. Op weg naar een waypoint gaat hij overstag of wijkt hij uit.
- **Rekenen met het verwachte getij.** Nieuwe keuze naast het laagste getij. De route gebruikt het getij op het moment van
  aankomst, en de boot wacht voor een drempel op hoger water. De pagina meldt tot hoe laat.
- **Duidelijker als een waypoint niet bereikbaar is.** De pagina meldt hoe diep de ondiepste plek op de beste weg is, en
  hoeveel water je tekortkomt.
- **Dieptekaart van EMODnet.** De app bewaart de dieptes rond de boot, dus een nieuwe route vraagt minder op. Hij haalt ze nu
  bij elke manier van varen op, niet alleen op weg naar een waypoint.
- **Opgelost: dezelfde startpositie nog eens kiezen.** Daarna bleven weer, getij en diepte soms lang weg.

## 0.9.0 - 2027-01-01

- **Om land en ondiep water heen.** Op weg naar een waypoint zoekt de boot de snelste veilige route op de dieptekaart van
  EMODnet, met je polar, de wind en de stroming. Je stelt in hoeveel water er onder de kiel moet blijven. De kaart toont
  de route.
- **Kies wanneer de boot overstag gaat.** **Zo min mogelijk** is bij gelijke wind het snelst. **Vaste maximale lengte** is
  handig om te testen hoe je servers op een overstag reageren.
- **Waypoint op land.** De boot vaart naar het dichtstbijzijnde bereikbare punt en de pagina meldt dat.

## 0.8.1 - 2027-01-01

Codereview, beveiligingscontrole en optimalisatie.

- **Dwarsafwijking bij een waypoint.** Koos je onderweg **Naar een waypoint**, dan begon het traject nog bij het beginpunt.
  Servers kregen daardoor meteen een grote dwarsafwijking. Het traject begint nu waar de boot is.
- **Twee vingers op de kaart.** Die kunnen niet meer per ongeluk een waypoint kiezen of de kaart laten springen.
- **Kaart bij de datumgrens.** Waypoint, schepen en gevaren route staan nu ook goed als ze aan de andere kant van 180°
  liggen.
- **Instellingen bij stroomuitval.** De app zet ze eerst echt op de schijf en vervangt daarna pas het oude bestand.
- **Beveiliging.** De gebruikte pakketten hebben geen bekende kwetsbaarheden. De controles op GitHub voeren geen
  installatiescripts van pakketten meer uit.

## 0.8.0 - 2027-01-01

- **Op de wind sturen.** De boot houdt een vaste hoek met de ware wind en draait mee als de wind draait.
- **Naar een waypoint varen.** Kies een punt op de kaart met ⚑, of vul de positie in. De boot corrigeert voor verlijering
  en stroming, en gaat onder zeil overstag of gijpt als het punt recht in of recht voor de wind ligt. De kaart toont het
  punt, en de PGN's voor navigatie melden het.
- **Helling en verlijering live.** De grafiek bij **Jacht** toont de boot van dit moment, net als de polar.
- **AIS zonder schepen.** Kent de bron op deze plek geen schepen, dan staat er **Hier niets bekend** in plaats van **Live**.
- **Zeilen zonder polar.** Hoog aan de wind loopt de snelheid geleidelijk terug. Eerst viel de boot onder 35° ineens stil.

## 0.7.1 - 2026-12-31

- **Ontvangen ware wind.** Zendt een server zowel een windhoek vanaf de boeg als een windrichting ten opzichte van het
  noorden, dan toont **Boot** nu de hoek vanaf de boeg. Eerst stond er de richting, en die zat er door de stroom een
  paar graden naast.
- **Ontvangen hoeken van B&G.** De doelwindhoek, de optimale windhoek en de windhoek bij de mast kloppen nu ook over
  bakboord. Een doelwindhoek van -42° verscheen als -26,5°.

## 0.7.0 - 2026-12-31

- **Meetfouten van de sensoren.** Windmeter, log, kompas en hellingsensor kunnen verkeerd meten: elf fouten, elk apart
  in te stellen. Zo test je of een server zoals Signal K ze goed corrigeert. Standaard staan ze uit, en de boot vaart er
  niet anders door.
- **Jacht.** Een nieuw tabblad met de afmetingen van het jacht, standaard een Beneteau First 36.7. Ze bepalen onder
  meer helling, verlijering en snelheid. Die zijn daardoor anders dan in 0.6.0, ook zonder meetfouten.
- **Grafieken.** De polar rondom, met de boot en de beste hoeken, en helling en verlijering per windsnelheid.
- **Vergelijken.** Een tabel zet de werkelijkheid, de sensor en wat een server terugstuurt naast elkaar.
- **Importeren en exporteren.** Afmetingen, meetfouten en polar gaan samen in een JSON-bestand.
- **Kaart hersteld.** De kaart van OpenStreetMap was sinds 0.5.0 onzichtbaar; alleen de zeetekens waren te zien.
- **Beveiliging.** Alle Python-pakketten staan vast op een versie zonder bekende kwetsbaarheden. Een andere website kan
  niets wijzigen of live meelezen.
- **Stabiliteit.** Een ander scenario kiezen geeft geen schok meer in helling en wind.

## 0.6.0 - 2026-12-30

- **Ontvangen waarden bij Boot.** Zendt een server of app waarden van de boot, zoals Signal K, dan staan ze bij de
  tegel van die waarde, met het adres van de afzender. Zo vergelijk je ze meteen met de simulator. De gesimuleerde
  boot verandert er niet door.
- **Prestatiegegevens van B&G.** Uit PGN 130824 komen onder meer polarsnelheid, prestatie, doelsnelheid,
  doelwindhoek en VMG. Ze verschijnen zodra een server ze zendt.
- **Andere apparaten.** Het tabblad Instrumenten toont welke andere afzenders op het netwerk zitten en welke PGN's ze
  zenden.

## 0.5.0 - 2026-12-30

- **Kaart.** Een nieuw tabblad toont de boot op een zeekaart van OpenSeaMap, met vectoren voor snelheid, stroming
  en wind, de gevaren route en de schepen. Eronder staan alle verzonden en ontvangen gegevens. Het overzicht
  heeft een kleine versie.
- **Instrumenten.** De voorbeeldboot is aan te passen: instrumenten aan- en uitvinken, toevoegen, wijzigen en
  verwijderen. Met een JSON-bestand kun je een boot exporteren en importeren.
- **Naam, roepnaam en MMSI.** In te stellen op het tabblad Instrumenten, met algemene gegevens als begin. Met een
  MMSI meldt de AIS700 ze als eigen schip.
- **Sturen.** Kies tussen koers houden met een instelbare variatie, slingeren, en een vaste roerhoek. Het roer
  bepaalt nu echt hoe snel de boot draait; eerder was het alleen een getoonde waarde.
- **Herkomst.** Bij elke waarde en elk bericht staat of een instrument het zendt, of het is ontvangen, of het van
  internet komt, of dat alleen de simulator het berekent. Motor, accu, tanks en schakelpaneel verdwijnen uit het
  overzicht als de boot er geen instrument voor heeft.
- **Grillige wind.** De windrichting draait nu willekeurig, in minuten en in vlagen. Eerder was het een vaste golf van
  vijf minuten.
- **Documentatie.** De webinterface heeft links naar de handleiding, en per PGN naar Canboat.
- **Beveiliging.** Naam, roepnaam en MMSI komen niet als gewijzigde instelling in het debuglogboek. Staat de zeekaart
  uit, dan haalt ook de app zelf geen kaartbeelden meer op. Het geheugen voor kaartbeelden heeft een grens van 20 MB.
  De bouwstappen op GitHub staan vast op een commit.
- **Stabiliteit.** Een geïmporteerde boot wordt strenger gecontroleerd, en één verkeerde waarde legt het zenden niet
  meer stil. Snel achter elkaar instrumenten aan- of uitvinken gaat niet meer mis.

## 0.4.0 - 2026-12-30

- **Getij.** De diepte is nu de kaartdiepte plus het getij van dat moment. Het overzicht toont beide apart.
- **Stroming per kwartier.** De stroming draait en verandert met het getij mee, en blijft twee dagen vooruit
  bekend als internet wegvalt.
- **Stroming werkt overal door.** De boot zeilt in de wind ten opzichte van het water, en voor anker ligt hij in
  de stroom en meet het log het water dat langs stroomt. Eerder telde de stroming alleen mee in koers en
  snelheid over de grond.
- **Verlijering.** Onder zeil drijft de boot enkele graden van de wind af.
- **Dieptemeter.** De meter zendt de diepte onder de transducer met de afstand tot het wateroppervlak. Een
  plotter of Signal K toont daardoor mogelijk een andere diepte dan voorheen.

## 0.3.0 - 2026-12-30

- **Zeilen met je eigen polar.** Kies in de webinterface een CSV-bestand; de boot zeilt dan volgens die
  tabel.
- **Prestatie en variatie.** Stel in welk deel van de polarsnelheid de boot haalt, en hoeveel dat
  willekeurig op en neer gaat.
- **Echt weer, zee en diepte.** Wind, golven, stroming, temperatuur, luchtdruk en diepte komen van internet,
  voor de positie van de gesimuleerde boot. De golven laten de boot rollen, stampen en rijzen.
- **Echte schepen.** De AIS-ontvanger geeft schepen binnen 50 zeemijl door, van Open Waters AIS. Vul daarvoor
  eerst een contactadres in bij de configuratie van de app.
- **Veiliger en steviger.** Een nieuwe versie van aiohttp lost bekende beveiligingslekken op. Een vreemd of heel
  groot antwoord van een internetdienst kan de app niet meer laten stoppen, en een dienst kan de app niet naar
  een ander adres doorsturen.
- **AIS voor apps op telefoon of tablet.** De gateway zet schepen om naar NMEA 0183 (`!AIVDM`), zoals een echte
  YDWG-02.
- **Startpositie instelbaar.** De boot begint op de plek die je kiest, ook na een herstart.
- **Raymarine AIS700 in de voorbeeldboot.** Met AIS en een eigen gps, dus een tweede bron voor de positie.
- **Let op bij het bijwerken:** echt weer, zee en diepte staan aan. Zolang zenden aan staat, gaat de
  gesimuleerde positie naar de weer- en dieptedienst. Je zet dit uit bij Positie en live gegevens.

## 0.2.0 - 2026-12-30

- **Voorbeeldboot met wifi-gateway.** De Yacht Devices YDWG-02 staat er nu als zevende apparaat in.
- **Gateway instelbaar in de webinterface.** Drie servers zoals op een YDWG-02 (poort 1456, 1457 en
  1458) en UDP. Per server kies je het formaat, de richting en het aantal verbindingen.
- **NMEA 0183 voor apps op telefoon of tablet.** Server 1 zendt de gangbare zinnen.
- **Zoals aan boord.** Eén knop zet server 1 op NMEA 0183 en server 2 op RAW, voor Signal K en Home
  Assistant (type `text`).
- **Zenden en ontvangen apart aan of uit.** Twee knoppen vervangen Pauzeren. Na een nieuwe installatie
  staan ze uit.
- **De bus werkt als een echte kabel.** Zenden en ontvangen delen 250 kbit/s, en de prioriteit bepaalt
  wie voorgaat. Een volle bus vertraagt berichten of laat ze vervallen, zoals aan boord.
- **Melding bij een volle bus.** De webpagina waarschuwt als de bus druk of overbelast is, en noemt de
  vertraging en de PGN's die waarden missen.
- **Bescherming van Home Assistant.** Een server die te veel zendt, wordt afgeremd. Gebruikt de app te
  veel van de processor, dan stopt ze zelf met zenden en ontvangen.
- **Foutopsporing.** Onder Verbindingen leg je details en al het busverkeer vast en download je het logboek,
  zonder IP-adressen.
- **Leesbare waarden.** Bij Ontvangen wissel je tussen hexadecimale gegevens en waarden in graden, knopen
  en °C.
- **Tijden kloppen.** Een bericht krijgt de tijd waarop het over de bus gaat, ook als het moest wachten.
- **Ontvangen is completer.** Het logboek slaat bij druk verkeer minder berichten over, en zoeken werkt ook
  als de lijst stilstaat.
- **Stabieler.** Een te lang bericht verbreekt de verbinding niet meer, een wijziging tijdens het opslaan
  gaat niet meer verloren, en stoppen duurt korter.
- **Let op bij het bijwerken:** zenden en ontvangen staan na het bijwerken uit. De poorten 60002 en 8881
  en de optie UDP-doelen zijn vervallen. Kies het formaat bij een server, en vul UDP-doelen in de
  webinterface in.
- **Illustraties** in de README's en de documentatie.

## 0.1.0 - 2026-12-30

- **Eerste versie.** Gesimuleerde boot met twaalf apparaten op een virtueel NMEA 2000-netwerk.
- **Alle PGN's uit canboat 10.2.0** zijn te zenden en te ontvangen: 647 definities van 346 PGN's.
- **Uitrusting "Alles" of "Voorbeeldboot"**: twaalf algemene apparaten, of zes bestaande modellen
  van Airmar, Garmin en B&G.
- **Gateways** voor Yacht Devices RAW (TCP en UDP), Actisense N2K ASCII en EBYTE CAN.
- **Webinterface** in het Nederlands en Engels: overzicht, zenden, ontvangen en verbindingen.
