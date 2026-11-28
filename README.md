# Cover Check

**Ask questions about an insurance policy and get answers only from the document, with page citations.**

Live demo: https://cover-check.streamlit.app (password protected)

Cover Check is a small prototype of an AI agent for insurance customers. You upload a policy PDF (a Product Disclosure Statement) or use the sample policy, then ask questions like *"Am I covered for hail damage?"* A Claude agent searches the policy, answers in plain English, cites the printed page for every fact, and says *"The policy doesn't answer this question."* rather than guessing. A built-in evaluation tab measures how often it gets things right and records how it fails.

It's built to show three things: **retrieval (RAG)**, **tool calling in an agent loop**, and **evaluation**.

![Screenshot of Cover Check](docs/screenshot.png)
<!-- TODO: add a screenshot at docs/screenshot.png -->

---

## How it works

```
PDF ──► ingest ──► chunks + embeddings (in memory)
                          │
Question ──► Claude agent ──► search_policy tool ──► top 5 chunks ──┐
                  ▲                                                  │
                  └──────────── results (up to 4 searches) ◄─────────┘
                  │
                  ▼
        Answer with (p. N) citations + Sources + Agent steps
```

1. **Ingest** ([ingest.py](ingest.py)). PyMuPDF extracts text page by page. Many PDSs are saved as two-page spreads, so landscape pages are split down the middle and numbered as **printed** pages. Text is cut into ~800-character chunks with ~150 characters of overlap, never mid-word. Each chunk is embedded locally with `BAAI/bge-small-en-v1.5` (fastembed), with no external vector database. Indexes are cached by file hash.
2. **Retrieve** ([retrieval.py](retrieval.py)). The question is embedded and compared with every chunk using cosine similarity (one numpy dot product), and the top 5 chunks are returned with their page numbers.
3. **Agent** ([agent.py](agent.py)). Claude (`claude-sonnet-5-5`) gets one tool, `search_policy(query)`, and a system prompt that says to answer only from search results, cite pages, and check exclusions and excesses. A plain-Python loop runs Claude's searches and sends the results back until it answers. Guard rails in code:
   - **Search first:** an answer given without any search is rejected once and Claude is told to search.
   - **Maximum 4 searches:** after that the tool is switched off (`tool_choice: none`) so Claude must answer with what it has.
   - **Citation check:** any cited page that never appeared in the search results is flagged as a likely hallucination.
4. **Evaluate** ([evaluate.py](evaluate.py)). Each question in [eval/questions.json](eval/questions.json) goes through the same agent. A separate Claude call (LLM-as-judge, using structured JSON output) grades the answer as `correct`, `partial`, `incorrect` or `hallucinated`. A plain code check confirms whether an expected page was cited. Every run is saved to `eval/results/`.

**In the app:** you can upload several policies, give each a type emoji (🚗 🏠 🩺 🐶 …) and a title, and keep a separate conversation for each. Every page citation in an answer, like (p. 18), is a link that opens the Sources and jumps to that passage, where the question's words are highlighted in the policy text.

No LangChain or other frameworks: just Python, the `anthropic` SDK, Streamlit, PyMuPDF, fastembed and numpy.

## Evaluation results

| Run | Questions | Correct | Partial | Incorrect | Hallucinated | Right page cited |
|---|---|---|---|---|---|---|
| Template set (3 questions: answerable, unanswerable, tricky) | 3 | 3 | 0 | 0 | 0 | 2 / 2 |
| Full test set (10 answerable, 5 unanswerable, 5 tricky) | 20 | 20 | 0 | 0 | 0 | 15 / 15 |

The judge's score isn't the whole story. Plain code checks on the same run found two failures it missed: answers average ~180 words (max 336) despite the "keep it short" rule, and 1 of 5 unanswerable questions didn't use the required "doesn't answer" phrase. A perfect score also suggests the questions are too easy. See [docs/failures.md](docs/failures.md).

The test set mixes three question types: **answerable** (the policy states the answer), **unanswerable** (the policy is silent, so the app must say so) and **tricky** (an exclusion or condition changes the answer). Each failure is logged in [docs/failures.md](docs/failures.md) with its likely cause, the fix tried and the result.

## Known failure modes

- **Two-page spread PDFs gave wrong citations.** Citations initially used PDF page numbers, but each PDF page held two printed pages, so every citation was off. It was fixed by splitting spreads and checked against the printed footers: 46 / 46 pages match.
- **Chunk boundaries can split a sentence.** In one answer Claude reported a passage about the Under 25 excess "was cut off". It was honest about it, but the full condition was lost.
- **Generic questions can surface exclusion pages first.** For example, "is flood covered" retrieves the general exclusions pages alongside the cover section. The agent compensates by searching more than once.
- **Answers run longer than "short".** Answers average ~180 words because the model lists every related excess and exclusion. The LLM judge doesn't penalise this, so it only showed up in a word-count check.
- **Partly answerable questions skip the required phrase.** For "how much is my premium?", the PDS explains how premiums are set but gives no figure, so the app explained that instead of saying "The policy doesn't answer this question."
- **No follow-up memory.** Each question is answered on its own, so "what about flood?" after a hail question has no context.
- **Text-only.** Scanned PDFs with no text layer can't be indexed, and tables come out as flattened text.
- **Dollar amounts live elsewhere.** A PDS often says the excess is "shown on your policy details document", so the app can't give the figure. This is correct behaviour, but it can feel unhelpful.

## What I'd do next with more time

- **Improve chunking:** return neighbouring chunks with each hit, and split on headings and bullet lists instead of a fixed size. Measure each change on the eval.
- **Hybrid search:** combine embeddings with keyword search (BM25), so exact terms like "Under 25 Driver excess" always match.
- **A bigger, harder test set:** more tricky questions, questions from real customer language, and a second policy to check it generalises. Check the judge against my own grading of a sample.
- **Conversation memory:** pass recent turns to the agent so follow-up questions work, with its own eval questions.
- **Cost and latency tracking:** log tokens and time per answer in the eval results, and try lower effort settings.
- **Handle tables and scanned PDFs:** use table-aware extraction and OCR.

## Run it locally

Requires Python 3.11+.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Create `.streamlit/secrets.toml`. It's in `.gitignore`, so it's never committed:

```toml
ANTHROPIC_API_KEY = "sk-ant-..."
APP_PASSWORD = "choose-a-password"   # optional; remove to skip the password screen
```

Then:

```bash
streamlit run app.py      # the app
python evaluate.py        # run the test set from the command line
```

Settings such as the model, chunk size, top-k and max searches are in [config.py](config.py).

## Project layout

```
app.py              Streamlit UI: sidebar, Ask, Evaluation and Retrieval debug tabs
config.py           Model ID, chunk size, top_k, max agent steps
ingest.py           PDF -> printed pages -> chunks -> embeddings
retrieval.py        search(index, query, top_k) -> best chunks with page and score
agent.py            Claude agent loop with the search_policy tool
evaluate.py         Runs the test set, grades with an LLM judge, saves CSV
eval/questions.json Test questions
eval/results/       One timestamped CSV per eval run
docs/failures.md    Failure log
```

Sample policy: Allianz Comprehensive Car Insurance PDS (publicly available), used for testing only. This app gives general information about a document, not advice.
