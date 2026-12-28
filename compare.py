"""Phase 3: compare a reference with real records and decide the status."""
import re
import unicodedata
from difflib import SequenceMatcher

import sources

VERIFIED = "Verified"
PARTIAL = "Partially Matched"
MISMATCH = "Metadata Mismatch"
NOT_FOUND = "Not Found"
REVIEW = "Manual Review Required"
STATUSES = [VERIFIED, PARTIAL, MISMATCH, NOT_FOUND, REVIEW]
NOT_FOUND_TEXT = ("No matching record was found in Crossref or arXiv. This does "
                  "not prove the reference is fake. Please check it manually.")


def normal(text):
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = text.lower().replace("&", " and ")
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text).split())


def title_score(title, record):
    """0 to 100: how alike the two titles are."""
    ours = normal(title)
    best = 0.0
    for other in (record["title"], record["full_title"]):
        theirs = normal(other)
        if not ours or not theirs:
            continue
        for a, b in ((ours, theirs),
                     (ours.replace(" ", ""), theirs.replace(" ", ""))):
            best = max(best, SequenceMatcher(None, a, b, autojunk=False).ratio())
        if len(theirs) >= 40 and ours.startswith(theirs):
            best = max(best, 0.9)  # extra words were read after the title
    return round(best * 100)


def surname(name):
    if "," in name:
        return normal(name.split(",")[0])
    words = name.split()
    while len(words) > 1 and re.fullmatch(r"(?:[A-Z]\.?-?)+", words[-1]):
        words.pop()  # "LeCun Y."
    return normal(words[-1]) if words else ""


def author_score(ref, record):
    """Share of the reference's authors found in the record, or None."""
    ours = [s for s in (surname(n) for n in ref["authors"]) if s]
    if not ours or not record["authors"]:
        return None
    theirs = " | ".join(f" {normal(n)} " for n in record["authors"])
    return sum(f" {s} " in theirs for s in ours) / len(ours)


def year_gap(ref, record):
    if not ref["year"] or not record["years"]:
        return None
    return min(abs(ref["year"] - y) for y in record["years"])


def venue_matches(ours, theirs):
    a, b = normal(ours), normal(theirs)
    if not a or not b:
        return True  # nothing to compare
    if f" {a} " in f" {b} " or f" {b} " in f" {a} ":
        return True
    skip = {"the", "of", "on", "and", "in", "for", "proceedings", "conference",
            "international", "ieee", "acm"}
    short = [w for w in a.split() if w not in skip]
    long = [w for w in b.split() if w not in skip]
    initials = "".join(w[0] for w in long if not w.isdigit())
    if len(short) == 1 and len(short[0]) > 2 and short[0] in initials:
        return True  # CVPR = Computer Vision and Pattern Recognition
    if short and all(any(w.startswith(s) for w in long) for s in short):
        return True  # J. = Journal
    return SequenceMatcher(None, a, b, autojunk=False).ratio() >= 0.6


def _rank(ref, record):
    authors = author_score(ref, record)
    gap = year_gap(ref, record)
    score = title_score(ref["title"], record)
    score += 30 * (authors or 0)
    score += 10 if gap == 0 else 5 if gap == 1 else 0
    if ref["venue"] and record["venue"] and venue_matches(ref["venue"], record["venue"]):
        score += 3
    return score


def _is_weak(ref, record):
    authors, gap = author_score(ref, record), year_gap(ref, record)
    return (title_score(ref["title"], record) < 85
            or (authors is not None and authors < 0.5)
            or (gap is not None and gap > 1))


PUBLISHER = re.compile(
    r"\b(?:Press|Publishing|Publishers?|Books|Pearson|Routledge|Wiley|Pergamon|"
    r"Longman|McGraw[ -]?Hill|Emerald|Authentik)\b|^[A-Z][A-Za-z .\-]+: [A-Z]")
VOLUME = re.compile(r"\d+\s*\(\d+|,\s*\d+,\s*\d+\s*[-–]\s*\d+|\bvol\.", re.I)


def is_book(ref):
    """True if the reference looks like a whole book, not a journal article."""
    return bool(ref["venue"] and PUBLISHER.search(ref["venue"])
                and not VOLUME.search(ref["raw"]))


def _result(status, reasons, record=None):
    return {"status": status, "reasons": reasons, "record": record}


