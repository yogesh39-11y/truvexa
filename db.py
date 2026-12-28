"""Phase 4: save every verification in a database."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import (JSON, Boolean, Column, DateTime, ForeignKey, Integer,
                        MetaData, String, Table, Text, create_engine, delete,
                        insert, select)

metadata = MetaData()

documents = Table(
    "documents", metadata,
    Column("id", Integer, primary_key=True),
    Column("filename", String(255), nullable=False),
    Column("file_type", String(10)),
    Column("sha256", String(64)),
    Column("pages", Integer),
    Column("used_ocr", Boolean),
    Column("created_at", DateTime, nullable=False))

citations = Table(
    "citations", metadata,
    Column("id", Integer, primary_key=True),
    Column("document_id", ForeignKey("documents.id"), nullable=False, index=True),
    Column("position", Integer, nullable=False),
    Column("raw_text", Text), Column("authors", JSON), Column("et_al", Boolean),
    Column("title", Text), Column("year", Integer), Column("venue", Text),
    Column("doi", Text), Column("arxiv_id", Text), Column("url", Text))

source_records = Table(
    "source_records", metadata,
    Column("id", Integer, primary_key=True),
    Column("citation_id", ForeignKey("citations.id"), nullable=False, index=True),
    Column("source", String(20)), Column("title", Text),
    Column("full_title", Text), Column("authors", JSON), Column("years", JSON),
    Column("venue", Text), Column("doi", Text), Column("arxiv_id", Text),
    Column("url", Text))

results = Table(
    "results", metadata,
    Column("id", Integer, primary_key=True),
    Column("citation_id", ForeignKey("citations.id"), nullable=False, unique=True),
    Column("status", String(40), nullable=False),
    Column("reasons", JSON))

REF_FIELDS = ["authors", "et_al", "title", "year", "venue", "doi", "arxiv_id", "url"]
RECORD_FIELDS = ["source", "title", "full_title", "authors", "years", "venue",
                 "doi", "arxiv_id", "url"]


def connect(url="sqlite:///truvexa.db"):
    """Open the database and create the tables if they are missing."""
    engine = create_engine(url, pool_pre_ping=True)
    metadata.create_all(engine)
    return engine


def save_run(engine, filename, document, sha256, refs, checks):
    """Save one verified document. Return its id."""
    with engine.begin() as con:  # everything is saved, or nothing
        document_id = con.execute(insert(documents).values(
            filename=filename[:255], file_type=document["type"], sha256=sha256,
            pages=document["pages"], used_ocr=bool(document["ocr_pages"]),
            created_at=datetime.now(timezone.utc).replace(tzinfo=None),
        )).inserted_primary_key[0]
        for position, (ref, check) in enumerate(zip(refs, checks), start=1):
            citation_id = con.execute(insert(citations).values(
                document_id=document_id, position=position, raw_text=ref["raw"],
                **{f: ref[f] for f in REF_FIELDS})).inserted_primary_key[0]
            con.execute(insert(results).values(
                citation_id=citation_id, status=check["status"],
                reasons=check["reasons"]))
            if check["record"]:
                con.execute(insert(source_records).values(
                    citation_id=citation_id,
                    **{f: check["record"][f] for f in RECORD_FIELDS}))
    return document_id


def list_runs(engine):
    """All saved documents, newest first, with a count for each status."""
    with engine.connect() as con:
        runs = [dict(row._mapping) for row in con.execute(
            select(documents).order_by(documents.c.id.desc()))]
        rows = con.execute(select(citations.c.document_id, results.c.status)
                           .join(results)).all()
    for run in runs:
        statuses = [status for doc_id, status in rows if doc_id == run["id"]]
        run["total"] = len(statuses)
        run["counts"] = {s: statuses.count(s) for s in set(statuses)}
        local = run["created_at"] + timedelta(hours=5, minutes=30)  # India time
        run["when"] = local.strftime("%d %b %Y, %I:%M %p")
    return runs


def load_run(engine, document_id):
    """Return (references, checks) of one saved document."""
    refs, checks = [], []
    with engine.connect() as con:
        rows = con.execute(
            select(citations).where(citations.c.document_id == document_id)
            .order_by(citations.c.position)).all()
        for row in rows:
            ref = {f: row._mapping[f] for f in REF_FIELDS}
            ref["raw"] = row.raw_text
            result = con.execute(select(results).where(
                results.c.citation_id == row.id)).one()
            record = con.execute(select(source_records).where(
                source_records.c.citation_id == row.id)).first()
            refs.append(ref)
            checks.append({
                "status": result.status, "reasons": result.reasons,
                "record": {f: record._mapping[f] for f in RECORD_FIELDS}
                if record else None})
    return refs, checks


def delete_run(engine, document_id):
    with engine.begin() as con:
        ids = select(citations.c.id).where(citations.c.document_id == document_id)
        con.execute(delete(results).where(results.c.citation_id.in_(ids)))
        con.execute(delete(source_records).where(source_records.c.citation_id.in_(ids)))
        con.execute(delete(citations).where(citations.c.document_id == document_id))
        con.execute(delete(documents).where(documents.c.id == document_id))
