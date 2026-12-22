# Keresés az utcákban — 2026-12-22

## A probléma

Az ajánló az alakból indul, és azt próbálja ráilleszteni a városra. A korábbi
saját mérésben három különböző keresési seed ugyanazt az útvonalat adta. Az
eredmény emiatt sok embernél ugyanaz az egyszerű forma: a mostani mérésben
Szegeden rombusz, Budapesten négyzet.

Négy, a szolgáltatók által írt áttekintést néztünk meg:
[CityHeart](https://cityheart.run/blog/best-gps-art-tools/),
[RouteSketcher](https://routesketcher.com/p/blog/19-best-gps-art-apps),
[Draw My Loop](https://drawmyloop.com/en/gps-art-generator) és
[Motera](https://www.motera.app/strava-art-generator). Az ott leírt eszközöknél a
felhasználó választ alakot, és a program ahhoz keres utcát. Olyan eszközt egyik
oldal sem említ, amely az utcahálózathoz keres alakot a teljes katalógusból. Ez
az említés hiánya, nem bizonyíték arra, hogy ilyen nem létezik.

## A megoldás

A keresés iránya megfordul: a helyi utcahálózathoz mérjük a katalógus
felismerhető, egyvonalas rajzait, és a legjobb elhelyezéseket végigjárjuk az
összefüggő gráfon. Ez kétféleképpen érhető el:

- **Előre elkészített rajzok.** Munkaállomáson készülnek, a kiszolgáló csak kis
  JSON-fájlokat olvas. Ez megy az éles, 256 MB-os példányon.
- **Élő keresés** bárhol, ha `SHAPE_GRAPH_ENABLED=true`.

A találat előnézet, GPX nélkül. A „Create route” a megtalált utcákat legfeljebb
50 irányponttal adja át a `/generate` végpontnak, amely újra megtervezi és
ugyanazokon a minőségi kapukon ellenőrzi. A küszöbök nem változtak. Ha a talált
útvonal megbukik, a megszokott keresés is lefut, és a jobbik eredmény marad meg.

A találat linkként megosztható. A link a rajz helyét is tartalmazza.

## AI-val készült rajzok

A régi, egyvonalas sablonok többségét egy képfelismerő modell a neve nélkül nem
ismerte fel. 27 új sziluett került a katalógusba: 13-at a GPT-6 Luna, 14-et a
Claude rajzolt. Mindegyiket felismerte legalább egy vakpróbában egy modell, amely
csak a formát látta. Nyolc közülük gyengébb régi rajzot vált le. Egy futó alakot
kivettünk, mert rácsos utcákon horogkeresztre emlékeztető vonal lett belőle.

## Előre elkészített rajzok

A jelölteket az éles útvonaltervező útja mérte le. A minden kapun átment 171
vonalat Claude nézte át keverve, név nélkül; csak az maradt, amelynek a leírt
neve egyezett a rajz tárgyával. **152 maradt 14 városban, 32-féle alakkal**,
alakhűségük 0,795–0,908. Közülük 146 futás és 6 kerékpárút.

| Város | Rajz | Város | Rajz |
| --- | ---: | --- | ---: |
| Budapest | 33 | Kiskunfélegyháza | 5 |
| Szeged | 19 | Pécs | 3 |
| Torinó | 19 | Székesfehérvár | 3 |
| Kecskemét | 18 | Nyíregyháza | 2 |
| Hódmezővásárhely | 14 | Debrecen | 1 |
| Békéscsaba | 14 | Barcelona | 6 |
| Milánó | 9 | Győr | 6 |

Szolnokon (csak a 8 km-es futás), Pozsonyban, Grazban, Ljubljanában, Zágrábban
(kerékpár nélkül), Berlin és Bécs egy-egy kerületében nem maradt megfelelő rajz.
Ahol nincs rácsos utcahálózat, ott ritka a jó találat.

Korlátok: a bíráló a keresés naplójában látta egyes városok jelöltjeinek
alaknevét, de azt nem, melyik szám melyik. A rajzok felét is a bíráló modell készítette, emberi próbanézők nem voltak. A
gyakori alakok (patkó, homokóra, hattyú) többször is szerepelnek.

Új város készítése: `python scripts/build_street_finds.py search Város`, nagy
városnál `Város@szélesség,hosszúság` egy kerületre; utána `sheets` és `accept`.
Egyszerre legfeljebb két folyamat fusson 6 GB memóriájú gépen.

Az éles beállításokkal helyben mérve a folyamat csúcsa 101 MB volt; a
találatok kérése 0,02 s CPU-időt, egy kész rajz `/generate` útja körülbelül
0,2–0,4 s CPU-időt használt. Ez nem mérés a 0,1 vCPU-s éles gépen.

## Mérés élő kereséssel

Ez a mérés az új rajzok és az azóta módosított keresési beállítások előtt készült.

Egy fejlesztői gép, élő ORS, futás, 10 km, városonként egy futás. Szeged rögzített
OSM-mentésből, Budapest élő letöltésből. Ez kis minta: nem általános sikerarány.

| Eset | Rajz | Alakhűség | Minden kapu | Idő |
| --- | --- | ---: | --- | ---: |
| Szeged, eddigi ajánló | rombusz | 0,853 | igen | 72,2 s |
| Szeged, találat | hattyú | 0,900 | igen | 0,4 s |
| Szeged, találat | láng | 0,877 | igen | 0,3 s |
| Szeged, találat | kalapács | 0,885 | igen | 0,4 s |
| Szeged, találat | patkó | 0,866 | igen | 0,3 s |
| Szeged, találat | esernyő | 0,865 | nem (fordulások) | 53,4 s |
| Budapest, eddigi ajánló | négyzet | 0,784 | nem | 185,1 s |
| Budapest, találat | rakéta | 0,834 | nem (hossz) | 53,6 s |
| Budapest, találat | kacsa | 0,846 | igen | 10,9 s |
| Budapest, találat | hattyú | 0,798 | nem | 35,7 s |

A találat ideje a keresés utáni útvonalkészítés. A keresés maga Szegeden 18,6 s,
Budapesten 29,0 s volt. Az utcák átadása előtt ugyanebben a szegedi mérésben a
láng (0,830) és a kalapács (0,807) megbukott, mert az útvonaltervező a ritka
iránypontok között más utcákat választott.

## Korlátok

- **Az éles 256 MB-os példányon élő keresés nincs.** Budapesten a folyamat
  memóriacsúcsa 218 MB volt (76 MB induló értékről), 22 s CPU-idővel. Ott csak az
  előkészített városok érhetők el; máshol a felület a legközelebbit ajánlja.
- A nyilvános Overpass gyakran foglalt. Siker után az utcák hét napig helyben
  maradnak; első keresésnél a hiba továbbra is előfordulhat.
- Vasút, víz és ritka hálózat mellett kevés vagy gyenge a találat.
- A „Strong match” az előnézetre vonatkozik. Szegeden öt ilyenből egy megbukott.

## Közben talált és javított hibák

- A `Hősök tere, Budapest` típusú kezdőcím csendben a városközpontot adta vissza.
- A minta `NOMINATIM_EMAIL=you@example.com` értékre a Nominatim 403-mal
  válaszolt, ezért a beépített listán kívüli helyek nem oldódtak fel. A mintacímet
  a program most üresnek tekinti.
