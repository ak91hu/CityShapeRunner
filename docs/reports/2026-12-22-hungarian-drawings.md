# Kész rajzok magyar városokhoz — 2026-12-22

A cél legalább 200 magyar rajz volt, amely jól kivehető, könnyen követhető és
ténylegesen bejárható. **376 készült el 41 magyar városban, 48-féle
alakkal**; előtte 118 volt 11 városban. A külföldi városok
34 rajza nem változott.

| Város | Rajz | Város | Rajz | Város | Rajz |
| --- | ---: | --- | ---: | --- | ---: |
| Budapest | 87 | Hajdúnánás | 7 | Vecsés | 3 |
| Cegléd | 36 | Orosháza | 7 | Debrecen | 2 |
| Szeged | 20 | Baja | 6 | Hajdúszoboszló | 2 |
| Hódmezővásárhely | 18 | Békés | 6 | Kisújszállás | 2 |
| Békéscsaba | 16 | Győr | 6 | Mosonmagyaróvár | 2 |
| Gyál | 16 | Nyíregyháza | 6 | Pápa | 2 |
| Nagykőrös | 15 | Dunakeszi | 5 | Szarvas | 2 |
| Érd | 13 | Gyula | 5 | Szentes | 2 |
| Jászberény | 13 | Hajdúböszörmény | 4 | Eger | 1 |
| Kecskemét | 12 | Pécs | 4 | Mohács | 1 |
| Makó | 12 | Kiskőrös | 3 | Monor | 1 |
| Karcag | 11 | Kiskunhalas | 3 | Sarkad | 1 |
| Kiskunfélegyháza | 10 | Mezőtúr | 3 | Székesfehérvár | 1 |
| Gyöngyös | 7 | Szolnok | 3 |  |  |

## Mi kell ahhoz, hogy egy rajz bekerüljön

1. **Alak.** A meglévő sablonok mellé Claude 36 egyszerű, nagy részletekből álló
   alakot rajzolt. A GPT-6 Luna csak a formát látta, nevet nem; az a 25 maradt,
   amelyet az első tippek között megnevezett. A katalógus mérete nem változott,
   mert ezek azonos nevű, gyengébb rajzokat váltottak le.
2. **Követhetőség.** Legfeljebb 9 kanyar kilométerenként, legfeljebb egy
   visszafordulás, legfeljebb 5% kétszer bejárt szakasz. Ha a tervezett útvonal
   egy zsákutcába kitér és visszajön, a program elhagyja az azt okozó
   segédpontot, és újra megtervezi az útvonalat.
3. **Bejárhatóság.** A térképadatok szerint legfeljebb 3% vezethet olyan főúton,
   amelynek nincs járdája, vagy amelyen járda nélkül 50 km/h-nál többet szabad
   menni, és legfeljebb 8% földúton. Az útvonaltervező által jelzett komp,
   építkezés, lépcső, illetve 10% feletti murvás vagy rossz szakasz kizáró ok.
4. **Éles kapuk.** Minden vonalat az éles tervező útja mért le a Directions
   szolgáltatással, a szokásos, változatlan küszöbökkel.
5. **Felismerhetőség.** Claude a jelölteket keverve, név nélkül nézte át, és a
   válaszait a kulcs megnyitása előtt írta le. Csak az maradt, amelynek a neve
   egyezett. A megtervezett, végleges vonalakat is átnézte név nélkül, és a
   hurkos vagy félreérthető rajzokat kivette.

A régi magyar rajzok is átmentek ugyanezen: a 118-ból 46 maradt, a többi elbukott
vagy jobb változat váltotta le. A megszűnt rajzoldalak helyén a kész rajzok
listája jelenik meg.

A végleges rajzok hossza 5,2–22,1 km (a felük 9,6 km alatti), 374 futás és 2
kerékpárút. Kilométerenként középen 5,5, legfeljebb 8,9 kanyar van bennük, és
84%-ukban egyáltalán nincs visszafordulás. Alakhűségük 0,795–0,899.

## Hibás városközpontok

A keresés közben derült ki, hogy a beépített várostáblában 21 magyar település
középpontja 1,5–35 km-rel el volt csúszva. Orosháza, Vác, Szentendre, Gyula,
Pápa, Békés és Fonyód rajzait az app emiatt a város mellé tervezte. Az értékek
most az OpenStreetMap településpontjai. A Balaton-parti ajánlások táblázatában
egy sor változott, az új nyíl alak miatt.

## Korlátok

- Emberi próbanézők nem voltak. A bíráló ismerte a lehetséges alakok listáját,
  és az alakok egy részét is ő rajzolta, ezért a felismerhetőség nem független
  mérés.
- Egy második modell jóval rosszabbul teljesített. A GPT-6 Luna a 376 végleges
  vonalhoz a 48 alak listájából választott: elsőre 84-et (22%), három tippből
  135-öt (36%) talált el; véletlenül 2% és 6% lenne. A szemüveget és a patkót
  szinte soha nem ismerte fel, ezért nem szűrtünk vele. A rajzok felirattal
  együtt jelennek meg; hogy egy idegen név nélkül mennyit ismer fel, azt csak
  emberekkel lehet megmérni.
- A járda, a burkolat és a sebességhatár az OpenStreetMapből származik, és ott
  gyakran hiányzik. Forgalmat, útépítést, zárt kaput a program nem lát, és
  senki sem futotta le ezeket az útvonalakat.
- Ahol nincs rácsos utcahálózat, ott kevés a jó rajz. A megkeresett városok
  közül nem maradt megfelelő: Abony, Balmazújváros, Berettyóújfalu,
  Csongrád, Dunaújváros, Hatvan, Kalocsa, Kaposvár, Keszthely, Kisvárda,
  Kunszentmárton, Mátészalka, Mezőberény, Miskolc, Nagykanizsa, Paks,
  Püspökladány, Siófok, Sopron, Szigetszentmiklós, Szombathely, Tótkomlós,
  Törökszentmiklós, Vác, Zalaegerszeg.

## Új város készítése

```
python scripts/build_street_finds.py search Város "Nagyváros@szélesség,hosszúság"
python scripts/build_street_finds.py sheets
python scripts/build_street_finds.py publish válaszok.json --routes 300
```

A `publish` minden mérést megőriz, így megszakítás után nem kér újra
útvonalat, és nem írja felül annak a városnak a fájlját, amelynek még van át nem
nézett rajza. 6 GB memóriájú gépen négy keresés futott egyszerre.
