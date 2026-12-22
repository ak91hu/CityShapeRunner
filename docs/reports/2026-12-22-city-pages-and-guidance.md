# Városoldalak és vezetés futás közben — 2026-12-22

## Miért ez a kettő

- **A kész rajzokat a kereső nem láthatta.** A 152 rajz csak a tervező
  JavaScript-felületén jelent meg, a `sitemap.xml` egyetlen címet tartalmazott,
  és a megosztott linkhez nem tartozott kép. A
  [CityHeart budapesti oldala](https://cityheart.run/run/budapest/) három kész
  szívet kínál, a GPX ára 9,90 EUR; más magyar városra nem mutat linket.
- **Futás közben az app nem segített.** Óra nélkül a rajz sok fordulóját nehéz
  követni. A [TrailGlyph](https://trail-glyph.glamdring.work/) „live map
  guidance” funkciót hirdet, részletek nélkül. Egy
  [kerékpáros útmutató](https://ctyeh.com/articles/1231?lang=en) 5–15 m-es
  telefonos GPS-pontosságot és gyorsan merülő akkumulátort említ.

Ez néhány oldal átnézése, nem piackutatás. Azt, hogy a változások hoznak-e
látogatót, csak a későbbi keresési adatok mutatják meg.

## Városoldalak

`/drawings` és `/rajzok`: összesítő, 14 város és 152 rajz oldala, két nyelven,
összesen 334 cím. JavaScript nélkül olvashatók, saját címmel, leírással,
nyelvi párral és képpel. A gomb a tervezőt nyitja meg ugyanazzal a rajzzal; az
útvonal ott készül el és megy át újra az ellenőrzéseken. A tervező felülete
továbbra is angol, ezt a magyar oldal jelzi.

## Vezetés a telefonon

A „Follow on this phone” a letölthető útvonalaknál jelenik meg, ugyanazzal a
feltétellel, mint a GPX. Kiírja és kimondja a következő fordulót, jelzi a
letérést és a visszautat, ébren tartja a képernyőt, és bezárt lap után egy
napig folytatható. A helyzet nem jut el a Paceasso kiszolgálójához; a térképet
az OpenFreeMap adja.

A 152 kész rajzot szimulált GPS-zajjal végigjárva (időben összefüggő hiba,
tengelyenként megadott szórással):

| Szórás | Célba ért | Téves letérésjelzés | 60 m-nél nagyobb eltérés |
| ---: | ---: | ---: | ---: |
| 4 m | 152 / 152 | 0% | 0,02% |
| 8 m | 152 / 152 | 0% | 0,08% |
| 14 m | 141 / 152 | 0,33% | 0,51% |

Az utolsó két oszlop a GPS-pontok aránya. Gyenge jelnél ritkán nagyot is
ugorhat a haladás, ahol a rajz önmagához közel tér vissza.

## Korlátok

- A vezetést szimulált helyzetekkel ellenőriztük, valódi futáson még nem.
- Kikapcsolt képernyővel vagy háttérben a böngésző nem ad megbízható helyzetet.
  Az app nem rögzíti a futást; ahhoz óra vagy másik app kell.
- A hang a telefon angol felolvasóját használja, a forduló utcanevét nem mondja.
- A 15 m-nél rövidebb jobbra-balra váltást nem jelzi külön, csak a térképen
  látszik.
