import streamlit as st

from extract import MAX_MB, FileError, read_document
from references import extract_references

st.set_page_config(page_title="TruVexa", page_icon="✅")
st.title("TruVexa")
st.caption("AI Writes. TruVexa Verifies.")

st.subheader("Upload a document")
file = st.file_uploader(f"PDF or DOCX, up to {MAX_MB} MB", type=["pdf", "docx"])


@st.cache_data(show_spinner=False, max_entries=5)
def read_cached(name, data):
    return read_document(name, data)


def show(label, value):
    st.write(f"**{label}:**")
    st.text(value if value else "Not found")


if file:
    data = file.getvalue()
    st.write(f"**File:** {file.name} ({len(data) / 1024:.0f} KB)")
    try:
        with st.spinner("Reading your document..."):
            result = read_cached(file.name, data)
    except FileError as error:
        st.error(str(error))
    else:
        if result["ocr_pages"]:
            numbers = ", ".join(map(str, result["ocr_pages"]))
            st.info(f"OCR was used on page(s): {numbers}")
        if result["skipped_pages"]:
            st.warning(f"Too many scanned pages. Not read: {result['skipped_pages']}")

        found, refs = extract_references(result["text"], result["type"])
        if not found:
            st.error("No 'References' or 'Bibliography' heading was found.")
        elif not refs:
            st.warning("The heading was found, but no references could be read.")
        else:
            st.success(f"References found: {len(refs)}")
            for number, ref in enumerate(refs, start=1):
                name = ref["title"] or ref["raw"]
                with st.expander(f"{number}. {name[:60]}"):
                    authors = "; ".join(ref["authors"])
                    if ref["et_al"]:
                        authors += " (and others)"
                    show("Authors", authors)
                    show("Title", ref["title"])
                    show("Year", ref["year"])
                    show("Journal / conference", ref["venue"])
                    show("DOI", ref["doi"])
                    show("arXiv ID", ref["arxiv_id"])
                    show("URL", ref["url"])
                    show("Original text", ref["raw"])

        with st.expander("Show all extracted text"):
            st.text(result["text"])
