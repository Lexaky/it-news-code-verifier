import hashlib
import logging
import re
from dataclasses import dataclass
from datetime import datetime, timezone

import httpx
from bs4 import BeautifulSoup

logger = logging.getLogger("codefact.tg_scraper")

AD_MARKERS = (
    "#реклама",
    "erid:",
    "реклама.",
    "ооо «",
    "промокод",
    "розыгрыш",
    "подписывайся на канал",
    "подписывайтесь на нашего партнёра",
)


@dataclass
class ScrapedPost:
    channel_username: str
    external_post_id: str
    post_url: str
    raw_text: str
    content_hash: str
    views_count: int
    published_at: datetime
    extracted_links: list[str]


def _parse_views(raw: str | None) -> int:
    if not raw:
        return 0
    s = raw.strip().upper().replace(" ", "")
    try:
        if s.endswith("K"):
            return int(float(s[:-1]) * 1_000)
        if s.endswith("M"):
            return int(float(s[:-1]) * 1_000_000)
        return int(re.sub(r"[^0-9]", "", s) or "0")
    except ValueError:
        return 0


def _normalize_hash(text: str) -> str:
    cleaned = re.sub(r"https?://\S+", "", text.lower())
    cleaned = re.sub(r"[^a-z0-9\u0400-\u04ff]+", " ", cleaned).strip()
    return hashlib.sha256(cleaned[:800].encode("utf-8")).hexdigest()


def is_likely_ad_or_noise(text: str) -> str | None:
    if len(text.strip()) < 90:
        return "too_short"
    lower = text.lower()
    for marker in AD_MARKERS:
        if marker in lower:
            return f"ad_marker:{marker}"
    return None


def scrape_public_channel(username: str, limit: int = 12) -> list[ScrapedPost]:
    url = f"https://t.me/s/{username}"
    headers = {
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
    }
    with httpx.Client(timeout=15.0, follow_redirects=True, headers=headers) as client:
        resp = client.get(url)
        resp.raise_for_status()
        html = resp.text

    soup = BeautifulSoup(html, "lxml")
    wraps = soup.select(".tgme_widget_message_wrap")
    posts: list[ScrapedPost] = []

    for wrap in wraps[-limit:]:
        msg_div = wrap.select_one(".tgme_widget_message")
        if not msg_div:
            continue
        post_id = msg_div.get("data-post")
        if not post_id:
            continue

        text_el = wrap.select_one(".tgme_widget_message_text")
        if not text_el:
            continue

        links: list[str] = []
        for a in text_el.find_all("a", href=True):
            href = a["href"].strip()
            if href.startswith("http") and "t.me/" not in href:
                links.append(href)

        for br in text_el.find_all("br"):
            br.replace_with("\n")
        raw_text = text_el.get_text(separator="", strip=False).strip()
        raw_text = re.sub(r"\n{3,}", "\n\n", raw_text)
        if not raw_text:
            continue

        time_el = wrap.select_one("time[datetime]")
        published_at = datetime.now(timezone.utc)
        if time_el and time_el.get("datetime"):
            try:
                published_at = datetime.fromisoformat(time_el["datetime"].replace("Z", "+00:00")).astimezone(timezone.utc)
            except ValueError:
                pass

        views_el = wrap.select_one(".tgme_widget_message_views")
        views = _parse_views(views_el.get_text() if views_el else None)

        posts.append(
            ScrapedPost(
                channel_username=username.lower(),
                external_post_id=str(post_id),
                post_url=f"https://t.me/{post_id}",
                raw_text=raw_text[:8000],
                content_hash=_normalize_hash(raw_text),
                views_count=views,
                published_at=published_at,
                extracted_links=links[:5],
            )
        )

    logger.info("Scraped @%s: %d text posts", username, len(posts))
    return posts
