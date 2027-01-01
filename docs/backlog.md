# Backlog

Ideeën voor later.

## 3D-beeld van het jacht op zee (gimmick)

Een bewegend 3D-beeld van het jacht en zijn omgeving, waar je omheen draait en op in- en uitzoomt.

- **Apart te openen.** Het beeld staat standaard uit, en zolang het dicht is, kost het niets.
- **Het jacht:** de juiste vorm van romp, kiel, roer, mast en zeilen, uit de maten bij **Jacht**. Het helt, stampt, rolt en
  stuurt mee met de simulatie.
- **De zeilen:** de stand en de bolling volgen de schijnbare wind en de koers. Onder motor en voor anker zijn ze gestreken.
- **De omgeving:** water, golven met de hoogte, periode en richting van de simulatie, boeggolf, kielzog, spray, lucht en
  licht.

Eerst uitzoeken of het haalbaar is:

- **De server:** het tekenen hoort in de browser te gebeuren (WebGL), zodat de machine met Home Assistant alleen de waarden
  stuurt die hij nu ook al stuurt. Meet dat de belasting daar niet merkbaar stijgt.
- **Het apparaat dat kijkt:** meet de beeldsnelheid op een telefoon, een tablet en een computer. Kies minder detail als het
  te zwaar is, en meld het netjes zonder WebGL.
- **Vloeiend beeld:** de pagina krijgt nu maar af en toe nieuwe waarden, dus de browser moet daartussen zelf doorrekenen.
- **Eigen code of een pakket:** de app heeft nu geen externe JavaScript. Weeg eigen WebGL af tegen een meegeleverde
  bibliotheek, met de grootte, het onderhoud en de strenge Content-Security-Policy.
- **Vorm van het jacht:** teken een eigen model uit de maten. Neem geen 3D-model of lijnenplan over zonder passende
  licentie.
- **Rustig beeld:** minder beweging als het apparaat daarom vraagt (`prefers-reduced-motion`), en bediening met het
  toetsenbord.

De instelbare meetfouten van de sensoren zijn gebouwd; zie
[de handleiding](../nmea2000_simulator/DOCS.md#meetfouten-van-de-sensoren). Ook het getij in de route en de uitleg bij een
onbereikbaar waypoint zijn gebouwd; zie [Ondiep water](../nmea2000_simulator/DOCS.md#ondiep-water).
