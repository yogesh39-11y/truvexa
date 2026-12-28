import pytesseract
import requests
import streamlit as st

st.title("TruVexa")
st.caption("AI Writes. TruVexa Verifies.")

if st.button("Run setup check"):
    try:
        st.success(f"OCR ready: {pytesseract.get_tesseract_version()}")
    except Exception as e:
        st.error(f"OCR missing: {e}")
    try:
        r = requests.get(
            "https://api.crossref.org/works/10.1038/nature14539",
            timeout=15)
        r.raise_for_status()
        title = r.json()["message"]["title"][0]
        st.success(f"Crossref ready: {title}")
    except Exception as e:
        st.error(f"Crossref failed: {e}")
