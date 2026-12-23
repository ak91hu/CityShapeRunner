"""Public pages, pictures and sitemap of the prepared drawings."""

from __future__ import annotations

import io
import json
import re
from html import unescape
from urllib.parse import parse_qs, urlparse
from xml.etree import ElementTree

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from gps_art_wizzard.api import pages
from gps_art_wizzard.api.routes import GenerateRequest
from gps_art_wizzard.main import app
from gps_art_wizzard.tools import geo, ready_finds

client = TestClient(app)


def _finds():
    return [(slug, ready_finds.city(slug), find) for slug in ready_finds.slugs() for find in ready_finds.city(slug)["finds"]]


def test_every_address_in_the_sitemap_opens_and_is_unique():
    sitemap = client.get("/sitemap.xml")
    assert sitemap.headers["content-type"].startswith("application/xml")
    addresses = [node.text.removeprefix("https://paceasso.site") for node in ElementTree.fromstring(sitemap.text).iter() if node.tag.endswith("loc")]
    assert len(addresses) == len(set(addresses)) == 1 + 2 * (1 + len(ready_finds.slugs()) + len(_finds()))
    for address in addresses[1:]:
        answer = client.get(address)
        assert answer.status_code == 200, address
        assert f'<link rel="canonical" href="https://paceasso.site{address}">' in answer.text


def test_a_drawing_page_is_readable_in_both_languages_and_names_its_picture():
    hungarian = client.get("/rajzok/szeged/heart-8-4-km").text
    assert '<html lang="hu">' in hungarian
    assert "<title>Szív: GPS-rajz, Szeged, 8,4 km futás | Paceasso</title>" in hungarian
    assert 'hreflang="en" href="https://paceasso.site/drawings/szeged/heart-8-4-km"' in hungarian
    assert 'property="og:image" content="https://paceasso.site/drawings/szeged/heart-8-4-km.png"' in hungarian
    english = client.get("/drawings/szeged/heart-8-4-km").text
    assert "<title>Heart GPS art in Szeged, 8.4 km run | Paceasso</title>" in english
    # The content security policy blocks inline scripts.
    assert re.findall(r"<script[^>]*>", hungarian + english) == ['<script src="/ready-routes.js" defer>'] * 2


def test_the_english_pages_stay_english_and_keep_crawlers_out_of_the_planner():
    # Every planner link calculates a route from the shared daily quota.
    for address in ("/drawings", "/drawings/szeged", "/drawings/szeged/heart-8-4-km"):
        page = client.get(address).text
        assert 'href="/rajzok' not in page.replace('hreflang="hu" href="https://paceasso.site/rajzok', "")
        assert page.count("/?drawing=") == page.count('rel="nofollow" href="/?drawing=')
    assert 'rel="nofollow" href="/?drawing=heart' in page


def test_the_script_finds_its_hooks_and_the_request_matches_the_drawing():
    page = client.get("/rajzok/szeged/heart-8-4-km").text
    request = json.loads(unescape(re.search(r'data-gpx="([^"]+)"', page)[1]))
    find = pages._find("szeged", "heart-8-4-km")[1]
    assert request["map_placement"] == find["placement"]
    assert request["intent_override"] == {"shape": "heart", "city": "Szeged", "sport": "run", "distance_km": 8.4}
    GenerateRequest.model_validate(request)
    assert json.loads(unescape(re.search(r'data-text="([^"]+)"', page)[1])).keys() == pages._TEXT["en"]["script"].keys()
    city = client.get("/rajzok/szeged").text
    assert 'class="filters" hidden data-count="{count} rajz"' in city
    assert city.count("<li data-km=") == len(ready_finds.city("szeged")["finds"])
    assert "data-more hidden" in city


@pytest.mark.parametrize(("address", "target"), [
    ("/rajzok?q=GYOR", "/rajzok/gyor"), ("/rajzok?q= Szeged ", "/rajzok/szeged"), ("/drawings?q=Milánó", "/drawings/milan"),
])
def test_searching_for_a_place_opens_it(address, target):
    answer = client.get(address, follow_redirects=False)
    assert (answer.status_code, answer.headers["location"]) == (303, target)


@pytest.mark.parametrize("address", ["/rajzok?q=kígyó", "/rajzok?q=snake", "/drawings?q=kigyo"])
def test_searching_for_a_drawing_shows_the_best_of_each_town(address):
    answer = client.get(address)
    assert answer.status_code == 200
    assert 'name="robots" content="noindex"' in answer.text
    shapes = re.findall(r'data-shape="(\w+)"', answer.text)
    assert set(shapes) == {"snake"}
    assert len(shapes) == min(48, ready_finds.shapes()["snake"])


@pytest.mark.parametrize("folder", ["rajzok", "drawings"])
def test_the_list_reaches_every_place_and_each_letter_leads_to_its_group(folder):
    page = client.get(f"/{folder}").text
    groups = page[page.index('class="chips letters"'):]
    assert set(re.findall(rf'href="/{folder}/([\w-]+)"', groups)) == set(ready_finds.slugs())
    letters = re.findall(r'href="#(\w+)"', groups)
    assert letters == sorted(letters) == re.findall(r'<h3 id="(\w+)"', groups)


