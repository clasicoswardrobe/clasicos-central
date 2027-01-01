"""Product descriptions as formatted text (docs/rich-descriptions-design.md, H-1 to H-8): what is kept, what is
removed, and that every way in (form, API, Shopify import, existing rows) is cleaned."""

import importlib

import pytest
from sqlalchemy import select, update

from app.core import html
from app.db import tx
from app.tables import products
from tests.helpers import category


@pytest.mark.parametrize(
    ("given", "kept"),
    [
        (
            "<p><strong>Bold</strong> <em>italic</em> <u>under</u> <s>gone</s></p>",
            "<p><strong>Bold</strong> <em>italic</em> <u>under</u> <s>gone</s></p>",
        ),
        (
            '<h2>Fabric</h2><ul><li>Cotton</li></ul><ol start="2"><li>Two</li></ol><hr>',
            '<h2>Fabric</h2><ul><li>Cotton</li></ul><ol start="2"><li>Two</li></ol><hr>',
        ),
        (
            '<table><thead><tr><th>Size</th><th colspan="2">Bust</th></tr></thead></table>',
            '<table><thead><tr><th>Size</th><th colspan="2">Bust</th></tr></thead></table>',
        ),
        (
            '<p style="text-align:center;color:#c00;position:fixed;background-image:url(x)">c</p>',
            '<p style="text-align:center;color:#c00">c</p>',
        ),
        (
            '<a href="https://clasicos.in" target="_blank" onclick="x()">site</a>',
            '<a href="https://clasicos.in" rel="noopener noreferrer">site</a>',
        ),
    ],
)
def test_allowed_formatting_is_kept(given, kept):
    assert html.clean(given) == kept


@pytest.mark.parametrize(
    "given",
    [
        "<script>alert(1)</script>",
        "<iframe src='https://example.com'></iframe>",
        "<form action='/x'><input name='p'></form>",
        "<img src='https://cdn.shopify.com/a.jpg'>",  # no pictures (H-3)
        "<style>body{display:none}</style>",
        "<object data='x'></object><embed src='x'>",
    ],
)
def test_unsafe_html_and_pictures_are_removed(given):
    assert html.clean(given) is None


def test_unsafe_links_and_handlers_are_removed():
    out = html.clean('<p onmouseover="x()">a <a href="javascript:alert(1)">b</a> <a href="/rel">c</a></p>')
    assert "onmouseover" not in out and "javascript" not in out and "href" not in out
    assert html.clean('<a href="mailto:hello@clasicos.in">mail</a>') == (
        '<a href="mailto:hello@clasicos.in" rel="noopener noreferrer">mail</a>'
    )


def test_plain_text_becomes_paragraphs_with_its_line_breaks():
    assert html.clean("Soft cotton\nGentle wash\n\nMade in Kerala & <loved>") == (
        "<p>Soft cotton<br>Gentle wash</p><p>Made in Kerala &amp; &lt;loved&gt;</p>"
    )
    assert html.clean("  \n ") is None and html.clean(None) is None and html.clean("<p> </p>") is None


def _product(owner, description):
    r = owner.post(
        "/products", {"category_id": category(owner)["id"], "name": "Lace frock", "description": description}
    )
    assert r.status_code == 201, r.text
    return r.json()


def test_the_product_form_and_api_save_cleaned_html(owner, staff):
    p = _product(owner, '<p>Soft <b>cotton</b><script>alert(1)</script><img src="x" onerror="alert(1)"></p>')
    assert p["description"] == "<p>Soft <b>cotton</b></p>"
    r = owner.patch(f"/products/{p['id']}", {"description": "<table><tr><td>S</td><td>34</td></tr></table>"})
    assert r.status_code == 200 and r.json()["description"] == (
        "<table><tbody><tr><td>S</td><td>34</td></tr></tbody></table>"
    )
    assert staff.get(f"/products/{p['id']}").json()["description"].startswith("<table>")  # staff see it as before
    r = owner.patch(f"/products/{p['id']}", {"description": "<script>x</script>"})
    assert r.status_code == 200 and r.json()["description"] is None


def test_existing_descriptions_are_cleaned_by_the_migration(owner, monkeypatch):
    plain = _product(owner, None)
    risky = _product(owner, None)
    mig = importlib.import_module("migrations.versions.0011_clean_descriptions")
    with tx() as conn:  # as saved before this change, straight into the table
        conn.execute(
            update(products).where(products.c.id == plain["id"]).values(description="Soft cotton\nGentle wash")
        )
        conn.execute(
            update(products)
            .where(products.c.id == risky["id"])
            .values(description='<p>Hi</p><img src=x onerror="alert(1)">')
        )
        monkeypatch.setattr(mig, "op", type("Op", (), {"get_bind": staticmethod(lambda: conn)}))
        mig.upgrade()
        got = {str(k): x for k, x in conn.execute(select(products.c.id, products.c.description)).all()}
    assert got[plain["id"]] == "<p>Soft cotton<br>Gentle wash</p>"
    assert got[risky["id"]] == "<p>Hi</p>"


def test_the_product_export_carries_the_description_as_html(owner):
    """H-6: the export file has the formatted description as its HTML code, commas and line breaks quoted."""
    import csv
    import io

    cat = category(owner)
    html_in = "<p><strong>Soft</strong>, light</p><table><tbody><tr><td>M</td></tr></tbody></table>"
    p = owner.post("/products", {"category_id": cat["id"], "name": "Export rich", "description": html_in}).json()
    r = owner.get("/exports/products", params={"ids": [p["id"]]})
    header, row = list(csv.reader(io.StringIO(r.text)))
    assert header[-1] == "Description (HTML)"
    assert row[-1] == p["description"] and "<strong>Soft</strong>, light" in row[-1]
