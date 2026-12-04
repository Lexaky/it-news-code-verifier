import logging
import re
import xml.etree.ElementTree as ET
from typing import Any
from urllib.parse import quote_plus

import httpx

logger = logging.getLogger("codefact.web_search")

STOPWORDS = {
    "это", "как", "для", "что", "или", "при", "так", "уже", "все", "его", "она", "они", "также",
    "только", "можно", "будет", "если", "есть", "более", "через", "после", "перед", "между", "очень",
    "the", "and", "for", "with", "that", "this", "from", "have", "will", "your", "about", "into",
}


def build_search_query(text: str) -> str:
    first_line = text.strip().splitlines()[0] if text.strip() else ""
    clean = re.sub(r"https?://\S+", " ", first_line)
    clean = re.sub(r"[^a-zA-Z0-9\u0400-\u04FF.+#-]+", " ", clean)
    words = [w for w in clean.split() if len(w) >= 3 and w.lower() not in STOPWORDS]
    if len(words) < 4:
        full_clean = re.sub(r"https?://\S+", " ", text[:500])
        full_clean = re.sub(r"[^a-zA-Z0-9\u0400-\u04FF.+#-]+", " ", full_clean)
        words = [w for w in full_clean.split() if len(w) >= 3 and w.lower() not in STOPWORDS]
    return " ".join(words[:7]).strip()


def _search_hn_algolia(client: httpx.Client, query: str, limit: int = 3) -> list[dict[str, str]]:
    results: list[dict[str, str]] = []
    try:
        r = client.get(
            "https://hn.algolia.com/api/v1/search",
            params={"query": query, "hitsPerPage": limit, "tags": "story"},
        )
        if r.status_code == 200:
            for hit in r.json().get("hits", [])[:limit]:
                title = hit.get("title") or ""
                url = hit.get("url") or f"https://news.ycombinator.com/item?id={hit.get('objectID')}"
                if title:
                    results.append(
                        {
                            "source": "HackerNews",
                            "title": title[:180],
                            "url": url,
                            "snippet": f"HN points={hit.get('points', 0)}, comments={hit.get('num_comments', 0)}",
                        }
                    )
    except Exception as exc:
        logger.debug("HN search failed: %s", exc)
    return results


def _search_rss(client: httpx.Client, url: str, source_name: str, limit: int = 3) -> list[dict[str, str]]:
    results: list[dict[str, str]] = []
    try:
        r = client.get(url)
        if r.status_code != 200:
            return results
        root = ET.fromstring(r.text)
        for item in root.findall(".//item")[:limit]:
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            desc = re.sub(r"<[^>]+>", " ", (item.findtext("description") or "")).strip()
            desc = re.sub(r"\s+", " ", desc)[:240]
            if title and link:
                results.append({"source": source_name, "title": title[:180], "url": link, "snippet": desc})
    except Exception as exc:
        logger.debug("%s RSS search failed: %s", source_name, exc)
    return results


def _search_wikipedia(client: httpx.Client, query: str, lang: str = "en", limit: int = 2) -> list[dict[str, str]]:
    results: list[dict[str, str]] = []
    try:
        r = client.get(
            f"https://{lang}.wikipedia.org/w/api.php",
            params={"action": "opensearch", "search": query[:80], "limit": limit, "format": "json"},
            headers={"User-Agent": "CodeFactNewsBot/1.0"},
        )
        if r.status_code == 200:
            data = r.json()
            if isinstance(data, list) and len(data) >= 4:
                titles, descs, urls = data[1], data[2], data[3]
                for t, d, u in zip(titles, descs, urls):
                    results.append({"source": f"Wikipedia-{lang}", "title": t[:180], "url": u, "snippet": d[:220]})
    except Exception as exc:
        logger.debug("Wikipedia search failed: %s", exc)
    return results


def search_web_evidence(query: str, max_results: int = 6) -> list[dict[str, Any]]:
    if not query or len(query.strip()) < 3:
        return []
    encoded = quote_plus(query)
    has_cyrillic = bool(re.search(r"[\u0400-\u04FF]", query))
    collected: list[dict[str, Any]] = []

    with httpx.Client(
        timeout=5.0,
        follow_redirects=True,
        headers={"User-Agent": "Mozilla/5.0 CodeFactNews/1.0"},
    ) as client:
        if has_cyrillic:
            collected.extend(
                _search_rss(
                    client,
                    f"https://news.google.com/rss/search?q={encoded}&hl=ru&gl=RU&ceid=RU:ru",
                    "GoogleNews-RU",
                    limit=3,
                )
            )
            collected.extend(
                _search_rss(
                    client,
                    f"https://habr.com/ru/rss/search/?q={encoded}&order=relevance",
                    "Habr",
                    limit=2,
                )
            )
            collected.extend(_search_wikipedia(client, query, lang="ru", limit=1))
        else:
            collected.extend(
                _search_rss(
                    client,
                    f"https://news.google.com/rss/search?q={encoded}&hl=en-US&gl=US&ceid=US:en",
                    "GoogleNews",
                    limit=3,
                )
            )
            collected.extend(_search_hn_algolia(client, query, limit=3))
            collected.extend(_search_wikipedia(client, query, lang="en", limit=1))

        # Always add English HN hits for tech terms embedded in Russian posts (e.g. Python, Docker, Rust)
        if has_cyrillic:
            latin_terms = " ".join(re.findall(r"[A-Za-z][A-Za-z0-9.+#-]{1,}", query)[:4])
            if len(latin_terms) >= 3:
                collected.extend(_search_hn_algolia(client, latin_terms, limit=2))

    # Deduplicate by URL
    seen: set[str] = set()
    unique: list[dict[str, Any]] = []
    for item in collected:
        u = item.get("url", "")
        if u and u not in seen:
            seen.add(u)
            unique.append(item)
        if len(unique) >= max_results:
            break
    return unique
