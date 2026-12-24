# 3637 kész rajz — 2026-12-23

**3637 kész rajz van 322 településen; ebből 3604 magyar, 319 magyar
településen.** Előtte 410 volt, ebből 376 magyar, 41 városban. A 410
korábbi rajz közül csak azok kerültek ki, amelyek nem végig valódi úton
vezettek. Az app beépített 50 nagyobb magyar
városa közül (`MAJOR_HUNGARIAN_CITIES`) **49-nek van rajza, Salgótarjánnak
nincs.** Magyarország 3156 településének többségén sincs saját rajz: ezeknél az
app a legközelebbi kész rajzokat ajánlja.

Legalább tíz rajz 73 településen van:

| Település | Rajz | Település | Rajz | Település | Rajz | Település | Rajz |
| --- | ---: | --- | ---: | --- | ---: | --- | ---: |
| Budapest | 560 | Mosonmagyaróvár | 42 | Tárnok | 23 | Hajdúszoboszló | 14 |
| Szeged | 159 | Gödöllő | 39 | Békés | 22 | Nagytarcsa | 14 |
| Debrecen | 86 | Karcag | 39 | Zalaegerszeg | 22 | Vecsés | 14 |
| Pécs | 85 | Orosháza | 36 | Sopron | 21 | Keszthely | 13 |
| Hódmezővásárhely | 81 | Székesfehérvár | 34 | Szekszárd | 21 | Mezőtúr | 13 |
| Cegléd | 77 | Miskolc | 33 | Hajdúböszörmény | 20 | Balatonfüred | 12 |
| Kecskemét | 69 | Dunaharaszti | 32 | Szarvas | 20 | Budakalász | 12 |
| Gyál | 65 | Kiskunhalas | 31 | Csömör | 19 | Bácsalmás | 12 |
| Nyíregyháza | 64 | Kiskunfélegyháza | 30 | Nagykanizsa | 18 | Esztergom | 12 |
| Győr | 62 | Törökbálint | 30 | Kisújszállás | 17 | Tatabánya | 12 |
| Érd | 62 | Gyöngyös | 29 | Törökszentmiklós | 17 | Balatonalmádi | 11 |
| Békéscsaba | 61 | Hajdúnánás | 29 | Vác | 17 | Kiskőrös | 11 |
| Jászberény | 60 | Eger | 28 | Gárdony | 16 | Monor | 11 |
| Makó | 57 | Szentes | 28 | Jászapáti | 16 | Üröm | 11 |
| Nagykőrös | 57 | Veszprém | 28 | Szombathely | 16 | Celldömölk | 10 |
| Dunakeszi | 52 | Kaposvár | 26 | Balassagyarmat | 15 | Kalocsa | 10 |
| Baja | 51 | Pápa | 26 | Mezőberény | 15 |  |  |
| Budaörs | 51 | Diósd | 25 | Mezőkövesd | 15 |  |  |
| Gyula | 47 | Szolnok | 25 | Csorvás | 14 |  |  |

További 246 településen egytől kilencig terjed a számuk.

A magyar rajzok hossza 4,0–22,1 km (a felük 8 km alatti), alakhűségük
0,786–0,921, és 105-féle alak szerepel köztük. 3380 rajz alakhűsége legalább 0,84.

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
5. **Az út alja.** December 24-én mind a 3700 magyar rajz teljes útvonala alatt
   ötméterenként megnéztük, milyen OpenStreetMap-út van. Minden méter alatt
   volt térképezett út, de 96 rajz 25 méternél hosszabban kitaposott ösvényen,
   peronon, épület belsejében, tervezett vagy lezárt úton ment: ezek kikerültek.
   Az aluljáró megengedett. A 34 külföldi rajz mentett vonalát külön néztük
   meg: egy milánói került ki.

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
