"""Cover Check - Streamlit UI.

Streamlit re-runs this whole file from top to bottom every time the user
clicks or types something. Anything we need to remember between runs goes
in st.session_state (a dictionary that survives re-runs).
"""

from pathlib import Path

import anthropic
import streamlit as st

from agent import run_agent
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
    pdf_hash = file_hash(pdf_bytes)
    index = build_index(pdf_hash, pdf_bytes)
    # A new policy means a fresh conversation.
    if st.session_state.get("chat_pdf_hash") != pdf_hash:
        st.session_state["chat_pdf_hash"] = pdf_hash
        st.session_state["messages"] = []
    with st.sidebar:
        st.caption(f"**{st.session_state['pdf_name']}**")
        st.caption(f"Indexed: {index['num_pages']} pages, {len(index['chunks'])} chunks")


@st.cache_resource
def get_client():
    """One Anthropic client for the whole app. The key comes from secrets, never the code."""
    return anthropic.Anthropic(api_key=st.secrets["ANTHROPIC_API_KEY"])


def show_answer(message):
    """Draw one assistant answer: text, then Sources and Agent steps expanders."""
    st.markdown(message["content"])
    if message.get("sources"):
        with st.expander("Sources"):
            for source in message["sources"]:
                st.markdown(f"**Page {source['page']}** · `{source['id']}`")
                st.caption(source["text"])
    if message.get("steps"):
        with st.expander("Agent steps"):
            for i, step in enumerate(message["steps"], start=1):
                st.markdown(f"{i}. {step}")


# ---------- Main area ----------
st.title("Cover Check")
st.write(
    "Ask questions about an insurance policy. "
    "Answers come only from the document, with page citations."
)

ask_tab, eval_tab, search_tab = st.tabs(["Ask", "Evaluation", "Search test"])

if index is None or not index["chunks"]:
    with ask_tab:
        if index is None:
            st.info("Upload a policy PDF or click **Use sample policy** in the sidebar.")
        else:
            st.warning("No text found in this PDF. It may be a scanned image.")
    st.stop()

with ask_tab:
    # Replay the conversation so far (Streamlit redraws everything on each rerun).
    for message in st.session_state["messages"]:
        with st.chat_message(message["role"]):
            if message["role"] == "assistant":
                show_answer(message)
            else:
                st.markdown(message["content"])

    question = st.chat_input("Ask about your cover, e.g. Am I covered for hail damage?")
    if question:
        st.session_state["messages"].append({"role": "user", "content": question})
        with st.chat_message("user"):
            st.markdown(question)
        with st.chat_message("assistant"):
            try:
                with st.spinner("Searching the policy..."):
                    result = run_agent(get_client(), index, question)
                message = {
                    "role": "assistant",
                    "content": result["answer"],
                    "sources": result["sources"],
                    "steps": result["steps"],
                }
                show_answer(message)
                st.session_state["messages"].append(message)
            except anthropic.APIError as error:
                st.error(f"Claude API error: {error}")

with eval_tab:
    st.info("The evaluation runner arrives in step 5.")

with search_tab:
    # Debug view: see exactly what retrieval returns for a query, without Claude.
    query = st.text_input("Search the policy", placeholder="e.g. hail damage to my car")
    if query:
        for result in search(index, query):
            with st.container(border=True):
                st.markdown(
                    f"**Page {result['page']}** · `{result['id']}` · score {result['score']:.3f}"
                )
                st.write(result["text"])
