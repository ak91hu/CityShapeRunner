# City-aware shape recommendations

## What “recommended” means

A recommendation is a shortlist for measurement, not a claim that a shape is
guaranteed to work throughout a city. The application scores every one of its
249 route templates and builds a shortlist of up to three continuous,
geometrically diverse candidates for the existing placement/routing pipeline.
The search seed chooses a primary among candidates within 0.03 of the strongest
prior, while retaining that strongest prior in the shortlist. Different seeds
can vary the proposal without weakening the routing or quality gates. The best
candidate actually measured on the activity-specific street graph wins;
already-measured alternatives are compared even when the primary passes.

This ordering follows five research findings:

1. Street orientation order, connectedness, dead ends, segment length, and
   circuity vary materially between cities ([Boeing, 2019](https://doi.org/10.1007/s41109-019-0189-1)).
2. Walkable and drivable networks in the same place can have different
   circuity, so activity cannot be treated as a label applied after route
   selection ([Boeing, 2017](https://arxiv.org/abs/1708.00836)).
3. Standard shortest-path routing can erase shape detail or introduce severe
   detours around rivers, lakes, parks, and off-road control points
   ([Waschk and Krüger, 2019](https://doi.org/10.1007/s41095-019-0146-z)).
4. Strong GPS-art systems search placement, rotation, and scale, then compare
   multiple routed candidates rather than trusting one initial match
   ([Powałka, 2023](https://repository.tudelft.nl/record/uuid%3A11e9b0c2-5d67-475a-8653-71c7afe03dad)).
5. Turning relations and segment-length proportions help distinguish a
   recognisable road graphic from a stretched lookalike
   ([Li and Fu, 2026](https://doi.org/10.3390/ijgi15030098)).

The implementation therefore combines city context with shape geometry. The
45 Balaton municipalities have explicit numeric priors for grid order,
connectivity, barrier risk, and terrain risk; this avoids relying on English
keyword parsing for fine distinctions between shore settlements. Other cities
derive the same normalized traits from their curated contexts. The ranker
measures path continuity, normalized length, significant turns, accumulated
turning, dominant street-axis compatibility, aspect ratio, complexity, and a
routeability prior. City context contributes grid order, likely connectivity,
water/infrastructure barriers, terrain/irregularity, and radial structure.
Requested distance limits the amount of detail: a longer route can preserve
more corners without forcing impractically short street segments. Cycling has
its own capacity adjustment instead of reusing the running result.

The catalog also contains 16 researched Hungary-friendly motifs. Their example
cities are discovery shortcuts, not hard-coded ranking bonuses: the same 249-way
geometry score and live routing checks apply. See
[Hungary-friendly GPS-art shapes](../reference/hungarian-shape-catalog.md) for the cultural
sources, city pairings, distance guidance, and duplicate audit.

Repeated planning passes for the same normalized city, context, activity, and
distance reuse a bounded 512-entry ranking cache. Callers receive fresh lists,
so one request cannot mutate another request's cached result. Invalid or
non-finite recommendation inputs fall back to the conservative running/default
distance profile instead of contaminating the cache.

## City coverage and useful starting families

The picker combines 50 Hungarian cities, 136 other European cities, and the
complete 45-municipality Balaton shore set. Siófok occurs in two coverage sets,
producing 230 unique options. The first table summarises the original curated
profiles. The additional 106 European cities use explicit grid, radial, river,
canal, coast, lake, hill, or mountain profile tags with compact urban search
boxes. These groups describe the starting prior before live placement and
routing; the measured street result remains authoritative.

| Street context | Cities | Shapes commonly worth measuring first |
|---|---|---|
| Water-constrained | Budapest, Szigetszentmiklós, Siófok, Dunaharaszti, Amsterdam, Copenhagen, Stockholm, Helsinki, Lisbon, Zurich | Short/medium: cat, square, hexagon, diamond. Longer: mushroom, speech bubble, cross. Compact continuous outlines reduce forced barrier crossings. |
| Radial or mixed grid | Debrecen, Szeged, Kecskemét, Sopron, Hajdúböszörmény, Kiskunfélegyháza, Madrid, Brussels, Bucharest, Munich, Milan | Short/medium: fox, hexagon, octagon, flower. Longer: flower, speech bubble, crown, cross. Balanced or multi-directional outlines can use radial avenues and ring streets. |
| Dense ordered grid | Nyíregyháza, Tatabánya, Cegléd, Tata, Athens, Riga | Short/medium: square, cat, hourglass, diamond. Longer: crown, cross, shark, apple, speech bubble. Ordered bearings and higher connectivity support more landmarks. |
| Grid-accessible mixed fabric | Miskolc, Pécs, Győr, Székesfehérvár, Szombathely, Érd, Szolnok, Kaposvár, Veszprém, Zalaegerszeg, Békéscsaba, Eger, Dunakeszi, Nagykanizsa, Hódmezővásárhely, Dunaújváros, Gödöllő, Baja, Salgótarján, Budaörs, Pápa, Gyöngyös, Ajka, Jászberény, Orosháza, Szentes, Gyál, Hajdúszoboszló, Paris, Berlin, Rome, Barcelona, Vienna, Prague, Oslo, Warsaw, Kraków, Ljubljana, Zagreb, Sofia, Dublin, Tallinn | Short/medium: square, cat, hourglass, diamond. Longer: crown, cross, speech bubble, shark. Terrain, historic cores, or barriers reduce the score even where a usable grid exists. |
| Organic or weakly ordered | Vác, Mosonmagyaróvár, Esztergom, Szentendre, Gyula, Kiskunhalas, London, Bratislava | Short/medium: cat, fox, square, shield. Longer: mushroom, leaf, shield. Lower directional order favors continuous silhouettes with few fragile corners. |
| Strong hill/irregularity constraint | Ózd, Szekszárd, Porto | Short/medium: arrow, cat, square, shield. Longer: mushroom, fox, shield. Detail is capped aggressively because winding or sparse connections can deform notches and narrow limbs. |

### Lake Balaton placement contexts

| Street context | Municipalities | Shapes commonly worth measuring first |
|---|---|---|
| Larger connected shore grids | Balatonboglár, Balatonfüred, Balatonlelle, Keszthely, Siófok | Short/medium: square, diamond, cat, hexagon. Longer: crown, cross, shark, speech bubble. These places have enough connected streets for moderate detail, but the lake and rail corridor still penalise tall or barrier-crossing placements. |
| Flat south-shore corridor | Balatonberény, Balatonfenyves, Balatonföldvár, Balatonkeresztúr, Balatonmáriafürdő, Balatonőszöd, Balatonszabadi, Balatonszárszó, Balatonszemes, Balatonvilágos, Szántód, Zamárdi | Short/medium: arrow, square, diamond, shield. Longer: fox, mushroom, speech bubble. East-west silhouettes fit the narrow strip between the lake, railway, Route 7, and M7 better than tall intricate outlines. |
| Western basin, hills, or wetlands | Balatonederics, Balatonszentgyörgy, Fonyód, Gyenesdiás, Szigliget, Vonyarcvashegy | Short/medium: cat, arrow, heart, shield. Longer: fox, mushroom, leaf. Water, marshes, volcanic hills, or sloping streets make compact continuous shapes safer. |
| Hilly north and east shore | Alsóörs, Aszófő, Ábrahámhegy, Badacsonytomaj, Badacsonytördemic, Balatonakali, Balatonakarattya, Balatonalmádi, Balatonfűzfő, Balatongyörök, Balatonkenese, Balatonrendes, Balatonszepezd, Balatonudvari, Csopak, Kővágóörs, Örvényes, Paloznak, Révfülöp, Zánka | Short/medium: arrow, cat, heart, shield. Longer: fox, mushroom, shield. Sparse, winding streets between the lake, railway, Route 71, and hills cap useful detail. |
| Strong peninsula or protected-land constraint | Tihany | Short/medium: heart, cat, arrow, shield. Longer shapes remain low-detail. Water on several sides, the Inner Lake, protected land, and sparse winding streets require very compact placement. |
| Inland northeast core | Balatonfőkajár | Short/medium: square, diamond, cat, arrow. Longer: fox, shield. It is less water-constrained, but a small sparse core, agricultural gaps, and the M7 still limit complexity. |

These are geometry-based starting families, not fixed assignments. Each of the
45 municipalities has an individual local context; distance and activity then
adjust detail capacity before live placement, snapping, routing, and quality
checks select the result.

These examples are not hard-coded city mascots. For example, Berlin does not
receive a bear merely because of its symbolism: the bear must compete on the
same geometric and routing evidence as every other template. The actual
shortlist also changes with distance and activity.

## Audit of all 249 route templates

The registry audit below is generated from geometry. “Disconnected” shapes
remain available when the user explicitly requests them, but they are not used
as automatic recommendations because joining separate strokes can introduce
unwanted transfer lines.

| Measured family | Templates | Recommendation policy |
|---|---|---|
| Simple smooth | circle, clover, heart, infinity, leaf, moon, triangle | Strong short-route candidates, especially where bearing order is low or radial. |
| Simple orthogonal/outline | diamond, hexagon, light bulb, lips, magnifying glass, pencil, shield, speech bubble, square, watermelon slice | Strong short-route candidates on ordered grids; compact shapes also survive moderate barriers. |
| Simple open | spiral, wave | Useful only when an open route and corridor-like placement fit the request. |
| Moderate open/orthogonal | axe, battery, broom, chair, champagne flute, cleaver, flag, kite, lightning, lipstick, plunger, popsicle, rock hand, stairs, stiletto boot, toilet, top hat, trousers | Useful on constrained or elongated street fabrics with an ordered axis. |
| Moderate continuous outline | anvil, arrow, balloon, banana, baseball cap, bird, bow tie, boxer shorts, carnival mask, cat face, christmas stocking, coat hanger, cocktail glass, crown, dress, drum, eiffel tower, flower, fox, helmet, high heel, hourglass, location pin, mitten, mushroom, necktie, octagon, owl, paper plane, pizza slice, pomegranate, puzzle cube, rocket, smoking pipe, sneaker, spade suit, star, sun hat, teardrop, tent, thong, unicorn head, urinal, vase | Main medium-distance pool. Ranking depends heavily on grid/radial order, terrain, barriers, and activity. |
| Detailed orthogonal | bathtub, beer mug, bus, cactus, camera, candle, castle, chess rook, computer, cross, dog, factory, folk gate, fork, giraffe, hammer, handbag, ladder, lighthouse, lock, perfume bottle, plug, robot, rolling pin, sanitary pad, scissors, ship, shovel, space invader, submarine, suspension bridge, sword, table, table lamp, train, trident, truck | Reserved for longer routes with ordered, connected streets. |
| Detailed continuous outline | 125 one-path templates, including ant, butterfly, cauldron, cherries, chimney cake, corset, dachshund, elephant, flamingo, grape cluster, grey cattle, horseshoe, kangaroo, moustache, octopus, penis, rubber duck, skull, snake, stag, stethoscope, swan, thermal bath, tractor, vaginal opening, volcano, water tower, wheat, windmill, wine glass | Considered for long routes when city detail capacity is high; otherwise the overshoot penalty keeps them out of the expensive shortlist. |
| Disconnected | dolphin, dragon, helix, horse, mug, sun | Analysed but excluded from automatic top-three selection. Still usable as an explicit user choice with normal routing and review gates. |

Penis and vaginal opening sit in the detailed continuous family, but automatic suggestions skip them. Naming either one still uses the normal street router and quality gates.

## Runtime decision sequence

1. Analyse the complete 249-template registry; cached immutable geometry
   profiles make later requests inexpensive.
2. Derive continuous city traits from the curated local geography profile.
3. Cap supported detail using activity and distance.
4. Rank every shape, penalising disconnected strokes and detail beyond what
   the request can plausibly preserve.
5. Select up to three high-scoring candidates from different geometry
   families.
6. Run the normal transform search, activity-specific routing, and independent
   quality gates. Accept the primary early only if it already passes; otherwise
   measure the alternatives and keep the best verified result.

The result screen exposes the selected shape and a short reason. It does not
describe the output as scientifically optimal: current city traits are curated
priors rather than measured neighbourhood-scale graph statistics, and final
safety/access still requires map review and local judgement.
