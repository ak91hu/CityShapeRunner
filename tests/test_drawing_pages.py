"""Public pages, pictures and sitemap of the prepared drawings."""

from __future__ import annotations

import io
import re
from urllib.parse import parse_qs, urlparse
from xml.etree import ElementTree

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from gps_art_wizzard.api import pages
from gps_art_wizzard.main import app
from gps_art_wizzard.tools import ready_finds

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
    hungarian = client.get("/rajzok/szeged/heart-8-5-km").text
    assert '<html lang="hu">' in hungarian
    assert "<title>Szív: GPS-rajz, Szeged, 8,5 km futás | Paceasso</title>" in hungarian
    assert 'hreflang="en" href="https://paceasso.site/drawings/szeged/heart-8-5-km"' in hungarian
    assert 'property="og:image" content="https://paceasso.site/drawings/szeged/heart-8-5-km.png"' in hungarian
    english = client.get("/drawings/szeged/heart-8-5-km").text
    assert "<title>Heart GPS art in Szeged, 8.5 km run | Paceasso</title>" in english
    # The content security policy blocks inline scripts.
    assert "<script" not in hungarian + english


def test_the_picture_shows_the_route():
    answer = client.get("/drawings/szeged/heart-8-5-km.png")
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
    assert {find["shape"] for _, _, find in _finds()} <= pages.HUNGARIAN_LABELS.keys()


def test_the_planner_receives_the_page_of_each_ready_drawing():
    for find in client.get("/street-finds").json()["featured"]:
        assert client.get(find["page"]).status_code == 200
