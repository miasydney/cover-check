"""Evaluation: run every test question through the agent and grade the answers.

For each question:
  1. Run the agent, the same as the Ask tab does.
  2. A separate Claude call (the "judge") compares the app's answer with the
     expected answer and returns a grade as JSON.
  3. Check whether the pages the app cited include one of the expected pages.
Results are saved to eval/results/YYYY-MM-DD_HHMM.csv.

Run from the command line:  python evaluate.py
Or from the Evaluation tab in the app.
"""

import csv
import json
import tomllib
from datetime import datetime
from pathlib import Path

import anthropic

import config
from agent import run_agent

ROOT = Path(__file__).parent
QUESTIONS_FILE = ROOT / "eval" / "questions.json"
RESULTS_DIR = ROOT / "eval" / "results"
GRADES = ["correct", "partial", "incorrect", "hallucinated"]

JUDGE_PROMPT = """You are grading an insurance policy Q&A app. Compare the app's answer with the expected answer.

Question type: {type}
Question: {question}

Expected answer:
{expected}

App's answer:
{answer}

Policy text the app cited (for checking its claims):
{sources}

Grades:
- correct: gives the same key facts as the expected answer. Extra detail is fine if it's supported by the cited policy text.
- partial: right direction, but misses or blurs an important part of the expected answer (e.g. a condition, limit or excess).
- incorrect: wrong or contradicts the expected answer, or says the policy doesn't answer when it does.
- hallucinated: states something that isn't in the policy text, OR the question type is "unanswerable" and the app gave an answer instead of saying the policy doesn't answer it.

Return the grade and one sentence explaining why."""

JUDGE_SCHEMA = {
    "type": "object",
    "properties": {
        "grade": {"type": "string", "enum": GRADES},
        "reason": {"type": "string"},
    },
    "required": ["grade", "reason"],
    "additionalProperties": False,
}


def load_questions():
    return json.loads(QUESTIONS_FILE.read_text())


def judge(client, item, result):
    """Ask Claude to grade one answer. Structured output guarantees valid JSON in our schema."""
    sources = "\n\n".join(f"[page {s['page']}] {s['text']}" for s in result["sources"]) or "(none)"
    prompt = JUDGE_PROMPT.format(
        type=item["type"],
        question=item["question"],
        expected=item["expected_answer"],
        answer=result["answer"],
        sources=sources,
    )
    response = client.messages.create(
        model=config.JUDGE_MODEL,
        max_tokens=2000,
        messages=[{"role": "user", "content": prompt}],
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": JUDGE_SCHEMA}},
    )
    text = next(b.text for b in response.content if b.type == "text")
    return json.loads(text)


def page_match(expected_pages, cited_pages):
    """Did the app cite at least one expected page? Not applicable when no page is expected."""
    if not expected_pages:
        return "n/a"
    return "yes" if set(expected_pages) & set(cited_pages) else "no"


def run_eval(client, index, questions, on_progress=None):
    """Run and grade every question. Calls on_progress(done, total) after each one."""
    rows = []
    for n, item in enumerate(questions, start=1):
        try:
            result = run_agent(client, index, item["question"])
            verdict = judge(client, item, result)
        except anthropic.APIError as error:
            result = {"answer": f"ERROR: {error}", "cited_pages": [], "steps": [], "sources": []}
            verdict = {"grade": "error", "reason": "API call failed."}
        rows.append({
            "id": item["id"],
            "question": item["question"],
            "type": item["type"],
            "expected_answer": item["expected_answer"],
            "app_answer": result["answer"],
            "grade": verdict["grade"],
            "reason": verdict["reason"],
            "expected_pages": ", ".join(str(p) for p in item["expected_pages"]),
            "cited_pages": ", ".join(str(p) for p in result["cited_pages"]),
            "page_match": page_match(item["expected_pages"], result["cited_pages"]),
            "steps": " | ".join(result["steps"]),
        })
        if on_progress:
            on_progress(n, len(questions))
    return rows


def save_results(rows):
    """Write one timestamped CSV per run, so runs can be compared over time."""
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    path = RESULTS_DIR / f"{datetime.now():%Y-%m-%d_%H%M}.csv"
    with open(path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    return path


def latest_results():
    """Load the most recent saved run, or None if there isn't one."""
    files = sorted(RESULTS_DIR.glob("*.csv"))
    if not files:
        return None, None
    with open(files[-1], newline="") as f:
        return list(csv.DictReader(f)), files[-1]


def summarise(rows):
    """e.g. '17 / 20 correct · 1 hallucinated · 2 partial · pages 15 / 17'."""
    count = {grade: sum(r["grade"] == grade for r in rows) for grade in GRADES + ["error"]}
    parts = [f"{count['correct']} / {len(rows)} correct"]
    parts += [f"{count[g]} {g}" for g in ["partial", "incorrect", "hallucinated", "error"] if count[g]]
    page_rows = [r for r in rows if r["page_match"] != "n/a"]
    if page_rows:
        hits = sum(r["page_match"] == "yes" for r in page_rows)
        parts.append(f"right page cited {hits} / {len(page_rows)}")
    return " · ".join(parts)


if __name__ == "__main__":
    # Command-line run: reads the API key from the same local secrets file the app uses.
    from ingest import build_index, file_hash

    secrets = tomllib.loads((ROOT / ".streamlit" / "secrets.toml").read_text())
    client = anthropic.Anthropic(api_key=secrets["ANTHROPIC_API_KEY"])
    pdf_bytes = (ROOT / "data" / "sample_policy.pdf").read_bytes()
    index = build_index(file_hash(pdf_bytes), pdf_bytes)

    questions = load_questions()
    rows = run_eval(client, index, questions,
                    on_progress=lambda done, total: print(f"  {done}/{total}", flush=True))
    path = save_results(rows)
    for r in rows:
        if r["grade"] != "correct":
            print(f"\n#{r['id']} [{r['grade']}] {r['question']}\n  {r['reason']}")
    print(f"\n{summarise(rows)}\nSaved to {path.relative_to(ROOT)}")