def test_a_place_links_to_its_nearest_neighbours():
    near = ready_finds.around("budapest", 12)
    assert len(set(near)) == 12 and "budapest" not in near
    centers = {slug: ready_finds.city(slug)["center"] for slug in ("budapest", near[0], near[-1])}
    assert geo.haversine(*centers["budapest"], *centers[near[0]]) <= geo.haversine(*centers["budapest"], *centers[near[-1]]) < 60_000
    page = client.get("/rajzok/budapest").text
    assert re.findall(r'href="/rajzok/([\w-]+)">', page[page.index("A közelben"):])[:12] == near


def test_a_place_with_one_drawing_is_described_in_the_singular():
    slug = next(slug for slug, (_, finds) in ready_finds.slugs().items() if finds == 1)
    hungarian, english = client.get(f"/rajzok/{slug}").text, client.get(f"/drawings/{slug}").text
    assert "Egy " in hungarian and "One drawing" in english
    assert 'class="filters"' not in hungarian and "1 rajz" not in hungarian


@pytest.mark.parametrize("name", ["Somogyapáti", "somogyapati", " SOMOGYAPÁTI "])
def test_a_settlement_without_a_drawing_gets_the_closest_ones(name):
    page = client.get("/rajzok", params={"q": name}).text
    assert "<h1>Somogyapáti: GPS-rajzok a közelben</h1>" in page
    assert 'name="robots" content="noindex"' in page
    away = [float(km.replace(",", ".")) for km in re.findall(r"<span>([\d,]+) km-re innen</span>", page)]
    assert len(away) == 12 and away == sorted(away) and away[0] < 60


def test_every_settlement_is_known_and_similar_names_stay_apart():
    known = json.loads(ready_finds._PLACES.read_text("utf-8"))
    assert len(known) > 3100
    assert all(ready_finds.settlement(name)[0] == name for name in known)
    assert ready_finds.settlement("Kömlő")[1] != ready_finds.settlement("Komló")[1]


def test_an_unknown_search_is_escaped_and_offers_what_is_ready():
    answer = client.get("/rajzok", params={"q": '"><b>zebra'})
    assert answer.status_code == 200
    assert "<b>" not in answer.text
    assert 'class="grid"' in answer.text


def test_the_map_puts_the_line_inside_its_tiles():
    page = client.get("/rajzok/szeged/heart-8-4-km").text
    figure = page[page.index('<div class="map">'):page.index("</figure>")]
    assert 4 <= figure.count("https://tile.openstreetmap.org/") <= 16
    numbers = [float(value) for path in re.findall(r' d="M([^"]+)"', figure) for value in path.split()]
    assert 0 <= min(numbers) and max(numbers) <= 640


def test_the_picture_shows_the_route():
    answer = client.get("/drawings/szeged/heart-8-4-km.png")
    assert answer.headers["content-type"] == "image/png"
    image = Image.open(io.BytesIO(answer.content)).convert("RGB")
    assert image.size == (1200, 630)
    green = sum(count for count, (red, blue_green, _) in image.getcolors(1 << 16) if red < 80 and blue_green > 80)
    assert 0.02 < green / (1200 * 630) < 0.3
    assert client.get("/drawings/szeged/missing.png").status_code == 404


@pytest.mark.parametrize("address", ["/drawings/nowhere", "/rajzok/nowhere/heart", "/drawings/szeged/missing", "/drawings/<b>"])
def test_removed_pages_offer_what_is_ready_and_leave_the_index(address):
    answer = client.get(address)
    assert answer.status_code == 404
    assert 'name="robots" content="noindex"' in answer.text
    assert 'class="grid"' in answer.text
    assert "<b>" not in answer.text


def test_the_planner_link_restores_every_street_guide():
    for _, data, find in _finds():
        values = {key: value[0] for key, value in parse_qs(urlparse(pages.planner_link(find, data["city"])).query).items()}
        assert re.fullmatch(r"(-?[0-9a-z]+\.-?[0-9a-z]+)(_-?[0-9a-z]+\.-?[0-9a-z]+){2,49}", values["streets"])
        position, guides = [0, 0], []
        for step in values["streets"].split("_"):
            position = [now + int(change, 36) for now, change in zip(position, step.split("."), strict=True)]
            guides.append([value / 1e5 for value in position])
        assert guides == find["placement"]["street_guides"]
        assert (values["drawing"], values["place"], values["sport"]) == (find["shape"], data["city"], find["sport"])
        assert 4 <= float(values["km"]) <= 25


def test_every_drawing_has_a_hungarian_name():
    assert {find["shape"] for _, _, find in _finds()} <= ready_finds.HUNGARIAN_LABELS.keys()


def test_the_planner_receives_the_page_of_each_ready_drawing():
    for find in client.get("/street-finds").json()["featured"]:
        assert client.get(find["page"]).status_code == 200
