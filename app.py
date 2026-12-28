import streamlit as st

from compare import STATUSES, check
from extract import MAX_MB, FileError, read_document
from references import extract_references

ICONS = dict(zip(STATUSES, ["✅", "🟡", "🟠", "❌", "🔍"]))

st.set_page_config(page_title="TruVexa", page_icon="✅")
st.title("TruVexa")
st.caption("AI Writes. TruVexa Verifies.")

st.subheader("Upload a document")
file = st.file_uploader(f"PDF or DOCX, up to {MAX_MB} MB", type=["pdf", "docx"])


@st.cache_data(show_spinner=False, max_entries=5)
def read_cached(name, data):
    return read_document(name, data)


def crossref_email():
    try:
        return st.secrets.get("CROSSREF_EMAIL", "")
    except Exception:  # no secrets have been added
        return ""


def show(label, value):
    st.write(f"**{label}:**")
    st.text(value if value else "Not found")


def verify_all(refs):
    bar = st.progress(0.0, text="Checking references...")
    results = []
    for number, ref in enumerate(refs, start=1):
        bar.progress((number - 1) / len(refs),
                     text=f"Checking {number} of {len(refs)}...")
        results.append(check(ref, crossref_email()))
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


if file:
    data = file.getvalue()
    st.write(f"**File:** {file.name} ({len(data) / 1024:.0f} KB)")
    try:
        with st.spinner("Reading your document..."):
            document = read_cached(file.name, data)
    except FileError as error:
        st.error(str(error))
    else:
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
                st.session_state[key] = verify_all(refs)
            results = st.session_state.get(key)

            chosen = "All"
            if results:
                st.subheader("Results")
                for status in STATUSES:
                    count = sum(r["status"] == status for r in results)
                    st.write(f"{ICONS[status]} {status}: **{count}**")
                chosen = st.selectbox("Show", ["All"] + STATUSES)

            for number, ref in enumerate(refs, start=1):
                result = results[number - 1] if results else None
                if chosen == "All" or result["status"] == chosen:
                    show_reference(number, ref, result)

        with st.expander("Show all extracted text"):
            st.text(document["text"])
