"""Used-price history, median per model and the below-median factor (spec: olx-market-median)."""

import sqlite3
from datetime import datetime, timedelta

import pytest

from src.analysis import price_history
from src.analysis.analyzer import AndroidAnalyzer
from src.analysis.price_history import PriceHistory
from src.analysis.scoring import get_median_gap_score, parse_storage_gb


def entry(n, price=200000, model="samsung s23 ultra", storage=256, days_ago=0):
    seen = (datetime.now() - timedelta(days=days_ago)).isoformat()
    return (f"link{n}", model, storage, price, seen)


def phone(n, title, price):
    return {
        "title": title,
        "price": price,
        "link": f"link{n}",
        "detected_brand": "samsung",
        "scraped_at": datetime.now().isoformat(),
    }


def rows(history):
    with sqlite3.connect(history.path) as db:
        return db.execute("SELECT link, price FROM listings").fetchall()


@pytest.fixture
def history(tmp_path):
    return PriceHistory(tmp_path / "prices.db")


@pytest.fixture
def analyzer():
    return AndroidAnalyzer(enrich_with_kimovil=False)


@pytest.mark.parametrize(
    ("title", "gb"),
    [
        ("poco f5 12/512", 512),
        ("s23 256gb", 256),
        ("s23 8/256 гб", 256),
        ("s23 ultra 1tb", 1024),
        ("pixel 8 8+128", 128),
        ("s23 12gb ram", None),
        ("s23", None),
        ("poco x3 128/8", 128),
        ("a52 512/16gb", 512),
        ("s21 256/12", 256),
        ("s23 12-512", 512),
        ("s23 512-12", 512),
        ("redmi 9 128г", 128),
        ("redmi 9 8g / 256g", 256),
        ("poco 256 гиг", 256),
        ("a15 128гбббб", 128),
        ("redmi note 12 128", None),
        ("iphone 12 4g 5g", None),
        ("куплен 12/2024, 16.12.2024", None),
        ("цена 128 000 тг, торг", None),
        ("samsung a32/4", None),
        ("тел +7-708-128-16-32", None),
        ("лот 8-64-1234", None),
        ("nokia 6300 г. алматы", None),
        ("2024 года", None),
    ],
)
def test_parse_storage(title, gb):
    assert parse_storage_gb(title) == gb


def test_reseen_link_keeps_one_row_with_latest_price(history):
    history.record([entry(1, price=200000, days_ago=3)], [])
    history.record([entry(1, price=180000)], [])
    assert rows(history) == [("link1", 180000)]
    # an older sighting (re-analysis of an old session) does not overwrite a newer one
    history.record([entry(1, price=250000, days_ago=30)], [])
    assert rows(history) == [("link1", 180000)]


def test_median_uses_model_and_storage_when_enough(history):
    history.record([entry(n, price=300000) for n in range(7)], [])
    history.record([entry(n, price=100000, storage=512) for n in range(10, 20)], [])
    assert history.median("samsung s23 ultra", 256) == (300000, 7)


def test_median_falls_back_to_model(history):
    history.record([entry(n, price=400000, storage=512) for n in range(3)], [])
    history.record([entry(n, price=300000) for n in range(3, 12)], [])
    assert history.median("samsung s23 ultra", 512) == (300000, 12)
    assert history.median("samsung s23 ultra", None) == (300000, 12)


def test_no_median_below_minimum_and_old_entries_ignored(history):
    history.record([entry(n) for n in range(4)], [])
    history.record([entry(9, days_ago=61)], [])
    assert history.median("samsung s23 ultra", 256) is None


@pytest.mark.parametrize(
    ("price", "points"),
    [(200000, 0), (210000, 0), (180000, 5), (150000, 10), (140000, 15), (100000, 0)],
)
def test_median_gap_points(price, points):
    assert get_median_gap_score(price, 200000)[0] == points


def test_fresh_history_yields_medians_and_skips_unrecognized(analyzer):
    phones = [phone(n, "Oppo Reno 7 (обмен на iphone 13)", 100000) for n in range(1)]
    phones += [phone(n, "Samsung S23 Ultra 256GB", 200000) for n in range(1, 6)]
    analyzer._calculate_all_scores(phones)
    assert {p["market_median_samples"] for p in phones} == {5, None}
    assert len(rows(PriceHistory(price_history.db_path()))) == 5


def test_factor_applies_without_launch_price(analyzer):
    assert analyzer.get_market_price_info("tecno pova 5") is None
    analyzer.market_prices = {}
    phones = [phone(n, "Samsung S23 Ultra", 200000) for n in range(6)]
    cheap = phone(9, "Samsung S23 Ultra", 150000)
    analyzer._calculate_all_scores([*phones, cheap])
    assert cheap["market_median"] == 200000
    assert cheap["market_median_samples"] == 7
    assert any("below used median 200,000 KZT (7 listings)" in f for f in cheap["value_factors"])