def check(ref, email="", api=sources):
    """Look up one parsed reference and return status, reasons and record."""
    title, doi, arxiv_id = ref["title"], ref["doi"], ref["arxiv_id"]
    if not title and not doi and not arxiv_id:
        return _result(REVIEW, ["No title or identifier could be read."])

    if doi and doi.lower().startswith("10.48550/arxiv."):
        arxiv_id = arxiv_id or doi[len("10.48550/arxiv."):]
        doi = None

    failed, notes, record = [], [], None

    def ask(function, *args):
        try:
            return function(*args)
        except sources.SourceError as error:
            if str(error) not in failed:
                failed.append(str(error))
            return None

    # 1. Identifier first
    if arxiv_id:
        record = ask(api.arxiv_by_id, arxiv_id)
        if not record and not failed:
            notes.append("The arXiv ID was not found.")
    if not record and doi:
        record = ask(api.crossref_by_doi, doi, email)
        if not record and not failed:
            notes.append("The DOI was not found in Crossref.")
    by_identifier = record is not None

    if by_identifier and title and title_score(title, record) < 60:
        return _result(MISMATCH, [
            "The DOI or arXiv ID belongs to a different paper: "
            f"\"{record['title']}\"."], record)

    # 2. Otherwise search by title
    if not record:
        if not title:
            status = REVIEW if failed else NOT_FOUND
            return _result(status, notes + failed or [NOT_FOUND_TEXT])
        query = " ".join([title, " ".join(ref["authors"][:2]), str(ref["year"] or "")])
        found = ask(api.crossref_search, query, email) or []
        best = max(found, key=lambda r: _rank(ref, r), default=None)
        if best is None or _is_weak(ref, best):
            found = found + (ask(api.arxiv_search, title) or [])
            best = max(found, key=lambda r: _rank(ref, r), default=None)
        if best is not None and is_book(ref):
            # A journal article with a book's title is usually a book review
            books = [r for r in found if r.get("type") != "journal-article"
                     and title_score(title, r) >= 85]
            if books:
                best = max(books, key=lambda r: _rank(ref, r))
            elif (best.get("type") == "journal-article"
                  and title_score(title, best) >= 60):
                return _result(REVIEW, failed + [
                    "This looks like a book, but only a journal article with a "
                    "similar title was found. It may be a review of the book."], best)
        if best is None or title_score(title, best) < 60:
            if failed:
                return _result(REVIEW, failed + ["Please try again later."])
            return _result(NOT_FOUND, notes + [NOT_FOUND_TEXT])
        record = best

    return _judge(ref, record, by_identifier, doi, notes + failed)


def _judge(ref, record, by_identifier, doi, notes):
    score = title_score(ref["title"], record) if ref["title"] else None
    authors = author_score(ref, record)
    gap = year_gap(ref, record)
    newest = ", ".join(map(str, record["years"]))

    if not by_identifier and score < 85:
        return _result(REVIEW, notes + [
            f"Only a similar title was found (title match {score}%)."], record)

    # Books are reprinted: another year often means another edition
    if (not by_identifier and is_book(ref) and gap is not None and gap > 1
            and authors is not None and authors >= 0.5):
        return _result(REVIEW, notes + [
            f"This may be a different edition of the book: your reference says "
            f"{ref['year']}, the record says {newest}."], record)

    wrong = []
    if gap is not None and gap > 1:
        wrong.append(f"Year differs: reference says {ref['year']}, record says {newest}.")
    if authors is not None and authors < 0.5:
        wrong.append("Most authors do not match the record.")
    if doi and record["doi"] and doi.lower() != record["doi"].lower():
        wrong.append(f"DOI differs: the record has {record['doi']}.")

    # Same title but other people and another year: probably a different work
    if not by_identifier and authors == 0 and gap is not None and gap > 1:
        return _result(REVIEW, notes + [
            "A work with this title exists, but its authors and year differ. "
            "It may be a different work."], record)
    if wrong:
        return _result(MISMATCH, notes + wrong, record)
    if score is not None and score < 85:
        return _result(REVIEW, notes + [f"Title match is only {score}%."], record)

    missing = []
    if score is None:
        missing.append("The title could not be read from the reference.")
    elif score < 92:
        missing.append(f"Title is slightly different (match {score}%).")
    if authors is None:
        missing.append("Authors could not be compared.")
    elif authors < 0.8:
        missing.append("Some authors do not match.")
    if gap is None:
        missing.append("Year could not be compared.")
    elif gap == 1:
        missing.append(f"Year differs by one (record: {newest}).")
    if ref["venue"] and record["venue"] and not venue_matches(ref["venue"], record["venue"]):
        missing.append(f"Journal name differs: record says \"{record['venue']}\".")
    if missing:
        return _result(PARTIAL, notes + missing, record)
    return _result(VERIFIED, notes + ["Title, authors and year match."], record)
