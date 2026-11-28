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
from highlight import escape_dollars, highlight, key_terms
from ingest import build_index, file_hash
from retrieval import search

SAMPLE_POLICY = Path(__file__).parent / "data" / "sample_policy.pdf"
# Short button label -> the full question it sends.
EXAMPLE_QUESTIONS = {
    "Hail damage": "Am I covered for hail damage?",
    "Basic excess": "What is the basic excess?",
    "Rental car": "Will I get a rental car after an accident?",
}
EXAMPLE_ICONS = [":material/thunderstorm:", ":material/payments:", ":material/directions_car:"]
GRADE_LABELS = {
    "correct": "✅ Correct",
    "partial": "🟡 Partial",
    "incorrect": "❌ Incorrect",
    "hallucinated": "⚠️ Hallucinated",
    "error": "⛔ Error",
}

st.set_page_config(page_title="Cover Check", page_icon="🛡️", layout="centered")

# A little CSS for spacing and card styling that the theme settings can't do.
st.html("""
<style>
  .block-container { padding-top: 4rem; max-width: 860px; }
  [data-testid="stChatMessage"] { padding: 0.75rem 1rem; border-radius: 12px; }
  [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarAssistant"]) {
      background: #FFFFFF; border: 1px solid #E3E8EF;
  }
  [data-testid="stMetric"] { background: #F3F6FA; border-radius: 10px; padding: 0.75rem 1rem; }
  [data-testid="stSidebar"] h1 { font-size: 1.6rem; }
</style>
""")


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
    st.caption("This demo is password protected.")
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
    """Draw one assistant answer: highlighted text, then Sources and Agent steps."""
    terms = message.get("terms", [])
    st.markdown(highlight(message["content"], terms))
    if message.get("sources"):
        pages = sorted({s["page"] for s in message["sources"]})
        label = f"Sources · page{'s' if len(pages) > 1 else ''} {', '.join(map(str, pages))}"
        with st.expander(label, icon=":material/menu_book:"):
            for source in message["sources"]:
                with st.container(border=True):
                    st.markdown(f":blue-badge[Page {source['page']}]")
                    st.markdown(highlight(source["text"], terms))
    if message.get("steps"):
        with st.expander("Agent steps", icon=":material/route:"):
            for i, step in enumerate(message["steps"], start=1):
                st.markdown(f"{i}. {escape_dollars(step)}")


password_gate()

# ---------- Sidebar: about + choose a policy ----------
with st.sidebar:
    st.title("🛡️ Cover Check")
    st.caption(
        "Ask questions about an insurance policy. "
        "Answers come only from the document, with page citations."
    )
    st.space("small")

    st.markdown("**Choose a policy**")
    uploaded = st.file_uploader("Upload a policy PDF", type="pdf", label_visibility="collapsed")
    # The uploader returns the same file on every rerun, so only act when it's a new file.
    if uploaded is not None and uploaded.file_id != st.session_state.get("upload_id"):
        st.session_state["upload_id"] = uploaded.file_id
        select_policy(uploaded.getvalue(), uploaded.name)

    if st.button("Use sample policy", icon=":material/description:", width="stretch"):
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
        st.space("small")
        with st.container(border=True):
            st.markdown(f":material/check_circle: **{st.session_state['pdf_name']}**")
            st.caption(f"Indexed {index['num_pages']} pages · {len(index['chunks'])} chunks")
        if st.session_state.get("messages") and st.button(
            "Clear conversation", icon=":material/refresh:", width="stretch", type="tertiary"
        ):
            st.session_state["messages"] = []
            st.rerun()

with st.sidebar:
    st.space("medium")
    st.caption("General information about the document, not advice.")

# ---------- Main area ----------
ask_tab, eval_tab, search_tab = st.tabs(
    [":material/chat: Ask", ":material/fact_check: Evaluation", ":material/search: Retrieval debug"]
)

