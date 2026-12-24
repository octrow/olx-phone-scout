import json

from src.core.async_scraper import AsyncOLXScraper


def test_merge_refreshes_price_and_title_of_known_link(tmp_path):
    f = tmp_path / "all.json"
    f.write_text(json.dumps({"listings": [{"link": "a", "price": 100, "title": "old", "x": 1}]}))
    scraper = AsyncOLXScraper.__new__(AsyncOLXScraper)
    scraper.listings = [
        {"link": "a", "price": 90, "title": "new"},
        {"link": "b", "price": 5, "title": "b"},
    ]
    merged = scraper.merge_with_existing(existing_file=f, use_session_dir=False)
    assert merged[0] == {"link": "a", "price": 90, "title": "new", "x": 1}
    assert [m["link"] for m in merged] == ["a", "b"]


def test_merge_moves_last_seen_only_with_a_price(tmp_path):
    f = tmp_path / "all.json"
    known = [{"link": k, "price": 100, "scraped_at": "old"} for k in ("a", "b")]
    f.write_text(json.dumps({"listings": known}))
    scraper = AsyncOLXScraper.__new__(AsyncOLXScraper)
    scraper.listings = [
        {"link": "a", "price": 90, "scraped_at": "new"},
        {"link": "b", "price": 0, "scraped_at": "new"},
    ]
    merged = scraper.merge_with_existing(existing_file=f, use_session_dir=False)
    assert [m["scraped_at"] for m in merged] == ["new", "old"]
