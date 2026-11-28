"""Visual styling the theme file can't do: the warm gradient, speech bubbles, glass cards.

Streamlit gives elements stable CSS hooks: data-testid attributes, and a
`st-key-<key>` class on any element created with key="...". We style those.
"""

import streamlit as st

CSS = """
<style>
  @import url("https://fonts.googleapis.com/css2?family=Inter:wght@700&display=swap");

  /* The app name: a thick sans-serif wordmark (headings elsewhere stay serif) */
  [class*="st-key-brand_"] h1 {
    font-family: "Inter", sans-serif !important; font-weight: 700 !important; text-transform: uppercase;
    letter-spacing: -0.01em; line-height: 1.05;
  }
  /* Soft peach-to-mauve gradient behind the whole app */
  [data-testid="stApp"] {
    background:
      radial-gradient(ellipse 65% 60% at 0% 65%, rgba(236, 170, 145, 0.75), transparent 70%),
      radial-gradient(ellipse 70% 55% at 100% 100%, rgba(170, 120, 145, 0.65), transparent 70%),
      radial-gradient(ellipse 60% 40% at 60% 0%, rgba(255, 255, 255, 0.9), transparent 70%),
      linear-gradient(180deg, #F6F2F0 0%, #EADCDA 100%);
    background-attachment: fixed;
  }
  [data-testid="stHeader"], [data-testid="stBottom"] > div { background: transparent; }
  .block-container { padding-top: 4rem; max-width: 760px; }

  /* Frosted-glass sidebar */
  [data-testid="stSidebar"] { background: rgba(255, 255, 255, 0.45); backdrop-filter: blur(18px); }
  [data-testid="stSidebar"] h1 { font-size: 1.9rem; }

  /* Big centred serif headline for the hero */
  .st-key-hero, .st-key-hero h1, .st-key-hero p { text-align: center !important; }
  .st-key-hero h1 { font-size: 3rem; line-height: 1.15; letter-spacing: -0.01em; padding: 1rem 0 0.25rem; }
  .st-key-hero p { color: #5E5252; font-size: 1.05rem; }

  /* Example questions as white speech bubbles, staggered left and right */
  .st-key-bubbles { gap: 0.9rem; padding: 0.5rem 0 1.5rem; }
  [class*="st-key-bubble_"] { width: fit-content !important; max-width: 80%; }
  [class*="st-key-bubble_"] button {
    background: #FFFFFF; color: #1B1717; border: none; text-align: left;
    padding: 0.85rem 1.25rem; font-size: 1.05rem; font-weight: 400; line-height: 1.35;
    box-shadow: 0 6px 24px rgba(80, 40, 40, 0.08);
    border-radius: 22px 22px 22px 6px;
  }
  [class*="st-key-bubble_"] button p { font-size: 1.08rem; }
  [class*="st-key-bubble_"] button:hover { background: #FFFFFF; transform: translateY(-1px); color: #1B1717; }
  .st-key-bubble_1, .st-key-bubble_3 { margin-left: auto; }
  .st-key-bubble_1 button, .st-key-bubble_3 button { border-radius: 22px 22px 6px 22px; }
  .st-key-bubble_0 { margin-left: 4%; }
  .st-key-bubble_2 { margin-left: 0; }

  /* Chat: no avatars; the user's question is a right-aligned bubble, the answer a glass card */
  [data-testid="stChatMessageAvatarUser"], [data-testid="stChatMessageAvatarAssistant"] { display: none; }
  [data-testid="stChatMessage"] { padding: 0.9rem 1.2rem; background: transparent; }
  [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) {
    background: #FFFFFF; width: fit-content; max-width: 78%; margin-left: auto;
    border-radius: 22px 22px 6px 22px; box-shadow: 0 6px 24px rgba(80, 40, 40, 0.08);
  }
  [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarAssistant"]) {
    background: rgba(255, 255, 255, 0.72); backdrop-filter: blur(12px);
    border-radius: 22px 22px 22px 6px; box-shadow: 0 8px 30px rgba(80, 40, 40, 0.08);
  }
  [data-testid="stChatMessage"] [data-testid="stExpander"] details {
    background: rgba(251, 247, 245, 0.8); border: none;
  }

  /* Chat input as a pill */
  [data-testid="stChatInput"] { border-radius: 999px; box-shadow: 0 6px 24px rgba(80, 40, 40, 0.08); }

  /* Glass cards for metrics and bordered containers */
  [data-testid="stMetric"], [data-testid="stVerticalBlockBorderWrapper"] {
    background: rgba(255, 255, 255, 0.65); border-radius: 18px;
  }
  [data-testid="stMetric"] { padding: 0.8rem 1.1rem; }
  [data-testid="stMetricValue"] { font-family: "Newsreader", serif; }

  /* Page citations in answers: small clickable chips */
  a[href^="#cite-"] {
    display: inline-block; padding: 0 0.45em; margin: 0 0.05em; border-radius: 999px;
    background: #EFE3DF; color: #2A2424 !important; text-decoration: none !important;
    font-size: 0.82em; font-weight: 600; line-height: 1.5;
  }
  a[href^="#cite-"]:hover { background: #1B1717; color: #FFFFFF !important; }
  /* A source passage briefly glows when you jump to it */
  .cite-flash { box-shadow: 0 0 0 3px rgba(236, 170, 145, 0.9); border-radius: 12px; transition: box-shadow 0.3s; }

  /* Policy cards in the sidebar; the selected one gets a dark outline */
  [class*="st-key-policy_"] { background: rgba(255, 255, 255, 0.6); border-radius: 16px; }
  [class*="st-key-policy_active_"] { background: #FFFFFF; box-shadow: 0 0 0 1.5px #1B1717; }
  [class*="st-key-policy_"] [data-testid="stPopover"] button {
    padding: 0.25rem 0.55rem; min-height: 2.4rem; min-width: 2.9rem;
  }
  [class*="st-key-policy_"] [data-testid="stPopover"] button p { font-size: 1.35rem; line-height: 1; }

  /* The active policy chip above the chat */
  .st-key-active_policy [data-testid="stMarkdownContainer"] { text-align: center; }

  /* Quieter tabs */
  [data-testid="stTabs"] [role="tablist"] { justify-content: center; }
</style>
"""


# Clicking a citation like (p. 23): open that answer's Sources section, then scroll to
# the page-23 passage and make it glow. The link is '#cite-<message>-<page>'; the
# Sources expander has CSS class st-key-sources_<message>, and each passage
# st-key-cite_<message>_<page>. Registered once, however many times Streamlit reruns.
CITATION_SCRIPT = """
<script>
if (!window.coverCheckCitations) {
  window.coverCheckCitations = true;
  document.addEventListener("click", (event) => {
    const link = event.target.closest('a[href^="#cite-"]');
    if (!link) return;
    event.preventDefault();
    event.stopPropagation();
    const [, message, page] = link.getAttribute("href").match(/#cite-(\\d+)-(\\d+)/);
    const details = document.querySelector(`.st-key-sources_${message} details`);
    if (details && !details.open) details.querySelector("summary").click();
    setTimeout(() => {
      const passage = document.querySelector(`.st-key-cite_${message}_${page}`);
      if (!passage) return;
      passage.scrollIntoView({ behavior: "smooth", block: "center" });
      passage.classList.add("cite-flash");
      setTimeout(() => passage.classList.remove("cite-flash"), 1600);
    }, 300);
  }, true);
}
</script>
"""


def apply_style():
    st.html(CSS)
    st.html(CITATION_SCRIPT, unsafe_allow_javascript=True)