with eval_tab:
    # The test questions are written for the sample policy, so the eval always uses it.
    questions = load_questions()
    st.subheader("Evaluation")
    st.caption(
        f"Runs {len(questions)} test questions from eval/questions.json against the sample policy. "
        "A separate Claude call grades each answer against the expected answer."
    )
    if st.button("Run test set", type="primary", icon=":material/play_arrow:"):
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
        grades = [r["grade"] for r in rows]
        page_rows = [r for r in rows if r["page_match"] != "n/a"]
        page_hits = sum(r["page_match"] == "yes" for r in page_rows)
        cols = st.columns(4)
        cols[0].metric("Correct", f"{grades.count('correct')} / {len(rows)}")
        cols[1].metric("Partial", grades.count("partial"))
        cols[2].metric("Hallucinated", grades.count("hallucinated"))
        cols[3].metric("Right page cited", f"{page_hits} / {len(page_rows)}")
        st.caption(f"{summarise(rows)} · results from {path.name}")

        only_problems = st.toggle("Show only questions that weren't correct")
        table = [
            {
                "Grade": GRADE_LABELS.get(r["grade"], r["grade"]),
                "Type": r["type"],
                "Question": r["question"],
                "App answer": r["app_answer"],
                "Expected answer": r["expected_answer"],
                "Judge's reason": r["reason"],
                "Pages expected": r["expected_pages"],
                "Pages cited": r["cited_pages"],
                "Right page?": r["page_match"],
            }
            for r in rows
            if not only_problems or r["grade"] != "correct"
        ]
        if table:
            st.dataframe(
                table,
                hide_index=True,
                column_config={
                    "Grade": st.column_config.TextColumn(width=140),
                    "Question": st.column_config.TextColumn(width="medium"),
                    "App answer": st.column_config.TextColumn(width="large"),
                },
            )
        else:
            st.success("Every question was graded correct.")

if index is None or not index["chunks"]:
    with ask_tab:
        st.subheader("Ask questions about your insurance policy")
        st.write("Answers come only from the policy document, with the page for every fact.")
        steps = [
            (":material/upload_file:", "1. Choose a policy", "Upload a PDF, or use the sample car policy in the sidebar."),
            (":material/chat:", "2. Ask a question", "For example, *Am I covered for hail damage?*"),
            (":material/menu_book:", "3. Check the sources", "Every answer shows the policy text it came from."),
        ]
        for column, (icon, title, text) in zip(st.columns(3), steps):
            with column.container(border=True, height="stretch"):
                st.markdown(f"{icon} **{title}**")
                st.caption(text)
        if index is not None:
            st.warning("No text found in this PDF. It may be a scanned image.")
    st.stop()

with ask_tab:
    # Example questions, shown until the conversation starts.
    example_clicked = None
    if not st.session_state["messages"]:
        st.subheader("What would you like to know?")
        st.caption("Try an example, or type your own question below.")
        for column, icon, (label, full_question) in zip(st.columns(3), EXAMPLE_ICONS, EXAMPLE_QUESTIONS.items()):
            if column.button(label, icon=icon, help=full_question, width="stretch"):
                example_clicked = full_question

    # Replay the conversation so far (Streamlit redraws everything on each rerun).
    for message in st.session_state["messages"]:
        with st.chat_message(message["role"]):
            if message["role"] == "assistant":
                show_answer(message)
            else:
                st.markdown(escape_dollars(message["content"]))

    typed = st.chat_input("Ask about your cover, e.g. Is flood damage covered?")
    question = typed or example_clicked
    if question:
        st.session_state["messages"].append({"role": "user", "content": question})
        with st.chat_message("user"):
            st.markdown(escape_dollars(question))
        with st.chat_message("assistant"):
            try:
                with st.spinner("Searching the policy..."):
                    result = run_agent(get_client(), index, question)
                message = {
                    "role": "assistant",
                    "content": result["answer"],
                    "sources": result["sources"],
                    "steps": result["steps"],
                    "terms": key_terms(question),
                }
                st.session_state["messages"].append(message)
                st.rerun()  # redraw from the saved history, so example buttons disappear cleanly
            except anthropic.APIError as error:
                st.session_state["messages"].pop()  # drop the unanswered question
                st.error(f"Claude API error: {error}")

with search_tab:
    # Debug view: see exactly what retrieval returns for a query, without Claude.
    st.subheader("Retrieval debug")
    st.caption("See exactly which chunks retrieval returns for a query, before Claude sees them.")
    query = st.text_input("Search the policy", placeholder="e.g. hail damage to my car")
    if query:
        terms = key_terms(query)
        for result in search(index, query):
            with st.container(border=True):
                st.markdown(
                    f":blue-badge[Page {result['page']}] :gray-badge[{result['id']}] "
                    f":gray-badge[score {result['score']:.3f}]"
                )
                st.markdown(highlight(result["text"], terms))
