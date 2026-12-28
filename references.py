"""Phase 2: find the reference list, split it and read each reference."""
import re

HEADING = re.compile(
    r"^\s*(?:(?:\d+|[IVXL]+)\.?\s+)?(?:references|bibliography|works cited|"
    r"reference list|literature cited)\s*:?\s*$", re.I)
END = re.compile(
    r"^\s*(?:(?:\d+|[IVXL]+|[A-Z])\.?\s+)?(?:appendix|appendices|annexure|"
    r"acknowledge?ments?|author biograph\w*|about the authors?)\b.{0,60}$"
    r"|^\s*(?:end ?notes|foot ?notes|notes)\s*:?\s*$", re.I)
NUMBER = re.compile(r"^\s*(?:\[(\d{1,3})\]|(\d{1,3})[.)](?=\s))\s*")
# A line that begins like "LeCun, Y." or "LeCun, Yann"
AUTHOR_START = re.compile(
    r"^(?:[a-z]{2,3} )?[A-Z][\w'’\-]+(?: [A-Z][\w'’\-]+)?, (?:[A-Z]\.|[A-Z][a-z]+)")
YEAR = re.compile(r"\b(?:19|20)\d{2}[a-z]?\b")

DOI = re.compile(r"\b10\.\d{4,9}/[^\s\"<>“”]+")
ARXIV = re.compile(
    r"(?:arxiv\s*:\s*|arxiv\.org/(?:abs|pdf)/)"
    r"(\d{4}\.\d{4,5}|[a-z\-]+(?:\.[A-Z]{2})?/\d{7})(?:v\d+)?", re.I)
URL = re.compile(r"(?:https?://|www\.)[^\s\"<>“”]+")


def extract_references(text, file_type="PDF"):
    """Return (heading_found, list of parsed references)."""
    section = find_section(text)
    if section is None:
        return False, []
    entries = split_entries(section, file_type)
    return True, [parse(entry) for entry in entries]


def find_section(text):
    lines = text.replace("\r", "").replace("\u00a0", " ").split("\n")
    starts = [i for i, line in enumerate(lines) if HEADING.match(line)]
    if not starts:
        return None
    section = []
    for line in lines[starts[-1] + 1:]:  # the last heading, not the contents page
        if END.match(line):
            break
        if re.match(r"^\s*\d{1,4}\s*$", line):  # a page number
            continue
        section.append(line.strip())
    return section


def split_entries(lines, file_type):
    numbered = _split_numbered(lines)
    if numbered:
        return numbered

    filled = []
    for line in lines:
        # In an unnumbered list, a line starting "[1]" or "1." begins the notes
        match = NUMBER.match(line)
        if match and (match.group(1) or match.group(2)) == "1":
            break
        if line:
            filled.append(line)
    if file_type == "DOCX":  # Word keeps one reference in one paragraph
        return [_join([line]) for line in filled if len(line) > 20]

    entries, current = [], []
    for index, line in enumerate(filled):
        so_far = _join(current) if current else ""
        complete = YEAR.search(so_far) and re.search(r"(\.|/\S+|\d)$", so_far)
        # Justified text can put each word on its own line, so look ahead
        ahead = " ".join(filled[index:index + 4])
        if current and complete and AUTHOR_START.match(ahead):
            entries.append(so_far)
            current = []
        current.append(line)
    if current:
        entries.append(_join(current))
    return [e for e in entries if len(e) > 20]


def _split_numbered(lines):
    first = [NUMBER.match(line) for line in [x for x in lines if x][:3]]
    if not any(m and (m.group(1) or m.group(2)) == "1" for m in first):
        return []  # the reference list itself is not numbered

    entries, current, expected = [], [], None
    for line in lines:
        match = NUMBER.match(line)
        number = int(match.group(1) or match.group(2)) if match else None
        # Numbers must go 1, 2, 3 so that "2015." is not read as a new item
        if match and (number == expected or (expected is None and number == 1)):
            if current:
                entries.append(_join(current))
            current = [line[match.end():]]
            expected = number + 1
        elif number == 1 and line.lstrip().startswith("["):
            break  # numbering started again: these are notes
        elif current and line:
            current.append(line)
    if current:
        entries.append(_join(current))
    return [e for e in entries if e]


def _join(lines):
    text = ""
    for line in lines:
        if not text:
            text = line
        elif re.search(r"(?:10\.\d{4,9}/|https?://)\S*[/._\-]$", text):
            text += line  # a DOI or link broken over two lines
        elif text.endswith("-") and line[:1].islower():
            text = text[:-1] + line  # a word broken with a hyphen
        else:
            text += " " + line
    return re.sub(r"\s+", " ", text).strip()


