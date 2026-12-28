"""Phase 3: ask Crossref and arXiv for real records."""
import re
import threading
import time
import xml.etree.ElementTree as ET

import requests

CROSSREF = "https://api.crossref.org/works"
ARXIV = "https://export.arxiv.org/api/query"
ATOM = {"a": "http://www.w3.org/2005/Atom", "x": "http://arxiv.org/schemas/atom"}


class SourceError(Exception):
    """A database could not be reached. This does NOT mean 'not found'."""


class _Limiter:
    """Leave a gap between requests, shared by all users of the app."""

    def __init__(self, gap):
        self.gap, self.last, self.lock = gap, 0.0, threading.Lock()

    def get(self, url, **kwargs):
        with self.lock:
            time.sleep(max(0.0, self.gap - (time.time() - self.last)))
            try:
                return requests.get(url, timeout=15, **kwargs)
            finally:
                self.last = time.time()


_crossref = _Limiter(0.25)
_arxiv = _Limiter(3.1)  # arXiv asks for one request every 3 seconds


def _request(limiter, name, url, params=None, headers=None):
    """Return the response, or None if the record does not exist."""
    problem = ""
    for attempt in range(3):
        try:
            response = limiter.get(url, params=params, headers=headers)
        except requests.RequestException:
            problem = "no connection"
        else:
            if response.status_code == 200:
                return response
            if response.status_code in (400, 404):
                return None
            problem = f"error {response.status_code}"
        time.sleep(2 * (attempt + 1))
    raise SourceError(f"{name} did not answer ({problem})")


def _crossref_get(url, params, email):
    params = dict(params)
    if email:
        params["mailto"] = email
    response = _request(_crossref, "Crossref", url, params,
                        {"User-Agent": "TruVexa/1.0 (student project)"})
    if response is None:
        return None
    try:
        return response.json()["message"]
    except (ValueError, KeyError):
        raise SourceError("Crossref sent an unreadable answer")


def _from_crossref(item):
    title = " ".join(item.get("title") or [])
    subtitle = " ".join(item.get("subtitle") or [])
    people = item.get("author") or item.get("editor") or []
    years = set()
    for key in ("published-print", "published-online", "published", "issued"):
        parts = (item.get(key) or {}).get("date-parts") or [[None]]
        if parts[0] and parts[0][0]:
            years.add(int(parts[0][0]))
    return {
        "source": "Crossref",
        "type": item.get("type") or "",
        "title": _clean(title),
        "full_title": _clean(f"{title}: {subtitle}" if subtitle else title),
        "authors": [p.get("family") or p.get("name") or "" for p in people],
        "years": sorted(years),
        "venue": _clean(" ".join(item.get("container-title") or [])
                        or item.get("publisher") or ""),
        "doi": item.get("DOI"),
        "arxiv_id": None,
        "url": item.get("URL") or f"https://doi.org/{item.get('DOI')}",
    }


def _clean(text):
    text = re.sub(r"<[^>]+>", "", text).replace("&amp;", "&")
    return re.sub(r"\s+", " ", text).strip()


def crossref_by_doi(doi, email=""):
    message = _crossref_get(f"{CROSSREF}/{requests.utils.quote(doi, safe='/')}",
                            {}, email)
    return _from_crossref(message) if message else None


def crossref_search(query, email=""):
    message = _crossref_get(CROSSREF,
                            {"query.bibliographic": query[:300], "rows": 5}, email)
    items = (message or {}).get("items", [])
    return [_from_crossref(i) for i in items if i.get("title")]


def _arxiv_get(params):
    response = _request(_arxiv, "arXiv", ARXIV, params)
    if response is None:
        return []
    try:
        root = ET.fromstring(response.content)
    except ET.ParseError:
        raise SourceError("arXiv sent an unreadable answer")

    records = []
    for entry in root.findall("a:entry", ATOM):
        title = _clean(entry.findtext("a:title", "", ATOM))
        link = entry.findtext("a:id", "", ATOM)
        if not title or "/abs/" not in link:
            continue
        years = {int(value[:4]) for value in (
            entry.findtext("a:published", "", ATOM),
            entry.findtext("a:updated", "", ATOM)) if value[:4].isdigit()}
        names = [a.findtext("a:name", "", ATOM)
                 for a in entry.findall("a:author", ATOM)]
        records.append({
            "source": "arXiv",
            "type": "preprint",
            "title": title,
            "full_title": title,
            "authors": names,
            "years": sorted(years),
            "venue": _clean(entry.findtext("x:journal_ref", "", ATOM)),
            "doi": entry.findtext("x:doi", None, ATOM),
            "arxiv_id": re.sub(r"v\d+$", "", link.split("/abs/")[1]),
            "url": link.replace("http://", "https://"),
        })
    return records


def arxiv_by_id(arxiv_id):
    records = _arxiv_get({"id_list": arxiv_id})
    return records[0] if records else None


def arxiv_search(title):
    words = re.sub(r"[^\w\s]", " ", title)
    words = " ".join(words.split())
    return _arxiv_get({"search_query": f'ti:"{words}"', "max_results": 5})
