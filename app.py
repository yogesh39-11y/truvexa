import streamlit as st

from extract import MAX_MB, FileError, read_document

st.set_page_config(page_title="TruVexa", page_icon="✅")
st.title("TruVexa")
st.caption("AI Writes. TruVexa Verifies.")

st.subheader("Upload a document")
file = st.file_uploader(f"PDF or DOCX, up to {MAX_MB} MB", type=["pdf", "docx"])

if file:
    data = file.getvalue()
    st.write(f"**File:** {file.name} ({len(data) / 1024:.0f} KB)")
    try:
        with st.spinner("Reading your document..."):
            result = read_document(file.name, data)
    except FileError as error:
        st.error(str(error))
    else:
        st.success("Text read successfully")
        st.write(f"**Type:** {result['type']}")
        if result["pages"]:
            st.write(f"**Pages:** {result['pages']}")
        if result["ocr_pages"]:
            numbers = ", ".join(map(str, result["ocr_pages"]))
            st.info(f"OCR was used on page(s): {numbers}")
        if result["skipped_pages"]:
            st.warning(f"Too many scanned pages. Not read: {result['skipped_pages']}")
        st.write(f"**Characters found:** {len(result['text'])}")
        st.text_area("Extracted text", result["text"], height=300)
