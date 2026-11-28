"""Highlight the important words from a question wherever text is shown.

"Am I covered for hail damage?" -> key terms: covered, hail, damage.
Those words (and simple variants like "cover", "damaged") are then wrapped in
Streamlit's highlight markup when the answer and sources are displayed.
"""

import re

# Common words that carry no meaning for search, so we never highlight them.
STOP_WORDS = {
    "a", "about", "after", "am", "an", "and", "any", "are", "as", "at", "be", "been",
    "but", "by", "can", "could", "did", "do", "does", "for", "from", "get", "got",
    "had", "has", "have", "how", "i", "i'd", "i'm", "if", "in", "is", "it", "it's",
    "its", "just", "me", "my", "of", "on", "or", "our", "out", "so", "than", "that",
    "the", "their", "them", "then", "there", "they", "this", "to", "up", "us", "was",
    "we", "what", "when", "where", "which", "while", "who", "why", "will", "with",
    "would", "you", "your", "were", "need", "happen", "year", "years", "old",
    # Words on nearly every page of a car policy: highlighting them would just be noise.
    "policy", "car", "cars", "pay", "under", "insurance", "allianz",
}
SUFFIXES = ("ing", "ed", "es", "en", "s")


def key_terms(question):
    """Pick out the meaningful words in a question, e.g. ['covered', 'hail', 'damage']."""
    words = re.findall(r"[a-z0-9']+", question.lower())
    terms = []
    for word in words:
        if word in STOP_WORDS or len(word) < 3 or word in terms:
            continue
        terms.append(word)
    return terms


def stem(word):
    """Chop a common ending off so variants match: 'stolen' -> 'stol', 'covered' -> 'cover'."""
    for suffix in SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            return word[: -len(suffix)]
    return word


def escape_dollars(text):
    """Streamlit treats $...$ as maths formatting, so '$500 ... $2,000' would render wrongly."""
    return text.replace("$", "\\$")


def link_citations(answer, message_id, source_pages):
    """Turn '(p. 23)' into a clickable link to that page's passage in this answer's Sources.

    Only pages that have a source passage get a link. The link target looks
    like '#cite-3-23' (message 3, page 23); a small script in style.py opens
    the Sources section and scrolls to it.
    """
    def link_numbers(match):
        return re.sub(
            r"\d+",
            lambda n: f"[{n.group(0)}](#cite-{message_id}-{n.group(0)})" if int(n.group(0)) in source_pages else n.group(0),
            match.group(0),
        )

    return re.sub(r"\(pp?\.[^)]*\)", link_numbers, escape_dollars(answer))


def highlight(text, terms):
    """Return `text` with every match of `terms` wrapped in a highlight, ready for st.markdown."""
    text = escape_dollars(text)
    if not terms:
        return text
    stems = sorted({stem(t) for t in terms}, key=len, reverse=True)  # longest first
    # A stem plus up to 3 more letters, starting at a word boundary: 'cover' matches 'covered'.
    pattern = re.compile(r"\b(?:" + "|".join(re.escape(s) for s in stems) + r")\w{0,3}\b", re.IGNORECASE)
    return pattern.sub(lambda match: f":yellow-background[**{match.group(0)}**]", text)
