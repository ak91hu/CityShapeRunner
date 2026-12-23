# 3641 kész rajz — 2026-12-23

**3641 kész rajz van 285 településen; ebből 3607 magyar, 282 magyar
településen.** Előtte 410 volt, ebből 376 magyar, 41 városban. Mind a 410
korábbi rajz címe és tartalma változatlan. Az app beépített 50 nagyobb magyar
városa közül (`MAJOR_HUNGARIAN_CITIES`) **49-nek van rajza, Salgótarjánnak
nincs.** Magyarország 3156 településének többségén sincs saját rajz: ezeknél az
app a legközelebbi kész rajzokat ajánlja.

Legalább tíz rajz 73 településen van:

| Település | Rajz | Település | Rajz | Település | Rajz | Település | Rajz |
| --- | ---: | --- | ---: | --- | ---: | --- | ---: |
| Budapest | 604 | Mosonmagyaróvár | 42 | Zalaegerszeg | 24 | Hajdúszoboszló | 14 |
| Szeged | 162 | Gödöllő | 40 | Tárnok | 23 | Vecsés | 14 |
| Debrecen | 87 | Karcag | 39 | Békés | 22 | Balatonfüred | 13 |
| Pécs | 83 | Orosháza | 36 | Csömör | 21 | Budakalász | 13 |
| Hódmezővásárhely | 80 | Kiskunfélegyháza | 35 | Sopron | 21 | Keszthely | 13 |
| Cegléd | 78 | Székesfehérvár | 34 | Szekszárd | 21 | Mezőberény | 13 |
| Kecskemét | 70 | Miskolc | 33 | Szarvas | 20 | Mezőtúr | 13 |
| Gyál | 67 | Dunaharaszti | 32 | Hajdúböszörmény | 19 | Tatabánya | 12 |
| Nyíregyháza | 64 | Kiskunhalas | 31 | Szombathely | 19 | Balatonalmádi | 11 |
| Békéscsaba | 61 | Törökbálint | 30 | Gárdony | 18 | Kiskőrös | 11 |
| Érd | 61 | Gyöngyös | 29 | Vác | 18 | Monor | 11 |
| Jászberény | 60 | Hajdúnánás | 29 | Kisújszállás | 17 | Üröm | 11 |
| Győr | 58 | Eger | 28 | Nagykanizsa | 17 | Bácsalmás | 10 |
| Makó | 57 | Kaposvár | 28 | Törökszentmiklós | 17 | Celldömölk | 10 |
| Nagykőrös | 55 | Szentes | 28 | Jászapáti | 16 | Esztergom | 10 |
| Budaörs | 53 | Veszprém | 27 | Balassagyarmat | 15 | Kalocsa | 10 |
| Baja | 51 | Pápa | 26 | Mezőkövesd | 15 |  |  |
| Dunakeszi | 50 | Diósd | 25 | Nagytarcsa | 15 |  |  |
| Gyula | 46 | Szolnok | 25 | Csorvás | 14 |  |  |

További 209 településen egytől kilencig terjed a számuk, ebből 84 helyen egy van.

A magyar rajzok hossza 4,0–22,1 km (a felük 8 km alatti), alakhűségük
0,786–0,921, és 101-féle alak szerepel köztük. 3379 rajz alakhűsége legalább 0,84.

## Hogyan készültek

A feltételek a [korábbi jelentésben](2026-12-22-hungarian-drawings.md) leírtak,
és nem lazultak. Az új rajzoknál három szabály szigorodott: a vonal nem
keresztezheti önmagát (egy második, 500 m²-nél nagyobb bezárt terület kizáró ok),
a kész út 4–25 km hosszú lehet, és a második körben az alakhűség legalább 0,84,
az elkészült úton is. A hurkokra vonatkozó szabálynak 19 régi rajz nem felelne
meg; ezek a címük miatt maradtak.

