# 3734 kész rajz — 2026-12-23

**3734 kész rajz van 322 településen; ebből 3700 magyar, 319 magyar
településen.** Előtte 410 volt, ebből 376 magyar, 41 városban. Mind a 410
korábbi rajz címe és tartalma változatlan. Az app beépített 50 nagyobb magyar
városa közül (`MAJOR_HUNGARIAN_CITIES`) **49-nek van rajza, Salgótarjánnak
nincs.** Magyarország 3156 településének többségén sincs saját rajz: ezeknél az
app a legközelebbi kész rajzokat ajánlja.

Legalább tíz rajz 74 településen van:

| Település | Rajz | Település | Rajz | Település | Rajz | Település | Rajz |
| --- | ---: | --- | ---: | --- | ---: | --- | ---: |
| Budapest | 605 | Mosonmagyaróvár | 42 | Zalaegerszeg | 24 | Csorvás | 14 |
| Szeged | 163 | Gödöllő | 40 | Tárnok | 23 | Hajdúszoboszló | 14 |
| Debrecen | 88 | Karcag | 39 | Békés | 22 | Vecsés | 14 |
| Pécs | 85 | Orosháza | 36 | Csömör | 22 | Balatonfüred | 13 |
| Hódmezővásárhely | 81 | Kiskunfélegyháza | 35 | Sopron | 21 | Budakalász | 13 |
| Cegléd | 78 | Székesfehérvár | 35 | Szekszárd | 21 | Keszthely | 13 |
| Kecskemét | 70 | Miskolc | 33 | Hajdúböszörmény | 20 | Mezőtúr | 13 |
| Gyál | 67 | Dunaharaszti | 32 | Szarvas | 20 | Bácsalmás | 12 |
| Nyíregyháza | 64 | Kiskunhalas | 31 | Szombathely | 19 | Esztergom | 12 |
| Győr | 62 | Törökbálint | 30 | Gárdony | 18 | Tatabánya | 12 |
| Érd | 62 | Gyöngyös | 29 | Nagykanizsa | 18 | Balatonalmádi | 11 |
| Békéscsaba | 61 | Hajdúnánás | 29 | Vác | 18 | Kiskőrös | 11 |
| Jászberény | 60 | Eger | 28 | Kisújszállás | 17 | Monor | 11 |
| Makó | 57 | Kaposvár | 28 | Törökszentmiklós | 17 | Üröm | 11 |
| Nagykőrös | 57 | Szentes | 28 | Jászapáti | 16 | Celldömölk | 10 |
| Budaörs | 53 | Veszprém | 28 | Balassagyarmat | 15 | Kalocsa | 10 |
| Dunakeszi | 52 | Diósd | 26 | Mezőberény | 15 | Remeteszőlős | 10 |
| Baja | 51 | Pápa | 26 | Mezőkövesd | 15 |  |  |
| Gyula | 47 | Szolnok | 25 | Nagytarcsa | 15 |  |  |

További 245 településen egytől kilencig terjed a számuk.

A magyar rajzok hossza 4,0–22,1 km (a felük 8 km alatti), alakhűségük
0,786–0,921, és 105-féle alak szerepel köztük. 3472 rajz alakhűsége legalább 0,84.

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
   alakkal. Csak az egyezők mentek tovább. Kivétel a külön kért négy alak
   (piszoár, tisztasági betét, tangabugyi, boxeralsó) 24 rajza: ezeket a nevük
   ismeretében válogatta ki, a hivatalos openrouteservice pedig 26 vonalból
   24-et fogadott el.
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

- A kezdőlap három egyforma széles sávból áll: a kész rajzok, a saját rajz
  készítése és a nyilvános galéria. A saját rajz öt kiindulása egyetlen
  választósorban van, egyszerre csak egy látszik.
- Az „Open in the planner” gomb rögtön a kész útvonalat nyitja meg.
- A rajzoldalak és a galéria a kezdőlap megjelenését követik.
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
- A falvak keresése elkészült: 2889 helyből 157-en akadt elég jó vonal. Az
  utolsó 77 megerősített vonalból 68 felelt meg az utcákon is. A kis utcahálózat ritkán ad ki 4 km-nél hosszabb zárt alakot.
- Salgótarjánban a völgyekbe szorult utcák nem adnak ki megfelelő alakot. Az
  egyetlen jó alak, egy 7,7 km-es autó, 41%-ban földúton vezetne a megengedett 8%
  helyett.
- A rajzok eloszlása egyenetlen: minden hatodik budapesti.
- Az app nyelve angol. A korábban közzétett magyar rajzoldalak (`/rajzok`)
  megmaradtak, de az app nem vezet rájuk.
- A járda, burkolat és sebességhatár adatai, valamint a települések nevei és
  középpontjai (`hungarian_places.json`) az OpenStreetMapből származnak, és
  hiányosak lehetnek.
