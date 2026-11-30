"""Am I Covered (Cover Check) - Streamlit UI.

Streamlit re-runs this whole file from top to bottom every time the user
clicks or types something. Anything we need to remember between runs goes
in st.session_state (a dictionary that survives re-runs).
"""

from pathlib import Path

import anthropic
import streamlit as st

from agent import run_agent
from evaluate import latest_results, load_questions, run_eval, save_results, summarise
from highlight import escape_dollars, highlight, key_terms, link_citations
from ingest import build_index, file_hash
from retrieval import search
from style import apply_style

SAMPLE_POLICY = Path(__file__).parent / "data" / "sample_policy.pdf"
# Shown as tappable speech bubbles on the home screen, matched to the selected
# policy's type emoji. With no policy yet, the car questions go with the sample.
EXAMPLE_QUESTIONS = {
    "🚗": [
        "Am I covered for hail damage?",
        "My keys were stolen. Will you pay to replace them?",
        "Do I get a rental car if someone crashes into me?",
        "What if my 17 year old learner crashes my car?",
    ],
    "🏠": [
        "Am I covered if a storm damages my roof?",
        "Is flood damage covered?",
        "Are my belongings covered if I'm burgled?",
        "Will you pay for somewhere to stay if my home is unliveable?",
    ],
    "🩺": [
        "What's the waiting period for pre-existing conditions?",
        "Am I covered for dental and optical?",
        "Is pregnancy and birth covered?",
        "Do I have to pay an excess for a hospital stay?",
    ],
    "🐶": [
        "Is my pet covered if they're hit by a car?",
        "Are routine vet check-ups and vaccinations covered?",
        "What's the waiting period for illness?",
        "Are pre-existing conditions excluded?",
    ],
    "✈️": [
        "Am I covered if my flight is cancelled?",
        "What if my luggage is lost or stolen?",
        "Am I covered for medical treatment overseas?",
        "Are adventure activities like skiing covered?",
    ],
    "❤️": [
        "Who gets paid if I die?",
        "Are there any exclusions for suicide or self-harm?",
        "Is a terminal illness covered?",
        "When can the insurer refuse to pay?",
    ],
    "🏢": [
        "Am I covered if a customer is injured at my premises?",
        "Is loss of income covered if I can't trade?",
        "Are my business tools and equipment covered?",
        "Is cyber attack or data breach covered?",
    ],
    "📄": [
        "What does this policy cover?",
        "What isn't covered?",
        "How do I make a claim?",
        "Can I cancel and get a refund?",
    ],
}
# Emoji picker options for the type of insurance.
POLICY_TYPES = {
    "🚗": "Car", "🏠": "Home", "🩺": "Health", "🐶": "Pet",
    "✈️": "Travel", "❤️": "Life", "🏢": "Business", "📄": "Other",
}
GRADE_LABELS = {
    "correct": "✅ Correct",
    "partial": "🟡 Partial",
    "incorrect": "❌ Incorrect",
    "hallucinated": "⚠️ Hallucinated",
    "error": "⛔ Error",
}

st.set_page_config(page_title="Am I Covered?", page_icon="🛡️", layout="centered")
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
        with st.container(key="brand_gate"):
            st.title("Am I Covered?")
        st.write("This demo is password protected.")
    entered = st.text_input("Password", type="password")
    if entered == expected:
        st.session_state["authenticated"] = True
        st.rerun()  # re-run so the real app shows straight away
    elif entered:
        st.error("Incorrect password.")
    st.stop()  # nothing below this line runs until the password is right


# ---------- Policies: several can be uploaded; one is "active" at a time ----------
# st.session_state["policies"] maps an id to {"pdf_bytes", "num_pages", "num_chunks", "messages"}.
# Each policy's emoji and title live in widget state (keys emoji_<id> and title_<id>),
# so the sidebar picker and text box edit them directly.

def guess_type(filename):
    """Pick a starting emoji from the file name; the user can change it."""
    name = filename.lower()
    for words, emoji in [
        (("car", "motor", "vehicle"), "🚗"), (("home", "house", "contents", "building"), "🏠"),
        (("health", "hospital", "medical"), "🩺"), (("pet", "dog", "cat"), "🐶"),
        (("travel",), "✈️"), (("life",), "❤️"), (("business",), "🏢"),
    ]:
        if any(word in name for word in words):
            return emoji
    return "📄"


