"""Cover Check - Streamlit UI.

Streamlit re-runs this whole file from top to bottom every time the user
clicks or types something. Anything we need to remember between runs goes
in st.session_state (a dictionary that survives re-runs).
"""

from pathlib import Path

import anthropic
import streamlit as st

from agent import run_agent
from evaluate import latest_results, load_questions, run_eval, save_results, summarise
from ingest import build_index, file_hash
from retrieval import search

SAMPLE_POLICY = Path(__file__).parent / "data" / "sample_policy.pdf"
EXAMPLE_QUESTIONS = [
    "Am I covered for hail damage?",
    "What is the basic excess?",
    "Will I get a rental car after an accident?",
]

st.set_page_config(page_title="Cover Check", page_icon="🛡️", layout="centered")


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

    st.title("🛡️ Cover Check")
    entered = st.text_input("Password", type="password")
    if entered == expected:
        st.session_state["authenticated"] = True
        st.rerun()  # re-run so the real app shows straight away
    elif entered:
        st.error("Incorrect password.")
    st.stop()  # nothing below this line runs until the password is right


def select_policy(pdf_bytes, name):
    """Remember which policy is active. A new policy starts a fresh conversation."""
    st.session_state["pdf_bytes"] = pdf_bytes
    st.session_state["pdf_name"] = name
    st.session_state["messages"] = []


@st.cache_resource
def get_client():
    """One Anthropic client for the whole app. The key comes from secrets, never the code."""
    return anthropic.Anthropic(api_key=st.secrets["ANTHROPIC_API_KEY"])


def show_answer(message):
    """Draw one assistant answer: text, then Sources and Agent steps expanders."""
    st.markdown(message["content"])
    if message.get("sources"):
        with st.expander(f"Sources ({len(message['sources'])})"):
            for source in message["sources"]:
                st.markdown(f"**Page {source['page']}**")
                st.caption(source["text"])
    if message.get("steps"):
        with st.expander("Agent steps"):
            for i, step in enumerate(message["steps"], start=1):
                st.markdown(f"{i}. {step}")


password_gate()

# ---------- Sidebar: about + choose a policy ----------
with st.sidebar:
    st.title("🛡️ Cover Check")
    st.write(
        "Ask questions about an insurance policy. "
        "Answers come only from the document, with page citations."
    )
    st.divider()

    uploaded = st.file_uploader("Upload a policy PDF", type="pdf")
    # The uploader returns the same file on every rerun, so only act when it's a new file.
    if uploaded is not None and uploaded.file_id != st.session_state.get("upload_id"):
        st.session_state["upload_id"] = uploaded.file_id
        select_policy(uploaded.getvalue(), uploaded.name)

    if st.button("Use sample policy", width="stretch"):
        if SAMPLE_POLICY.exists():
            select_policy(SAMPLE_POLICY.read_bytes(), "Sample: Comprehensive car insurance PDS")
        else:
            st.error("No sample policy found at data/sample_policy.pdf.")

# Build (or fetch from cache) the index for whichever PDF is selected.
index = None
if "pdf_bytes" in st.session_state:
    pdf_bytes = st.session_state["pdf_bytes"]
    index = build_index(file_hash(pdf_bytes), pdf_bytes)
    with st.sidebar:
        st.divider()
        st.markdown(f"**Current policy**  \n{st.session_state['pdf_name']}")
        st.caption(f"Indexed: {index['num_pages']} pages, {len(index['chunks'])} chunks")

with st.sidebar:
    st.divider()
    st.caption("General information about the document, not advice.")

# ---------- Main area ----------
ask_tab, eval_tab, search_tab = st.tabs(["Ask", "Evaluation", "Retrieval debug"])

with eval_tab:
    # The test questions are written for the sample policy, so the eval always uses it.
    st.subheader("Evaluation")
    questions = load_questions()
    st.caption(
        f"Runs {len(questions)} test questions from eval/questions.json against the sample policy. "
        "A separate Claude call grades each answer against the expected answer."
    )
    if st.button("Run test set", type="primary"):
        sample_bytes = SAMPLE_POLICY.read_bytes()
        sample_index = build_index(file_hash(sample_bytes), sample_bytes)
        progress = st.progress(0.0, text="Starting...")
        rows = run_eval(
            get_client(), sample_index, questions,
            on_progress=lambda done, total: progress.progress(done / total, text=f"{done} / {total} questions"),
        )
        save_results(rows)
        progress.empty()

    rows, path = latest_results()
    if rows is None:
        st.info("No results yet. Click **Run test set**.")
    else:
        st.markdown(f"### {summarise(rows)}")
        st.caption(f"Results from {path.name}")
        table = [
            {
                "Question": r["question"],
                "Type": r["type"],
                "Expected answer": r["expected_answer"],
                "App answer": r["app_answer"],
                "Grade": r["grade"],
                "Why": r["reason"],
                "Pages expected": r["expected_pages"],
                "Pages cited": r["cited_pages"],
                "Right page?": r["page_match"],
            }
            for r in rows
        ]
        st.dataframe(table, hide_index=True)

if index is None or not index["chunks"]:
    with ask_tab:
        st.subheader("Start by choosing a policy")
        if index is None:
            st.write("Upload a policy PDF or click **Use sample policy** in the sidebar.")
        else:
            st.warning("No text found in this PDF. It may be a scanned image.")
    st.stop()

with ask_tab:
    # Example questions, shown until the conversation starts.
    example_clicked = None
    if not st.session_state["messages"]:
        st.subheader("Ask about your cover")
        st.caption("Try an example:")
        for column, example in zip(st.columns(3), EXAMPLE_QUESTIONS):
            if column.button(example, width="stretch"):
                example_clicked = example

    # Replay the conversation so far (Streamlit redraws everything on each rerun).
    for message in st.session_state["messages"]:
        with st.chat_message(message["role"]):
            if message["role"] == "assistant":
                show_answer(message)
            else:
                st.markdown(message["content"])

    typed = st.chat_input("Ask about your cover, e.g. Is flood damage covered?")
    question = typed or example_clicked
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
                st.session_state["messages"].append(message)
                st.rerun()  # redraw from the saved history, so example buttons disappear cleanly
            except anthropic.APIError as error:
                st.session_state["messages"].pop()  # drop the unanswered question
                st.error(f"Claude API error: {error}")

with search_tab:
    # Debug view: see exactly what retrieval returns for a query, without Claude.
    st.caption("See exactly which chunks retrieval returns for a query, before Claude sees them.")
    query = st.text_input("Search the policy", placeholder="e.g. hail damage to my car")
    if query:
        for result in search(index, query):
            with st.container(border=True):
                st.markdown(
                    f"**Page {result['page']}** · `{result['id']}` · score {result['score']:.3f}"
                )
                st.write(result["text"])
