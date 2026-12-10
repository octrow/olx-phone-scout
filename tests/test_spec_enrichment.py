"""Spec enrichment: scraper wiring, batch enrichment and display scoring."""

import asyncio

import pytest

from src.enrichment import spec_enrichment
from src.enrichment.spec_enrichment import SpecEnricher

CANNED = {"display_type": "AMOLED", "refresh_rate": 120}


class FakeScraper:
    def __init__(self, result=None):
        self.calls = []
        self.result = CANNED if result is None else result

    async def scrape_phone_specs(self, brand, model):
        self.calls.append((brand, model))
        return self.result


@pytest.fixture
def enricher(tmp_path):
    return SpecEnricher(cache_db=str(tmp_path / "specs.db"))


@pytest.fixture
def fake_enricher(enricher):
    enricher.scraper = FakeScraper()
    return enricher


def test_init_without_scraper_when_construction_fails(monkeypatch):
    def broken(cache_db=None):
        raise RuntimeError("no browser")

    monkeypatch.setattr(spec_enrichment, "KimovilScraper", broken)

    assert SpecEnricher().scraper is None


@pytest.mark.parametrize(
    "title",
    ["чехол для телефона", "Samsung Galaxy", "Nokia 3310"],
)
def test_enrich_phone_without_brand_or_model_sets_none(fake_enricher, title):
    result = asyncio.run(fake_enricher.enrich_phone({"title": title}))

    assert result["kimovil_specs"] is None
    assert fake_enricher.scraper.calls == []


def test_enrich_phone_without_title_sets_none(fake_enricher):
    result = asyncio.run(fake_enricher.enrich_phone({"price": 1}))

    assert result["kimovil_specs"] is None
    assert fake_enricher.scraper.calls == []


def test_enrich_phone_without_scraper_sets_none(enricher):
    enricher.scraper = None

    result = asyncio.run(enricher.enrich_phone({"title": "Samsung S23 Ultra"}))

    assert result["kimovil_specs"] is None


def test_enrich_phone_uses_scraper_specs(fake_enricher):
    phone = {"title": "Samsung S23 Ultra 256GB", "price": 180000}

    result = asyncio.run(fake_enricher.enrich_phone(phone))

    assert result is phone
    assert result["kimovil_specs"] is CANNED
    assert result["price"] == 180000
    assert fake_enricher.scraper.calls == [("Samsung", "Galaxy S23 Ultra")]


def test_enrich_phone_ignores_exchange_wish(fake_enricher):
    asyncio.run(fake_enricher.enrich_phone({"title": "Samsung S23 Ultra обмен на S21"}))

    assert fake_enricher.scraper.calls == [("Samsung", "Galaxy S23 Ultra")]


def test_enrich_phones_batch_keeps_order_and_length(fake_enricher):
    phones = [
        {"title": "Samsung S23 Ultra"},
        {"title": "чехол для телефона"},
        {"title": "Google Pixel 7a 128GB"},
    ]

    result = asyncio.run(fake_enricher.enrich_phones_batch(phones))

    assert [p["title"] for p in result] == [p["title"] for p in phones]
    assert result[0]["kimovil_specs"] is CANNED
    assert result[1]["kimovil_specs"] is None
    assert result[2]["kimovil_specs"] is CANNED
    assert sorted(fake_enricher.scraper.calls) == [
        ("Google", "Pixel 7a"),
        ("Samsung", "Galaxy S23 Ultra"),
    ]


def test_enrich_phones_batch_empty(fake_enricher):
    assert asyncio.run(fake_enricher.enrich_phones_batch([])) == []


def test_enrich_phone_list_without_scraper_marks_all_none(enricher):
    enricher.scraper = None
    phones = [{"title": "Samsung S23 Ultra"}, {"title": "Xiaomi 13 Pro"}]

    result = asyncio.run(enricher.enrich_phone_list(phones))

    assert result is phones
    assert all(p["kimovil_specs"] is None for p in result)


def test_enrich_phone_list_mixed_results(fake_enricher):
    phones = [{"title": "Samsung S23 Ultra"}, {"title": "чехол для телефона"}]

    result = asyncio.run(fake_enricher.enrich_phone_list(phones))

    assert len(result) == 2
    assert result[0]["kimovil_specs"] is CANNED
    assert result[1]["kimovil_specs"] is None


def test_enrich_phone_list_empty(fake_enricher):
    assert asyncio.run(fake_enricher.enrich_phone_list([])) == []


@pytest.mark.parametrize("specs", [None, {}])
def test_display_score_empty_specs(enricher, specs):
    assert enricher.get_display_score_from_specs(specs) == (0, [])


@pytest.mark.parametrize(
    ("display_type", "score", "labels"),
    [
        ("Dynamic AMOLED 2X", 12, ["📱 AMOLED display"]),
        ("OLED", 11, ["📱 OLED display"]),
        ("ips lcd", 5, ["📱 IPS LCD display"]),
        ("TFT", 0, []),
        ("", 0, []),
    ],
)
def test_display_score_by_type(enricher, display_type, score, labels):
    specs = {"display_type": display_type}

    assert enricher.get_display_score_from_specs(specs) == (score, labels)


@pytest.mark.parametrize(
    ("refresh_rate", "score", "labels"),
    [
        (165, 8, ["⚡ 165Hz refresh"]),
        (144, 7, ["⚡ 144Hz refresh"]),
        (120, 6, ["⚡ 120Hz refresh"]),
        (90, 3, ["⚡ 90Hz refresh"]),
        (60, 0, []),
        (0, 0, []),
        (None, 0, []),
    ],
)
def test_display_score_by_refresh_rate(enricher, refresh_rate, score, labels):
    specs = {"refresh_rate": refresh_rate}

    assert enricher.get_display_score_from_specs(specs) == (score, labels)


def test_display_score_combines_type_and_refresh_rate(enricher):
    specs = {"display_type": "AMOLED", "refresh_rate": 120}

    assert enricher.get_display_score_from_specs(specs) == (
        18,
        ["📱 AMOLED display", "⚡ 120Hz refresh"],
    )
