"""
MLH public hackathon event scraper.
"""

import re
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup, Tag

from automation.scrapers.base import (
    AccessDeniedError,
    BaseScraper,
    RateLimitedError,
)
from automation.scrapers.registry import register_scraper


class MLHScraper(BaseScraper):
    """Scrapes public hackathon listings from Major League Hacking."""

    def __init__(
        self,
        source_id: str = "mlh",
        base_url: str = "https://mlh.io/seasons/2025/events",
        snapshot_dir: str = "snapshots",
    ) -> None:
        super().__init__(source_id, base_url, snapshot_dir)

    def fetch(self, url: str) -> str:
        response = requests.get(
            url,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (compatible; OpenLeadsBot/1.0; "
                    "+https://github.com/yunu06/AI-Powered-CRM-and-Outreach-Automation-Platform)"
                ),
                "Accept": "text/html,application/xhtml+xml",
            },
            timeout=20,
        )
        if response.status_code == 429:
            raise RateLimitedError("MLH returned HTTP 429")
        if response.status_code == 403:
            raise AccessDeniedError("MLH returned HTTP 403")
        response.raise_for_status()
        return response.text

    @staticmethod
    def _text(element: Optional[Tag]) -> str:
        if element is None:
            return ""
        return re.sub(r"\s+", " ", element.get_text(" ", strip=True)).strip()

    @classmethod
    def _find_text(cls, card: Tag, selectors: Iterable[str]) -> str:
        for selector in selectors:
            element = card.select_one(selector)
            if element:
                value = cls._text(element)
                if value:
                    return value
        return ""

    @staticmethod
    def _attribute(card: Tag, names: Iterable[str]) -> str:
        for name in names:
            value = card.get(name)
            if isinstance(value, str) and value.strip():
                return value.strip()
        return ""

    @staticmethod
    def _parse_date(value: str) -> Optional[str]:
        if not value:
            return None

        value = re.sub(r"\s+", " ", value.strip())
        iso_match = re.search(r"(?<!\d)(\d{4}-\d{2}-\d{2})(?!\d)", value)
        if iso_match:
            try:
                return datetime.strptime(iso_match.group(1), "%Y-%m-%d").strftime("%Y-%m-%d")
            except ValueError:
                return None

        formats = (
            "%B %d, %Y",
            "%b %d, %Y",
            "%B %d %Y",
            "%b %d %Y",
            "%B %d",
            "%b %d",
            "%m/%d/%Y",
        )
        cleaned = re.sub(r"\b(?:from|to)\b", " ", value, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s+", " ", cleaned).strip(" -")

        candidates = re.findall(
            r"(?:[A-Za-z]+\s+\d{1,2}(?:,\s*\d{4})?|\d{1,2}/\d{1,2}/\d{4})",
            cleaned,
        )
        if candidates:
            cleaned = candidates[0]

        year_match = re.search(r"\b(20\d{2}|19\d{2})\b", value)
        default_year = year_match.group(1) if year_match else None

        for date_format in formats:
            try:
                parsed = datetime.strptime(cleaned, date_format)
                if "%Y" not in date_format and default_year:
                    parsed = parsed.replace(year=int(default_year))
                return parsed.strftime("%Y-%m-%d")
            except ValueError:
                continue
        return None

    @classmethod
    def _parse_date_range(cls, card: Tag, date_element: Optional[Tag], raw_text: str) -> tuple[str, str]:
        if date_element is not None:
            datetime_attr = cls._attribute(
                date_element,
                ("datetime", "data-start-date", "data-start", "data-date"),
            )
            if datetime_attr:
                start = cls._parse_date(datetime_attr)
            else:
                start = None
        else:
            start = None

        end_attr = cls._attribute(
            card,
            ("data-end-date", "data-end", "data-enddate"),
        )
        if not end_attr and date_element is not None:
            end_attr = cls._attribute(
                date_element,
                ("data-end-date", "data-end", "data-enddate"),
            )

        start = start or cls._parse_date(raw_text)
        end = cls._parse_date(end_attr) if end_attr else None

        if end is None and raw_text:
            iso_dates = re.findall(r"\d{4}-\d{2}-\d{2}", raw_text)
            if len(iso_dates) >= 2:
                end = cls._parse_date(iso_dates[1])
            elif len(iso_dates) == 1:
                end = cls._parse_date(iso_dates[0])

        if end is None and raw_text and start:
            year_match = re.search(r"\b(20\d{2}|19\d{2})\b", raw_text)
            year = year_match.group(1) if year_match else start[:4]
            second_date_match = re.search(
                r"(?:-|–|—|\bto\b)\s*"
                r"([A-Za-z]+\s+\d{1,2}(?:,\s*\d{4})?)",
                raw_text,
                flags=re.IGNORECASE,
            )
            if second_date_match:
                candidate = second_date_match.group(1)
                if not re.search(r"\d{4}", candidate):
                    candidate = f"{candidate}, {year}"
                end = cls._parse_date(candidate)

            if end is None:
                date_tokens = re.findall(r"\b([A-Za-z]+\s+\d{1,2})\b", raw_text)
                if len(date_tokens) >= 2:
                    end = cls._parse_date(f"{date_tokens[-1]}, {year}")

        if start and end is None:
            end = start

        return start or "", end or ""

    def parse(self, content: str) -> List[Dict[str, Any]]:
        soup = BeautifulSoup(content, "html.parser")
        cards: List[Tag] = []

        selectors = (
            ".event",
            ".event-item",
            ".event-card",
            ".hackathon",
            "[class*='event-card']",
            "[class*='event-item']",
            "[class*='hackathon-card']",
            "[class*='hackathon']",
        )
        seen = set()
        for selector in selectors:
            for card in soup.select(selector):
                if id(card) not in seen:
                    seen.add(id(card))
                    cards.append(card)

        if not cards:
            cards = [
                card
                for card in soup.select("article, li")
                if card.select_one("a[href]")
            ]

        results: List[Dict[str, Any]] = []
        for card in cards:
            title = self._find_text(
                card,
                (
                    ".event-name",
                    "[class*='event-name']",
                    "[class*='hackathon-name']",
                    ".event-title",
                    "[class*='event-title']",
                    ".title",
                    "h2",
                    "h3",
                ),
            )
            if not title:
                title_element = card.select_one("a[title]")
                if title_element:
                    title = str(title_element.get("title", "")).strip()

            if not title:
                continue

            location = self._find_text(
                card,
                (
                    ".event-hackathon-location",
                    "[class*='location']",
                    "[class*='venue']",
                    "[data-location]",
                ),
            )
            if not location:
                location_element = card.select_one("[data-location]")
                if location_element:
                    location = str(location_element.get("data-location", "")).strip()

            date_element = card.select_one(
                ".event-hackathon-date, "
                "[class*='event-date'], "
                "[class*='hackathon-date'], "
                "time"
            )
            raw_date = self._text(date_element)
            if not raw_date:
                raw_date = self._find_text(
                    card,
                    ("[data-start-date]", "[data-date]", ".date"),
                )

            start_date, end_date = self._parse_date_range(card, date_element, raw_date)

            description = self._find_text(
                card,
                (
                    "[itemprop='description']",
                    "[class*='description']",
                    "[class*='summary']",
                    ".event-details",
                    "[data-description]",
                ),
            )
            if not description:
                description_element = card.select_one("[data-description]")
                if description_element:
                    description = str(description_element.get("data-description", "")).strip()

            organization_name = self._find_text(
                card,
                (
                    ".organization-name",
                    "[class*='organization-name']",
                    "[class*='organizer']",
                ),
            ) or "Major League Hacking"

            link = card.select_one("a[href]")
            relative_url = str(link.get("href", "")).strip() if link else ""
            source_url = urljoin(self.base_url, relative_url) if relative_url else self.base_url

            results.append(
                {
                    "organization_name": organization_name,
                    "title": title,
                    "description": description,
                    "event_location": location,
                    "event_start_date": start_date,
                    "event_end_date": end_date,
                    "source_url": source_url,
                    "opportunity_type": "hackathon",
                    "source_name": "mlh",
                }
            )

        return results


# Compatibility alias for integrations that use the PascalCase source abbreviation.
MlhScraper = MLHScraper

register_scraper("mlh", MLHScraper)
