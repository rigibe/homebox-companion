"""Amazon import mapping and network boundary regressions."""

import io

import pytest
from fastapi import HTTPException
from PIL import Image

from homebox_companion.core.exceptions import LLMServiceError
from server.api.amazon import image_path, listing_fields, normalize_image, parse_listing_link, summarize_listing

ASIN = "B0HCNR4BXS"
SOURCE = f"https://www.amazon.it/dp/{ASIN}"


@pytest.mark.parametrize(
    ("link", "country", "host"),
    [
        (f"amazon.it/dp/{ASIN}", "IT", "amazon.it"),
        (f"https://www.amazon.de/Product/dp/{ASIN.lower()}/ref=test?tag=example", "DE", "amazon.de"),
        (f"https://amazon.co.uk/gp/product/{ASIN}", "GB", "amazon.co.uk"),
        (f"https://m.amazon.com/gp/aw/d/{ASIN}", "US", "amazon.com"),
    ],
)
def test_direct_links(link, country, host):
    assert parse_listing_link(link, {country}) == (country, ASIN, f"https://www.{host}/dp/{ASIN}")


@pytest.mark.parametrize(
    "link",
    [
        f"https://amazon.it.example/dp/{ASIN}",
        f"https://example.test@amazon.it/dp/{ASIN}",
        f"https://www.amazon.it:443/dp/{ASIN}",
        f"https://localhost/dp/{ASIN}",
        f"https://amazon.it/s?url=/dp/{ASIN}",
        f"https://amazon.it/dp/{ASIN}XYZ",
        f"https://www.amazon.de/dp/{ASIN}",
        "https://amzn.to/share",
    ],
)
def test_unsupported_links(link):
    with pytest.raises(HTTPException) as exc:
        parse_listing_link(link, {"IT"})
    assert exc.value.status_code == 400


def test_partial_listing_mapping():
    item = listing_fields(
        {
            "brand": {"name": "Marca: Example"},
            "details": {"numero_modello_articolo": "M1"},
            "bullets": ["First", "Second"],
            "images": [
                {"link": "http://m.media-amazon.com/images/I/not-https.jpg"},
                {"link": "https://m.media-amazon.com/images/I/photo.jpg"},
                {"link": "https://m.media-amazon.com/images/I/photo.jpg"},
            ],
            "price": 12,
        },
        ASIN,
        SOURCE,
        30,
    )
    assert item.model_dump() == {
        "name": "",
        "description": "• First\n• Second",
        "manufacturer": "Example",
        "model_number": "M1",
        "notes": SOURCE,
        "images": ["/images/I/photo.jpg"],
        "shortened": False,
    }


def test_description_takes_precedence_and_is_bounded():
    item = listing_fields({"title": "Present", "description": "a" * 1001, "bullets": ["ignored"]}, ASIN, SOURCE, 30)
    assert item.description == "a" * 1000
    assert item.shortened


@pytest.mark.asyncio
async def test_summary_uses_full_listing_and_configured_preferences(monkeypatch):
    from homebox_companion.core.field_preferences import FieldPreferences

    async def completion(messages, **kwargs):
        assert "Italian" in messages[0]["content"]
        assert "Concise specifications" in messages[0]["content"]
        assert "late detail" in messages[1]["content"]
        assert "bullet detail" in messages[1]["content"]
        return {"name": "", "description": "Riassunto del prodotto"}

    monkeypatch.setattr("server.api.amazon.json_completion", completion)
    monkeypatch.setattr(
        "server.api.amazon.load_field_preferences",
        lambda: FieldPreferences(output_language="Italian", description="Concise specifications"),
    )
    assert await summarize_listing({"description": "a" * 1200 + "late detail", "bullets": ["bullet detail"]}) == (
        "",
        "Riassunto del prodotto",
    )


@pytest.mark.asyncio
async def test_summary_skips_empty_and_rejects_empty_response(monkeypatch):
    async def completion(*args, **kwargs):
        return {"name": " ", "description": " "}

    monkeypatch.setattr("server.api.amazon.json_completion", completion)
    assert await summarize_listing({}) == ("", "")
    with pytest.raises(LLMServiceError):
        await summarize_listing({"description": "Product details"})
    with pytest.raises(LLMServiceError):
        await summarize_listing({"title": "Product"})


@pytest.mark.asyncio
async def test_lookup_translates_listing_title_and_description(monkeypatch):
    from types import SimpleNamespace

    from starlette.requests import Request

    from homebox_companion.core.field_preferences import FieldPreferences
    from server.api.amazon import ListingLink, lookup

    class Response:
        status_code = 200
        headers = {}

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        def raise_for_status(self):
            pass

        async def aiter_raw(self, **kwargs):
            yield b'{"title":"Endoskopkamera","description":"Kamera"}'

    class Client:
        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        def stream(self, *args, **kwargs):
            return Response()

    async def completion(messages, **kwargs):
        return {"name": "Telecamera endoscopica", "description": "Telecamera"}

    monkeypatch.setattr("server.api.amazon.httpx.AsyncClient", Client)
    monkeypatch.setattr("server.api.amazon.amazon_enabled", lambda settings: True)
    monkeypatch.setattr("server.api.amazon.json_completion", completion)
    monkeypatch.setattr("server.api.amazon.load_field_preferences", lambda: FieldPreferences(output_language="Italian"))
    settings = SimpleNamespace(amazon_marketplaces="IT", amazon_scraper_url="http://scraper", capture_max_images=30)
    request = Request({"type": "http", "app": SimpleNamespace(state=SimpleNamespace(settings=settings))})
    listing = await lookup(ListingLink(url=SOURCE), request)
    assert listing.name == "Telecamera endoscopica"
    assert listing.description == "Telecamera"


@pytest.mark.parametrize("data", [{}, {"asin": "B000000001", "title": "Different listing"}])
def test_unusable_listing(data):
    with pytest.raises(HTTPException) as exc:
        listing_fields(data, ASIN, SOURCE, 30)
    assert exc.value.status_code == 422


@pytest.mark.parametrize(
    "url",
    [
        "https://m.media-amazon.com.example/images/I/photo.jpg",
        "https://m.media-amazon.com/images/I/../../other.jpg",
        "https://m.media-amazon.com/images/I/photo.jpg?forward=elsewhere",
    ],
)
def test_only_canonical_cdn_image_paths(url):
    assert image_path(url) is None


def test_catalog_response_is_a_reencoded_image():
    source = io.BytesIO()
    Image.new("RGB", (10, 10)).save(source, "PNG")
    with Image.open(io.BytesIO(normalize_image(source.getvalue()))) as image:
        assert image.format == "JPEG"
        assert image.size == (10, 10)
