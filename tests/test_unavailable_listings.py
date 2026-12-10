"""#4: only listings found removed (404/410) leave the ranking; a 403 block keeps them."""

import asyncio
from unittest.mock import patch

import pytest

from src.analysis.analyzer import AndroidAnalyzer
from src.fetchers.listing_fetcher import ListingDetailFetcher


class _FakeResponse:
    def __init__(self, status_code):
        self.status_code = status_code
        self.content = b""

    def raise_for_status(self):
        pass


class _FakeClient:
    def __init__(self, statuses):
        self.statuses = statuses

    async def get(self, url):
        return _FakeResponse(self.statuses[url])


def _fetch(listings, statuses):
    fetcher = ListingDetailFetcher()
    fetcher.client = _FakeClient(statuses)
    return asyncio.run(fetcher.fetch_batch_details(listings, max_listings=len(listings)))


def _run_analysis(statuses, titles_count=2):
    analyzer = AndroidAnalyzer(enrich_with_kimovil=False)
    androids = [
        {"title": f"Samsung S2{i} 8/128", "price": 200000, "link": f"l{i}"}
        for i in range(titles_count)
    ]

    def real_fetch(phones, top_count):
        return _fetch(phones[:top_count], statuses) and phones

    with (
        patch.object(analyzer, "_load_androids_from_session", return_value=androids),
        patch.object(analyzer, "_fetch_top_phone_details", side_effect=real_fetch),
    ):
        return analyzer.analyze_all_androids()


@pytest.mark.parametrize("status", [404, 410])
def test_removed_listing_is_dropped(status):
    result = _run_analysis({"l0": status, "l1": 410})
    assert result == []


def test_forbidden_listing_is_kept():
    result = _run_analysis({"l0": 403, "l1": 403})
    assert sorted(p["link"] for p in result) == ["l0", "l1"]
    assert not any(p.get("is_unavailable") for p in result)


def test_top_refilled_listings_are_fetched_and_checked(monkeypatch):
    monkeypatch.setattr("src.analysis.analyzer.config.TOP_RECOMMENDATIONS_COUNT", 2)
    statuses = {"l0": 404, "l1": 403, "l2": 404}
    result = _run_analysis(statuses, titles_count=3)
    # l0 removed in the first pass; l2 entered the top and was checked in the refill pass
    assert [p["link"] for p in result] == ["l1"]
