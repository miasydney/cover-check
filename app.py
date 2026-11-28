"""Cover Check - Streamlit UI.

Streamlit re-runs this whole file from top to bottom every time the user
clicks or types something. Anything we need to remember between runs goes
in st.session_state (a dictionary that survives re-runs).
"""

import streamlit as st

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

st.title("Cover Check")
st.write(
    "Ask questions about an insurance policy. "
    "Answers come only from the document, with page citations."
)

if "ANTHROPIC_API_KEY" in st.secrets:
    st.success("API key found. Setup is working.")
else:
    st.warning("No ANTHROPIC_API_KEY in secrets yet.")