1. **Keresés.** A program a városok sűrű utcahálózatú részeit, majd a kisebb
   településeket nézte végig, 210 alakkal. A munka a GitHub Actions gépein futott,
   a térkép a Geofabrik országos OpenStreetMap-kivonata. Az új
   `scripts/street_tracer.py` minden elhelyezést végigkövet az utcákon, amíg az
   idő engedi.
2. **Átnézés név nélkül.** Claude számozott, felirat nélküli vonalakat nézett
   meg, és megnevezte őket: 8248 válaszból 7979 (97%) egyezett a szándékolt
   alakkal. Csak az egyezők mentek tovább.
3. **Valódi tervezés.** Minden megmaradt vonalat útvonaltervező járt végig, az
   éles kapukon át. A második körben ez saját openrouteservice 10.2.0 volt, ugyanazzal a
   gyalogos profillal. 86 vonalon a hivatalos szolgáltatással
   összevetve mind a 86 döntés egyezett, és az alakhűség sem tért el.
   A 6635 megtervezett vonalból 5600 felelt meg.
4. **A kész út ellenőrzése.** A 3231 új út középen 0,3%-kal tér el az átnézett
   vonaltól. Az a 132, amely 3%-nál többel tért el, újra név nélküli átnézésre
   került; öt közülük már nem volt egyértelmű, ezek kimaradtak.

Egymáshoz közeli helyeken ugyanaz a rajz csak egyszer szerepel, ezért kevesebb a
kész rajz, mint a megfelelt vonal.

## Ami az appban változott

- A kezdőlap a kész rajzokkal indul: mennyi van, keresés településre vagy
  rajzra, a legtöbb rajzot kínáló városok és hat minta.
- A rajzoldalakon táv és alak szerint lehet szűrni, a GPX közvetlenül letölthető,
  az oldal megosztható. A kereső minden magyar települést ismer.
- Kisebb településnél a 12 km-en belüli szomszédok rajzai is megjelennek, ha
  helyben nyolcnál kevesebb a megfelelő hosszúságú.
- A nagy városok kártyáit és a webhelytérképet a szerver megjegyzi, nem
  minden kérésnél készíti el újra.

## Mérések

- A webhelytérkép mind a 7864 címe megnyílt, mielőtt az öt rajz kikerült. Egy
  oldal középen 15–22 ms alatt készül el a fejlesztői gépen.
- A folyamat ugyanazon a gépen, az oldalak bejárása után nagyjából 25 MB-tal foglal
  többet, mint a korábbi változat (337, illetve 311 MB Windowson). Az éles 256 MB-os példányon
  ezt a kiadás után kell megfigyelni.
- Tíz település egy-egy véletlen rajza a teljes `/generate` úton, a hivatalos
  útvonalszolgáltatással, GPX-szel együtt: tíz sikerült, a mentettel egyező
  hosszal és alakhűséggel.

## Korlátok

- **Ezeket az utakat senki sem futotta le**, és emberi próbanéző sem volt. A
  bíráló ismerte a lehetséges alakokat, ezért a 97% nem azt jelenti, hogy egy
  idegen is ennyit ismerne fel.
- A falvak keresése félig készült el a kiadásig: 1440 helyből 86-on akadt
  megfelelő vonal. A kis utcahálózat ritkán ad ki 4 km-nél hosszabb zárt alakot.
- Salgótarjánban a völgyekbe szorult utcák nem adnak ki megfelelő alakot. Az
  egyetlen jó alak, egy 7,7 km-es autó, 41%-ban földúton vezetne a megengedett 8%
  helyett.
- A rajzok eloszlása egyenetlen: minden hatodik budapesti.
- A saját tervező felülete egyelőre angol; a rajzoldalak magyarul is olvashatók.
- A járda, burkolat és sebességhatár adatai, valamint a települések nevei és
  középpontjai (`hungarian_places.json`) az OpenStreetMapből származnak, és
  hiányosak lehetnek.
