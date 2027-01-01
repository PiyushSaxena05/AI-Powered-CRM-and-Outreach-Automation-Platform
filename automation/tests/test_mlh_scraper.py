from pathlib import Path

import pytest

from automation.scrapers.base import BaseScraper
from automation.scrapers.registry import _SCRAPER_CLASS_MAP
from automation.scrapers.sources.mlh import MLHScraper


FIXTURE = Path(__file__).parent / "fixtures" / "mlh_sample.html"


def test_mlh_scraper_subclasses_base_and_is_registered():
    assert issubclass(MLHScraper, BaseScraper)
    assert _SCRAPER_CLASS_MAP["mlh"] is MLHScraper


def test_parse_mlh_fixture():
    scraper = MLHScraper()
    results = scraper.parse(FIXTURE.read_text(encoding="utf-8"))

    assert len(results) == 2
    assert results[0] == {
        "organization_name": "Major League Hacking",
        "title": "Hack Summit",
        "description": "A three-day student innovation hackathon.",
        "event_location": "San Francisco, CA",
        "event_start_date": "2025-03-14",
        "event_end_date": "2025-03-16",
        "source_url": "https://mlh.io/seasons/2025/events/123-hack-summit",
        "opportunity_type": "hackathon",
        "source_name": "mlh",
    }


def test_parse_uses_base_url_for_relative_links():
    scraper = MLHScraper(base_url="https://example.com/mlh")
    html = """
    <div class="event">
      <a href="/events/test"><h3 class="event-name">Test Hack</h3></a>
      <time datetime="2025-09-20">September 20, 2025</time>
      <p class="event-hackathon-location">Remote</p>
    </div>
    """
    result = scraper.parse(html)

    assert result[0]["source_url"] == "https://example.com/events/test"
    assert result[0]["event_start_date"] == "2025-09-20"
    assert result[0]["event_end_date"] == "2025-09-20"