def add_policy(pdf_bytes, title, emoji):
    """Index a new policy and make it the active one. Re-adding the same file just selects it."""
    pdf_hash = file_hash(pdf_bytes)
    policy_id = pdf_hash[:10]
    if policy_id not in st.session_state["policies"]:
        index = build_index(pdf_hash, pdf_bytes)
        st.session_state["policies"][policy_id] = {
            "pdf_bytes": pdf_bytes,
            "num_pages": index["num_pages"],
            "num_chunks": len(index["chunks"]),
            "messages": [],
        }
        st.session_state[f"emoji_{policy_id}"] = emoji
        st.session_state[f"title_{policy_id}"] = title
    st.session_state["active_id"] = policy_id


def add_sample_policy():
    if SAMPLE_POLICY.exists():
        add_policy(SAMPLE_POLICY.read_bytes(), "Sample car policy", "🚗")
    else:
        st.error("No sample policy found at data/sample_policy.pdf.")


def remove_policy(policy_id):
    del st.session_state["policies"][policy_id]
    if st.session_state.get("active_id") == policy_id:
        st.session_state["active_id"] = next(iter(st.session_state["policies"]), None)


def policy_label(policy_id):
    emoji = st.session_state.get(f"emoji_{policy_id}") or "📄"
    title = st.session_state.get(f"title_{policy_id}") or "Untitled policy"
    return f"{emoji} {title}"


def policy_card(policy_id, policy, is_active):
    """One sidebar card: emoji picker, editable title, upload status, and select/remove."""
    key = f"policy_active_{policy_id}" if is_active else f"policy_{policy_id}"
    with st.container(border=True, key=key):
        emoji_col, title_col = st.columns([1, 3], vertical_alignment="center", gap="small")
        with emoji_col:
            with st.popover(st.session_state.get(f"emoji_{policy_id}") or "📄", help="Type of insurance"):
                st.pills(
                    "Type of insurance",
                    options=list(POLICY_TYPES),
                    format_func=lambda emoji: f"{emoji} {POLICY_TYPES[emoji]}",
                    key=f"emoji_{policy_id}",
                )
        with title_col:
            st.text_input("Title", key=f"title_{policy_id}", label_visibility="collapsed",
                          placeholder="Name this policy")
        st.caption(f":material/check_circle: Uploaded · {policy['num_pages']} pages")
        select_col, file_col, remove_col = st.columns([4, 3, 4], vertical_alignment="center", gap="small")
        # Saves the original PDF; most browsers then open it from the downloads bar.
        # on_click="ignore" stops Streamlit rerunning the whole app on click.
        title = st.session_state.get(f"title_{policy_id}") or "policy"
        file_col.download_button(
            ":material/download:", data=policy["pdf_bytes"], file_name=f"{title}.pdf", mime="application/pdf",
            type="tertiary", on_click="ignore",
            key=f"file_{policy_id}", help="Download the original PDF",
        )
        if is_active:
            select_col.markdown(":gray-badge[Selected]")
        elif select_col.button("Select", key=f"select_{policy_id}", type="tertiary", help="Ask questions about this policy"):
            st.session_state["active_id"] = policy_id
            st.rerun()
        if remove_col.button("Remove", key=f"remove_{policy_id}", type="tertiary"):
            remove_policy(policy_id)
            st.rerun()


@st.cache_resource
def get_client():
    """One Anthropic client for the whole app. The key comes from secrets, never the code."""
    return anthropic.Anthropic(api_key=st.secrets["ANTHROPIC_API_KEY"])


def show_hero(has_policy, policy_emoji):
    """The home screen: speech-bubble example questions and a big serif headline.

    The questions match the policy's type (car, home, pet...). Tapping a bubble
    asks that question. With no policy chosen yet, it loads the sample policy first.
    """
    examples = EXAMPLE_QUESTIONS.get(policy_emoji, EXAMPLE_QUESTIONS["📄"])
    with st.container(key="bubbles"):
        for i, example in enumerate(examples):
            if st.button(example, key=f"bubble_{i}"):
                if not has_policy:
                    add_sample_policy()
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
            add_sample_policy()
            st.rerun()
        st.caption("Or upload your own policy PDFs in the sidebar.", text_alignment="center")