def test_far_below_median_is_flagged_without_points(analyzer):
    phones = [phone(n, "Samsung S23 Ultra", 300000) for n in range(6)]
    cheap = phone(9, "Samsung S23 Ultra", 140000)
    analyzer._calculate_all_scores([*phones, cheap])
    assert any("used median" in w for w in cheap["warnings"])
    assert not any("% below used median" in f for f in cheap["value_factors"] if "🚩" not in f)


def test_report_shows_median_and_sample_size(analyzer, tmp_path):
    item = phone(1, "Samsung S23 Ultra", 150000)
    item.update(value_score=1, market_median=180000, market_median_samples=14)
    report = tmp_path / "report.txt"
    with report.open("w", encoding="utf-8") as f:
        analyzer._write_phone_entry(f, item, 1)
    assert "180,000 KZT from 14 listings" in report.read_text(encoding="utf-8")


def test_unusable_store_does_not_stop_scoring(analyzer, tmp_path, monkeypatch):
    broken = tmp_path / "broken.db"
    broken.write_bytes(b"not a database" * 100)
    monkeypatch.setattr(price_history, "db_path", lambda: broken)
    item = phone(1, "Samsung S23 Ultra", 150000)
    analyzer._calculate_all_scores([item])
    assert item["value_score"] > 0
    assert item["market_median"] is None


def test_value_score_adds_median_points(analyzer, history):
    history.record([entry(n) for n in range(6)], [])
    item = phone(9, "Samsung S23 Ultra", 150000)
    base = analyzer.calculate_value_score(dict(item))["value_score"]
    analyzer.price_history = history
    assert analyzer.calculate_value_score(dict(item))["value_score"] == base + 10


def test_value_score_adds_nothing_far_below_median(analyzer, history):
    history.record([entry(n, price=300000) for n in range(6)], [])
    item = phone(9, "Samsung S23 Ultra", 140000)
    base = analyzer.calculate_value_score(dict(item))["value_score"]
    analyzer.price_history = history
    assert analyzer.calculate_value_score(dict(item))["value_score"] == base


@pytest.mark.parametrize("extra", [{"is_business": True}, {"status": "Новый"}])
def test_shop_and_new_are_compared_but_never_counted(analyzer, extra):
    phones = [phone(n, "Samsung S23 Ultra", 200000) for n in range(6)]
    item = phone(9, "Samsung S23 Ultra", 150000)
    analyzer._calculate_all_scores([*phones, item])
    assert item["market_median_samples"] == 7
    # the same link turns out to be a shop / new on a later run: it stops counting
    item.update(extra)
    analyzer._calculate_all_scores([*phones, item])
    assert item["market_median_samples"] == 6
    assert item["market_median"] == 200000


@pytest.mark.parametrize(
    ("title", "brand", "counted"),
    [
        ("Samsung Galaxy Note 20", "samsung", False),  # read as redmi note 20
        ("Redmi 13 S 8/256", "redmi", False),  # read as samsung s8
        ("Realme Note 50", "realme", False),
        ("Xiaomi Redmi Note 12", "xiaomi", True),
        ("Xiaomi Poco X5", "xiaomi", True),
        ("Redmi Note 11pro", "iphone", True),  # brand detector's mistake, title says redmi
        ("Google Pixel 7", "google", True),
        ("S23 Ultra", "galaxy", True),
    ],
)
def test_brand_mismatch_is_neither_recorded_nor_compared(analyzer, title, brand, counted):
    phones = [phone(n, title, 200000) | {"detected_brand": brand} for n in range(5)]
    analyzer._calculate_all_scores(phones)
    assert (phones[0]["market_median"] is not None) is counted


def test_missing_detected_brand_is_detected(analyzer):
    phones = [phone(n, "Samsung S23 Ultra", 200000) for n in range(5)]
    for p in phones:
        del p["detected_brand"]
    analyzer._calculate_all_scores(phones)
    assert phones[0]["market_median_samples"] == 5


def test_read_error_stops_further_reads(analyzer):
    class Locked:
        calls = 0

        def median(self, *_):
            self.calls += 1
            raise sqlite3.OperationalError("database is locked")

    store = analyzer.price_history = Locked()
    for n in range(3):
        analyzer.calculate_value_score(phone(n, "Samsung S23 Ultra", 150000))
    assert store.calls == 1
    assert analyzer.price_history is None
