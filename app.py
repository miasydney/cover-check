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
from style import apply_style

SAMPLE_POLICY = Path(__file__).parent / "data" / "sample_policy.pdf"
SAMPLE_NAME = "Sample: Comprehensive car insurance PDS"
# Shown as tappable speech bubbles on the home screen.
EXAMPLE_QUESTIONS = [
    "Am I covered for hail damage?",
    "My keys were stolen. Will you pay to replace them?",
    "Do I get a rental car if someone crashes into me?",
    "What if my 17 year old learner crashes my car?",
]
GRADE_LABELS = {
    "correct": "✅ Correct",
    "partial": "🟡 Partial",
    "incorrect": "❌ Incorrect",
    "hallucinated": "⚠️ Hallucinated",
    "error": "⛔ Error",
}

st.set_page_config(page_title="Cover Check", page_icon="🛡️", layout="centered")
apply_style()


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

    with st.container(key="hero"):
        st.title("Cover Check")
        st.write("This demo is password protected.")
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


def use_sample_policy():
    if SAMPLE_POLICY.exists():
        select_policy(SAMPLE_POLICY.read_bytes(), SAMPLE_NAME)
    else:
        st.error("No sample policy found at data/sample_policy.pdf.")


@st.cache_resource
def get_client():
    """One Anthropic client for the whole app. The key comes from secrets, never the code."""
    return anthropic.Anthropic(api_key=st.secrets["ANTHROPIC_API_KEY"])


def show_hero(has_policy):
    """The home screen: speech-bubble example questions and a big serif headline.

    Tapping a bubble asks that question. With no policy chosen yet, it loads
    the sample policy first.
    """
    with st.container(key="bubbles"):
        for i, example in enumerate(EXAMPLE_QUESTIONS):
            if st.button(example, key=f"bubble_{i}"):
                if not has_policy:
                    use_sample_policy()
                st.session_state["pending_question"] = example
                st.rerun()

    with st.container(key="hero"):
        if has_policy:
            st.title("What would you like to know?")
            st.write("Tap a question above, or type your own below.")
        else:
            st.title("Know exactly what your policy covers.")
            st.write("Answers come only from your policy document, with the page for every fact.")
    if not has_policy:
        if st.button("Try it with a sample policy", type="primary", width="stretch"):
            use_sample_policy()
            st.rerun()
        st.caption("Or upload your own policy PDF in the sidebar.", text_alignment="center")


def show_answer(message):
    """Draw one assistant answer: highlighted text, then Sources and Agent steps."""
    terms = message.get("terms", [])
    st.markdown(highlight(message["content"], terms))
    if message.get("sources"):
        pages = sorted({s["page"] for s in message["sources"]})
        label = f"Sources · page{'s' if len(pages) > 1 else ''} {', '.join(map(str, pages))}"
        with st.expander(label, icon=":material/menu_book:"):
            for source in message["sources"]:
                st.markdown(f":gray-badge[Page {source['page']}]")
                st.markdown(highlight(source["text"], terms))
    if message.get("steps"):
        with st.expander("Agent steps", icon=":material/route:"):
            for i, step in enumerate(message["steps"], start=1):
                st.markdown(f"{i}. {escape_dollars(step)}")


password_gate()
st.session_state.setdefault("messages", [])

# ---------- Sidebar: about + choose a policy ----------
with st.sidebar:
    st.title("Cover Check")
    st.caption(
        "Ask questions about an insurance policy. "
        "Answers come only from the document, with page citations."
    )
    st.space("small")

    uploaded = st.file_uploader("Upload a policy PDF", type="pdf")
    # The uploader returns the same file on every rerun, so only act when it's a new file.
    if uploaded is not None and uploaded.file_id != st.session_state.get("upload_id"):
        st.session_state["upload_id"] = uploaded.file_id
        select_policy(uploaded.getvalue(), uploaded.name)

    if st.button("Use sample policy", width="stretch"):
        use_sample_policy()

# Build (or fetch from cache) the index for whichever PDF is selected.
index = None
if "pdf_bytes" in st.session_state:
    pdf_bytes = st.session_state["pdf_bytes"]
    index = build_index(file_hash(pdf_bytes), pdf_bytes)
    with st.sidebar:
        st.space("small")
        with st.container(border=True):
            st.markdown(f"**{st.session_state['pdf_name']}**")
            st.caption(f"Indexed {index['num_pages']} pages · {len(index['chunks'])} chunks")
        if st.session_state["messages"] and st.button("Clear conversation", width="stretch", type="tertiary"):
            st.session_state["messages"] = []
            st.rerun()

with st.sidebar:
    st.space("medium")
    st.caption("General information about the document, not advice.")

has_policy = index is not None and bool(index["chunks"])

# ---------- Main area ----------
ask_tab, eval_tab, search_tab = st.tabs(["Ask", "Evaluation", "Retrieval debug"])

with ask_tab:
    pending = st.session_state.pop("pending_question", None)
    if not st.session_state["messages"] and not pending:
        show_hero(has_policy)
    if index is not None and not index["chunks"]:
        st.warning("No text found in this PDF. It may be a scanned image.")

    # Replay the conversation so far (Streamlit redraws everything on each rerun).
    for message in st.session_state["messages"]:
        with st.chat_message(message["role"]):
            if message["role"] == "assistant":
                show_answer(message)
            else:
                st.markdown(escape_dollars(message["content"]))

    if has_policy:
        typed = st.chat_input("Ask about your cover…")
        question = typed or pending
        if question:
            st.session_state["messages"].append({"role": "user", "content": question})
            with st.chat_message("user"):
                st.markdown(escape_dollars(question))
            with st.chat_message("assistant"):
                try:
                    with st.spinner("Reading your policy…"):
                        result = run_agent(get_client(), index, question)
                    st.session_state["messages"].append({
                        "role": "assistant",
                        "content": result["answer"],
                        "sources": result["sources"],
                        "steps": result["steps"],
                        "terms": key_terms(question),
                    })
                    st.rerun()  # redraw from the saved history
                except anthropic.APIError as error:
                    st.session_state["messages"].pop()  # drop the unanswered question
                    st.error(f"Claude API error: {error}")

with eval_tab:
    # The test questions are written for the sample policy, so the eval always uses it.
    questions = load_questions()
    st.header("Evaluation")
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
        grades = [r["grade"] for r in rows]
        page_rows = [r for r in rows if r["page_match"] != "n/a"]
        page_hits = sum(r["page_match"] == "yes" for r in page_rows)
        cols = st.columns(4)
        cols[0].metric("Correct", f"{grades.count('correct')} / {len(rows)}")
        cols[1].metric("Partial", grades.count("partial"))
        cols[2].metric("Hallucinated", grades.count("hallucinated"))
        cols[3].metric("Right page", f"{page_hits} / {len(page_rows)}")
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

with search_tab:
    # Debug view: see exactly what retrieval returns for a query, without Claude.
    st.header("Retrieval debug")
    st.caption("See exactly which chunks retrieval returns for a query, before Claude sees them.")
    if not has_policy:
        st.info("Choose a policy first.")
    else:
        query = st.text_input("Search the policy", placeholder="e.g. hail damage to my car")
        if query:
            terms = key_terms(query)
            for result in search(index, query):
                with st.container(border=True):
                    st.markdown(
                        f":gray-badge[Page {result['page']}] :gray-badge[{result['id']}] "
                        f":gray-badge[score {result['score']:.3f}]"
                    )
                    st.markdown(highlight(result["text"], terms))