def show_answer(message, message_id):
    """Draw one answer: text with clickable page citations, then Sources and Agent steps.

    Question words are highlighted only in the Sources, where they show the exact
    policy wording that matched. Each citation like (p. 18) links to its passage.
    """
    sources = message.get("sources", [])
    source_pages = {s["page"] for s in sources}
    st.markdown(link_citations(message["content"], message_id, source_pages))
    if sources:
        pages = sorted(source_pages)
        label = f"Sources · page{'s' if len(pages) > 1 else ''} {', '.join(map(str, pages))}"
        with st.expander(label, icon=":material/menu_book:", key=f"sources_{message_id}"):
            for page in pages:
                with st.container(key=f"cite_{message_id}_{page}"):
                    st.markdown(f":gray-badge[Page {page}]")
                    for source in sources:
                        if source["page"] == page:
                            st.markdown(highlight(source["text"], message.get("terms", [])))
    if message.get("steps"):
        with st.expander("Agent steps", icon=":material/route:", key=f"steps_{message_id}"):
            for i, step in enumerate(message["steps"], start=1):
                st.markdown(f"{i}. {escape_dollars(step)}")


password_gate()
st.session_state.setdefault("policies", {})
st.session_state.setdefault("seen_uploads", set())

# ---------- Sidebar: your policies ----------
with st.sidebar:
    with st.container(key="brand_sidebar"):
        st.title("Am I Covered?")
    st.caption(
        "Ask questions about your insurance policies. "
        "Answers come only from the documents, with page citations."
    )
    st.space("small")

    uploads = st.file_uploader("Add policy PDFs", type="pdf", accept_multiple_files=True)
    # The uploader returns every file on every rerun, so only add ones we haven't seen.
    for upload in uploads or []:
        if upload.file_id not in st.session_state["seen_uploads"]:
            st.session_state["seen_uploads"].add(upload.file_id)
            add_policy(upload.getvalue(), Path(upload.name).stem, guess_type(upload.name))

    if not st.session_state["policies"]:
        if st.button("Use sample policy", width="stretch"):
            add_sample_policy()
            st.rerun()
    else:
        st.markdown(f"**Your policies** · {len(st.session_state['policies'])}")
        for policy_id, policy in list(st.session_state["policies"].items()):
            policy_card(policy_id, policy, policy_id == st.session_state.get("active_id"))
        sample_id = file_hash(SAMPLE_POLICY.read_bytes())[:10] if SAMPLE_POLICY.exists() else None
        if sample_id and sample_id not in st.session_state["policies"]:
            if st.button("Add sample policy", type="tertiary", icon=":material/add:"):
                add_sample_policy()
                st.rerun()

    st.space("medium")
    st.caption("General information about the documents, not advice.")

# The active policy, its index (cached by file hash) and its conversation.
active_id = st.session_state.get("active_id")
active = st.session_state["policies"].get(active_id)
index = build_index(file_hash(active["pdf_bytes"]), active["pdf_bytes"]) if active else None
has_policy = index is not None and bool(index["chunks"])

# ---------- Main area ----------
ask_tab, eval_tab, search_tab = st.tabs(["Ask", "Evaluation", "Retrieval debug"])

with ask_tab:
    messages = active["messages"] if active else []
    pending = st.session_state.pop("pending_question", None)
    if active:
        with st.container(key="active_policy"):
            st.markdown(f":gray-badge[{policy_label(active_id)}]")
    if not messages and not pending:
        # No policy yet: show car questions, since tapping one loads the sample car policy.
        emoji = st.session_state.get(f"emoji_{active_id}") if active else "🚗"
        show_hero(has_policy, emoji)
    if index is not None and not index["chunks"]:
        st.warning("No text found in this PDF. It may be a scanned image.")

    # Replay the conversation so far (Streamlit redraws everything on each rerun).
    for i, message in enumerate(messages):
        with st.chat_message(message["role"]):
            if message["role"] == "assistant":
                show_answer(message, i)
            else:
                st.markdown(escape_dollars(message["content"]))

    if has_policy:
        if messages and st.button("Clear conversation", type="tertiary", icon=":material/refresh:"):
            messages.clear()
            st.rerun()
        typed = st.chat_input("Ask about your cover…")
        question = typed or pending
        if question:
            messages.append({"role": "user", "content": question})
            with st.chat_message("user"):
                st.markdown(escape_dollars(question))
            with st.chat_message("assistant"):
                try:
                    with st.spinner("Reading your policy…"):
                        result = run_agent(get_client(), index, question)
                    messages.append({
                        "role": "assistant",
                        "content": result["answer"],
                        "sources": result["sources"],
                        "steps": result["steps"],
                        "terms": key_terms(question),
                    })
                    st.rerun()  # redraw from the saved history
                except anthropic.APIError as error:
                    messages.pop()  # drop the unanswered question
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