def parse(raw):
    doi = DOI.search(raw)
    arxiv = ARXIV.search(raw)
    url = URL.search(raw)

    # Remove links and identifiers before reading the other fields
    clean = URL.sub(" ", raw)
    clean = ARXIV.sub(" ", clean)
    clean = DOI.sub(" ", clean)
    clean = re.sub(r"\b(?:doi|available(?: online)?(?: at)?)\s*:?\s*(?=[\s.,]|$)",
                   " ", clean, flags=re.I)
    clean = re.sub(r"\bretrieved\b.*$", " ", clean, flags=re.I)  # access date
    clean = re.sub(r"\[online\]\.?", " ", clean, flags=re.I)
    clean = re.sub(r"\s+", " ", clean).strip()

    authors, title, rest = _split_parts(clean)
    return {
        "raw": raw,
        "authors": _names(authors),
        "et_al": bool(re.search(r"\bet al\b", authors)),
        "title": title.strip(" .,;:\"'“”") or None,
        "year": _year(clean, title),
        "venue": _venue(rest),
        "doi": doi.group(0).rstrip(".,;:)]}") if doi else None,
        "arxiv_id": arxiv.group(1) if arxiv else None,
        "url": url.group(0).rstrip(".,;:)]}") if url else None,
    }


def _sentences(text):
    """Split at full stops, but not after initials or common short forms."""
    parts, start = [], 0
    for match in re.finditer(r"[.?!]\s+", text):
        before = text[start:match.start()]
        word = re.split(r"[\s.\-]", before)[-1]
        if (len(word) == 1 and word.isupper()) or word in (
                "al", "Proc", "vol", "no", "pp", "Int", "Conf", "J", "Jr", "St"):
            continue
        parts.append(text[start:match.start() + 1].strip())
        start = match.end()
    parts.append(text[start:].strip())
    return [p for p in parts if p.strip(" .,")]


def _split_parts(text):
    """Return authors, title and the remaining text."""
    # IEEE and MLA: the title is inside quotation marks
    quoted = re.search(r"[\"“]([^\"”]{8,})[\"”]", text)
    if quoted:
        return text[:quoted.start()], quoted.group(1), text[quoted.end():]

    # APA: Authors (2015). Title. Venue
    apa = re.search(r"\((?:19|20)\d{2}[a-z]?[^)]*\)\.?\s*", text)
    if apa and apa.start() > 0:
        parts = _sentences(text[apa.end():])
        if parts:
            return text[:apa.start()], parts[0], " ".join(parts[1:])

    # Other styles: Authors. Title. Venue
    parts = _sentences(text)
    if len(parts) >= 2:
        first = parts[0]
        looks_like_authors = ("," in first or " and " in first
                              or "et al" in first or len(first.split()) <= 4)
        if looks_like_authors:
            return first, parts[1], " ".join(parts[2:])
        return "", first, " ".join(parts[1:])
    return "", parts[0] if parts else "", ""


def _names(text):
    text = re.sub(r",?\s*\bet al\b\.?", "", text).strip(" ,;:")
    if not text:
        return []
    # "LeCun, Y., Bengio, Y." style
    pairs = re.findall(
        r"((?:[a-z]{2,3} )?[A-Z][\w'’\-]+(?: [A-Z][\w'’\-]+)?, (?:[A-Z]\.[ \-]?)+)", text)
    initials_first = re.match(r"^(?:[A-Z]\.[ \-]?)+\s*[A-Z]", text)  # "Y. LeCun"
    if pairs and not initials_first:
        return [p.strip() for p in pairs]
    # "Surname, Firstname" (MLA): keep the first two pieces together
    mla = re.match(r"^([A-Z][\w'’\-]+), ([A-Z][a-z]+(?: [A-Z]\.?)?)(.*)$", text)
    if mla:
        first = f"{mla.group(1)}, {mla.group(2)}"
        return [first] + _names(mla.group(3).lstrip(" ,."))
    names = re.split(r",|;|&|\band\b", text)
    return [n.strip(" .") for n in names if len(n.strip(" .")) > 1]


def _year(text, title):
    bracket = re.search(r"\(((?:19|20)\d{2})[a-z]?[^)]*\)", text)
    if bracket:
        return int(bracket.group(1))
    other = text.replace(title, " ") if title else text
    other = re.sub(r"\b(?:pp?\.|pages?)\s*\d+\s*[-–]\s*\d+", " ", other)
    years = re.findall(r"(?<![\d\-–])((?:19|20)\d{2})(?![\d\-–])", other)
    return int(years[-1]) if years else None


def _venue(rest):
    rest = rest.strip(" .,;:")
    rest = re.sub(r"^(?:in:?\s+)", "", rest, flags=re.I)
    venue = re.split(
        r",\s*(?:vol|no|pp)\b|,\s*\d|\s+\d+\s*[(:]|\(\d|,\s*(?:19|20)\d{2}", rest)[0]
    venue = re.sub(r"\(?\bpp?\.\s*\d+.*$", "", venue)  # page numbers
    venue = re.sub(r"\b(?:19|20)\d{2}\b", "", venue).strip(" .,;:")
    return venue if len(venue) > 1 and re.search("[A-Za-z]", venue) else None
