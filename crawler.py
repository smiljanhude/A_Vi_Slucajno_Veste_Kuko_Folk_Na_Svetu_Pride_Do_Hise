from __future__ import annotations

import json
import os
import random
import re
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote, urljoin, urlsplit, urlunsplit
from urllib.request import Request, urlopen

from playwright.sync_api import Browser, Page, TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright


ROOT = Path(__file__).resolve().parent
CONFIG_PATH = ROOT / "config.json"
STATE_PATH = ROOT / "state.json"
LISTING_RE = re.compile(r"^/oglasi-prodaja/[^/?#]*_(\d+)/?$")
PRICE_RE = re.compile(r"(?:\d{1,3}(?:\.\d{3})*|\d+)(?:,\d{2})?\s*(?:€|EUR)", re.I)


@dataclass
class Listing:
    listing_id: str
    url: str
    title: str
    price: str
    summary: str
    search_names: set[str]


def load_json(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def save_json(path: Path, data: dict[str, Any]) -> None:
    temporary = path.with_suffix(".tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
    temporary.replace(path)


def canonical_url(raw_url: str) -> tuple[str, str] | None:
    absolute = urljoin("https://www.nepremicnine.net", raw_url)
    parts = urlsplit(absolute)
    if parts.netloc.lower() not in {"nepremicnine.net", "www.nepremicnine.net"}:
        return None
    match = LISTING_RE.match(parts.path)
    if not match:
        return None
    path = parts.path.rstrip("/") + "/"
    return match.group(1), urlunsplit(("https", "www.nepremicnine.net", path, "", ""))


def clean_lines(text: str) -> list[str]:
    lines: list[str] = []
    for raw_line in text.splitlines():
        line = re.sub(r"\s+", " ", raw_line).strip()
        if line and line not in lines:
            lines.append(line)
    return lines


def best_title(anchor_text: str, lines: list[str], listing_id: str) -> str:
    anchor_text = re.sub(r"\s+", " ", anchor_text).strip()
    if anchor_text and len(anchor_text) <= 100:
        return anchor_text
    for line in lines:
        if line.lower().startswith(("prodaja:", "novo ")) and len(line) <= 140:
            return line
    return f"Nepremičnina #{listing_id}"


def scrape_search(page: Page, search: dict[str, str]) -> dict[str, Listing]:
    response = page.goto(search["url"], wait_until="domcontentloaded", timeout=60_000)
    if response and response.status >= 400:
        raise RuntimeError(f"HTTP {response.status}")

    try:
        page.wait_for_selector("a[href*='/oglasi-prodaja/']", timeout=20_000)
    except PlaywrightTimeoutError as exc:
        raise RuntimeError("Na strani ni bilo mogoče najti oglasov") from exc

    raw_items = page.locator("a[href*='/oglasi-prodaja/']").evaluate_all(
        """
        anchors => anchors.map(anchor => {
          const card = anchor.closest('[itemtype="http://schema.org/ListItem"], .oglas_container');
          return {
            href: anchor.href || '',
            anchorText: (anchor.innerText || '').trim(),
            cardText: card ? (card.innerText || '') : ''
          };
        })
        """
    )

    found: dict[str, Listing] = {}
    for item in raw_items:
        parsed = canonical_url(item.get("href", ""))
        if not parsed:
            continue
        listing_id, url = parsed
        lines = clean_lines(item.get("cardText", ""))
        title = best_title(item.get("anchorText", ""), lines, listing_id)
        price_match = PRICE_RE.search(" ".join(lines))
        price = price_match.group(0) if price_match else ""
        summary = " · ".join(lines[:5])[:450]

        if listing_id not in found:
            found[listing_id] = Listing(
                listing_id=listing_id,
                url=url,
                title=title,
                price=price,
                summary=summary,
                search_names={search["name"]},
            )
        else:
            current = found[listing_id]
            if current.title.startswith("Nepremičnina #") and not title.startswith("Nepremičnina #"):
                current.title = title
            if not current.price and price:
                current.price = price
            if len(summary) > len(current.summary):
                current.summary = summary

    if not found:
        raise RuntimeError("Stran je bila naložena, vendar ni bil prepoznan noben oglas")
    return found


def merge_listings(target: dict[str, Listing], source: dict[str, Listing]) -> None:
    for listing_id, listing in source.items():
        if listing_id not in target:
            target[listing_id] = listing
            continue
        current = target[listing_id]
        current.search_names.update(listing.search_names)
        if current.title.startswith("Nepremičnina #") and not listing.title.startswith("Nepremičnina #"):
            current.title = listing.title
        if not current.price and listing.price:
            current.price = listing.price
        if len(listing.summary) > len(current.summary):
            current.summary = listing.summary


def ntfy_url(topic: str) -> str:
    topic = topic.strip()
    if topic.startswith(("https://", "http://")):
        return topic.rstrip("/")
    return "https://ntfy.sh/" + quote(topic, safe="")


def notify(listing: Listing, topic: str, token: str | None) -> None:
    search_label = ", ".join(sorted(listing.search_names))
    message_parts = [part for part in (listing.price, search_label, listing.summary) if part]
    body = "\n".join(message_parts)[:3500]
    title = f"Nov oglas: {listing.title}"[:250]
    headers = {
        "Title": title.encode("utf-8").decode("latin-1"),
        "Click": listing.url,
        "Tags": "house",
        "Priority": "high",
        "Content-Type": "text/plain; charset=utf-8",
        "User-Agent": "nepremicnine-ntfy/1.0",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = Request(ntfy_url(topic), data=body.encode("utf-8"), headers=headers, method="POST")
    with urlopen(request, timeout=20) as response:
        if response.status >= 300:
            raise RuntimeError(f"ntfy je vrnil HTTP {response.status}")


def run(browser: Browser, config: dict[str, Any]) -> dict[str, Listing]:
    context = browser.new_context(
        locale="sl-SI",
        timezone_id="Europe/Ljubljana",
        user_agent=(
            "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
        ),
        viewport={"width": 1365, "height": 900},
    )
    page = context.new_page()
    page.route(
        re.compile(r".*"),
        lambda route: route.abort()
        if route.request.resource_type in {"image", "media", "font"}
        else route.continue_(),
    )

    all_listings: dict[str, Listing] = {}
    failures: list[str] = []
    delay = config.get("delay_seconds", {"min": 2, "max": 5})
    searches = config.get("searches", [])
    for index, search in enumerate(searches, start=1):
        print(f"[{index}/{len(searches)}] Preverjam: {search['name']}")
        try:
            merge_listings(all_listings, scrape_search(page, search))
        except Exception as exc:
            failures.append(f"{search['name']}: {exc}")
        if index < len(searches):
            time.sleep(random.uniform(float(delay["min"]), float(delay["max"])))

    context.close()
    if failures:
        raise RuntimeError("Napake pri preverjanju:\n- " + "\n- ".join(failures))
    return all_listings


def main() -> int:
    config = load_json(CONFIG_PATH)
    state = load_json(STATE_PATH)
    topic = os.environ.get("NTFY_TOPIC", "").strip()
    token = os.environ.get("NTFY_TOKEN", "").strip() or None
    if not topic:
        print("Manjka okoljska spremenljivka NTFY_TOPIC.", file=sys.stderr)
        return 2

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            listings = run(browser, config)
        finally:
            browser.close()

    now = datetime.now(timezone.utc).isoformat()
    seen: dict[str, Any] = state.setdefault("seen", {})
    if not state.get("initialized", False):
        for listing in listings.values():
            seen[listing.listing_id] = {"url": listing.url, "first_seen": now}
        state["initialized"] = True
        save_json(STATE_PATH, state)
        print(f"Prvi zagon: evidentiranih {len(listings)} obstoječih oglasov; obvestila niso bila poslana.")
        return 0

    new_listings = [listing for key, listing in listings.items() if key not in seen]
    new_listings.sort(key=lambda item: int(item.listing_id))
    for listing in new_listings:
        notify(listing, topic, token)
        seen[listing.listing_id] = {"url": listing.url, "first_seen": now}
        print(f"Poslano: {listing.title} ({listing.listing_id})")

    if new_listings:
        save_json(STATE_PATH, state)
    print(f"Najdenih {len(listings)} različnih oglasov; novih: {len(new_listings)}.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"NAPAKA: {error}", file=sys.stderr)
        raise SystemExit(1)
