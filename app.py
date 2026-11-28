"""Cover Check - Streamlit UI.

Streamlit re-runs this whole file from top to bottom every time the user
clicks or types something. Anything we need to remember between runs goes
in st.session_state (a dictionary that survives re-runs).
"""

from pathlib import Path

import streamlit as st

from ingest import build_index, file_hash
from retrieval import search

SAMPLE_POLICY = Path(__file__).parent / "data" / "sample_policy.pdf"

st.set_page_config(page_title="Cover Check", page_icon="🛡️", layout="wide")


def password_gate():
    """Stop the app until the right password is entered.

    If no APP_PASSWORD secret is set (e.g. you're running locally without
    one), the gate is skipped.
    """
    expected = st.secrets.get("APP_PASSWORD")
    if not expected:
        return
    if st.session_state.get("authenticated"):
        return

    st.title("Cover Check")
    entered = st.text_input("Password", type="password")
    if entered == expected:
        st.session_state["authenticated"] = True
        st.rerun()  # re-run so the real app shows straight away
    elif entered:
        st.error("Incorrect password.")
    st.stop()  # nothing below this line runs until the password is right


password_gate()

# ---------- Sidebar: choose a policy ----------
with st.sidebar:
    st.header("Policy")
    uploaded = st.file_uploader("Upload a policy PDF", type="pdf")
    if uploaded is not None:
        st.session_state["pdf_bytes"] = uploaded.getvalue()
        st.session_state["pdf_name"] = uploaded.name

    if st.button("Use sample policy"):
        if SAMPLE_POLICY.exists():
            st.session_state["pdf_bytes"] = SAMPLE_POLICY.read_bytes()
            st.session_state["pdf_name"] = SAMPLE_POLICY.name
        else:
            st.error("No sample policy found at data/sample_policy.pdf.")

# Build (or fetch from cache) the index for whichever PDF is selected.
index = None
if "pdf_bytes" in st.session_state:
    pdf_bytes = st.session_state["pdf_bytes"]
    index = build_index(file_hash(pdf_bytes), pdf_bytes)
    with st.sidebar:
        st.caption(f"**{st.session_state['pdf_name']}**")
        st.caption(f"Indexed: {index['num_pages']} pages, {len(index['chunks'])} chunks")

# ---------- Main area ----------
st.title("Cover Check")
st.write(
    "Ask questions about an insurance policy. "
    "Answers come only from the document, with page citations."
)

# Temporary test page for step 2: type a search and see which chunks come back.
st.subheader("Retrieval test")
if index is None:
    st.info("Upload a policy PDF or click **Use sample policy** in the sidebar.")
elif not index["chunks"]:
    st.warning("No text found in this PDF. It may be a scanned image.")
else:
    query = st.text_input("Search the policy", placeholder="e.g. hail damage to my car")
    if query:
        for result in search(index, query):
            with st.container(border=True):
                st.markdown(
                    f"**Page {result['page']}** · `{result['id']}` · score {result['score']:.3f}"
                )
                st.write(result["text"])
