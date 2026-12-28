import hashlib

import streamlit as st

import db
from compare import STATUSES, check
from extract import MAX_MB, FileError, read_document
from references import extract_references

ICONS = dict(zip(STATUSES, ["✅", "🟡", "🟠", "❌", "🔍"]))

st.set_page_config(page_title="TruVexa", page_icon="✅")
st.title("TruVexa")
st.caption("AI Writes. TruVexa Verifies.")

@st.cache_data(show_spinner=False, max_entries=5)
def read_cached(name, data):
    return read_document(name, data)


def secret(name, default=""):
    try:
        return st.secrets.get(name, default)
    except Exception:  # no secrets have been added
        return default


@st.cache_resource
def database():
    return db.connect(secret("DATABASE_URL") or "sqlite:///truvexa.db")


def show(label, value):
    st.write(f"**{label}:**")
    st.text(value if value else "Not found")


def verify_all(refs):
    bar = st.progress(0.0, text="Checking references...")
    results = []
    for number, ref in enumerate(refs, start=1):
        bar.progress((number - 1) / len(refs),
                     text=f"Checking {number} of {len(refs)}...")
        results.append(check(ref, secret("CROSSREF_EMAIL")))
    bar.empty()
    return results


def show_reference(number, ref, result):
    name = (ref["title"] or ref["raw"])[:60]
    icon = ICONS[result["status"]] + " " if result else ""
    with st.expander(f"{icon}{number}. {name}"):
        if result:
            st.write(f"**Status: {result['status']}**")
            for reason in result["reasons"]:
                st.text(reason)
        st.write("##### In your document")
        authors = "; ".join(ref["authors"])
        if ref["et_al"]:
            authors += " (and others)"
        show("Authors", authors)
        show("Title", ref["title"])
        show("Year", ref["year"])
        show("Journal / conference", ref["venue"])
        show("DOI", ref["doi"])
        show("arXiv ID", ref["arxiv_id"])
        show("Original text", ref["raw"])
        record = result and result["record"]
        if record:
            st.write(f"##### Record from {record['source']}")
            show("Authors", "; ".join(record["authors"]))
            show("Title", record["full_title"])
            show("Year", ", ".join(map(str, record["years"])))
            show("Journal / conference", record["venue"])
            show("DOI", record["doi"])
            st.link_button("Open the source record", record["url"])


def show_results(refs, results, key):
    """Show the totals, a filter and one box for each reference."""
    chosen = "All"
    if results:
        st.subheader("Results")
        for status in STATUSES:
            count = sum(r["status"] == status for r in results)
            st.write(f"{ICONS[status]} {status}: **{count}**")
        chosen = st.selectbox("Show", ["All"] + STATUSES, key=f"filter-{key}")

    for number, ref in enumerate(refs, start=1):
        result = results[number - 1] if results else None
        if chosen == "All" or result["status"] == chosen:
            show_reference(number, ref, result)


def verify_page():
    st.subheader("Upload a document")
    file = st.file_uploader(f"PDF or DOCX, up to {MAX_MB} MB", type=["pdf", "docx"])
    if not file:
        return

    data = file.getvalue()
    st.write(f"**File:** {file.name} ({len(data) / 1024:.0f} KB)")
    try:
        with st.spinner("Reading your document..."):
            document = read_cached(file.name, data)
    except FileError as error:
        st.error(str(error))
        return

    if document["ocr_pages"]:
        numbers = ", ".join(map(str, document["ocr_pages"]))
        st.info(f"OCR was used on page(s): {numbers}")
    if document["skipped_pages"]:
        st.warning(f"Too many scanned pages. Not read: {document['skipped_pages']}")

    found, refs = extract_references(document["text"], document["type"])
    if not found:
        st.error("No 'References' or 'Bibliography' heading was found.")
    elif not refs:
        st.warning("The heading was found, but no references could be read.")
    else:
        st.success(f"References found: {len(refs)}")
        key = f"results-{file.file_id}"
        if st.button("Verify references", type="primary"):
            checks = verify_all(refs)
            st.session_state[key] = checks
            try:
                db.save_run(database(), file.name, document,
                            hashlib.sha256(data).hexdigest(), refs, checks)
                st.toast("Saved to history")
            except Exception:
                st.warning("The results could not be saved to history.")
        show_results(refs, st.session_state.get(key), "new")

    with st.expander("Show all extracted text"):
        st.text(document["text"])


def history_page():
    st.subheader("Verification history")
    try:
        runs = db.list_runs(database())
    except Exception:
        st.error("The history database could not be opened.")
        return
    if not runs:
        st.info("Nothing saved yet. Verify a document first.")
        return

    st.write(f"Saved checks: **{len(runs)}**")
    by_id = {run["id"]: run for run in runs}
    chosen = st.selectbox(
        "Choose a saved check", list(by_id),
        format_func=lambda i: f"{by_id[i]['when']} - {by_id[i]['filename']}")
    run = by_id[chosen]
    st.write(f"**{run['total']} references** checked on {run['when']}")

    refs, checks = db.load_run(database(), chosen)
    show_results(refs, checks, f"history-{chosen}")

    st.divider()
    sure = st.checkbox("I want to delete this saved check", key=f"sure-{chosen}")
    if st.button("Delete", disabled=not sure, key=f"delete-{chosen}"):
        db.delete_run(database(), chosen)
        st.rerun()


verify_tab, history_tab = st.tabs(["Verify", "History"])
with verify_tab:
    verify_page()
with history_tab:  # drawn after Verify, so a new check appears at once
    history_page()
