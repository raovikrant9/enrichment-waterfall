"""The company's own website (free). Fills name, description, LinkedIn page and phone from the
homepage, and fetches the team / about / contact pages for stage 30's people extraction.

Plain HTTP (requests), no browser. JavaScript-only sites return little, which is fine: the
waterfall moves on to the next provider for whatever is still missing.
"""
from __future__ import annotations

import html as htmllib
import re
from urllib.parse import urljoin, urlparse

import requests

from ..common import clean_linkedin

NAME, PAID, KEY = "website", False, None
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"

# page type -> words in the link URL or text. Order matters: "team" is checked first so
# /about/leadership counts as a team page, not an about page.
PAGE_HINTS = {
    "team": ["team", "leadership", "management", "our-people", "staff", "directors", "executives", "meet-the"],
    "about": ["about", "who-we-are", "our-company", "our-story", "overview"],
    "contact": ["contact", "locations", "get-in-touch", "find-us"],
}


def get(url: str, timeout: int = 15) -> str:
    try:
        r = requests.get(url, timeout=timeout, headers={"User-Agent": UA}, allow_redirects=True)
        return r.text if r.status_code == 200 and "html" in r.headers.get("content-type", "html") else ""
    except requests.RequestException:
        return ""


def to_text(html: str) -> str:
    html = re.sub(r"(?is)<(script|style|noscript|svg).*?</\1>", " ", html or "")
    text = htmllib.unescape(re.sub(r"(?s)<[^>]+>", "\n", html))
    return "\n".join(ln.strip() for ln in text.splitlines() if ln.strip())


def links(html: str, base: str) -> list[tuple[str, str]]:
    out = []
    for href, text in re.findall(r'(?is)<a[^>]+href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', html or ""):
        out.append((urljoin(base, href.strip()), to_text(text)[:80]))
    return out


def _meta(html: str, *names: str) -> str | None:
    for n in names:
        m = re.search(rf'(?is)<meta[^>]+(?:name|property)=["\']{re.escape(n)}["\'][^>]+content=["\']([^"\']+)', html)
        if m:
            return htmllib.unescape(m.group(1)).strip()
    return None


def company(domain: str, record: dict) -> dict:
    html = get(f"https://{domain}") or get(f"https://www.{domain}")
    if not html:
        return {}
    title = re.search(r"(?is)<title[^>]*>(.*?)</title>", html)
    name = _meta(html, "og:site_name") or (htmllib.unescape(title.group(1)).split("|")[0].split(" - ")[0].strip()
                                            if title else None)
    li = next((clean_linkedin(h, "company") for h, _ in links(html, f"https://{domain}")
               if clean_linkedin(h, "company")), None)
    phone = re.search(r'href=["\']tel:([+\d\-\s().]{7,})', html)
    return {"name": name or None, "description": _meta(html, "description", "og:description"),
            "linkedin_url": li, "phone": phone.group(1).strip() if phone else None}


def _kind(href: str, text: str) -> str | None:
    blob = urlparse(href).path.lower() + " " + (text or "").lower()
    return next((k for k, words in PAGE_HINTS.items() if any(w in blob for w in words)), None)


def pages(domain: str, max_chars: int = 8000) -> dict:
    """{page_type: text} for the homepage plus the first team / about / contact page found.

    Two hops: a leadership page often hides behind the About page, so if there's no team link on
    the homepage, the About page's links are checked too.
    """
    base = f"https://{domain}"
    home = get(base) or get(f"https://www.{domain}")
    if not home:
        return {}
    out = {"homepage": to_text(home)[:max_chars]}
    chosen: dict = {}
    for href, text in links(home, base):
        k = _kind(href, text)
        if k and k not in chosen and urlparse(href).netloc.replace("www.", "") == domain:
            chosen[k] = href.split("#")[0]
    for k, url in chosen.items():
        html = get(url)
        out[k] = to_text(html)[:max_chars]
        if k == "about" and "team" not in chosen:
            team = next((h for h, t in links(html, url) if _kind(h, t) == "team"), None)
            if team:
                out["team"] = to_text(get(team))[:max_chars]
    return {k: v for k, v in out.items() if v}
