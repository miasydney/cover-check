# Failure log

Every wrong, partial or hallucinated answer from an eval run goes here, with what I think caused it and what I tried.
Likely causes to choose from: retrieval missed the chunk · chunk split a sentence or table · answer ignored an exclusion · answer used outside knowledge · cited the wrong page · judge graded unfairly.

| Question | What went wrong | Likely cause | Fix tried | Result after fix |
|---|---|---|---|---|
| *Am I covered for hail damage, and is there an excess?* (manual test, step 3) | Claude said a passage about the Under 25 excess "was cut off, so I can't confirm the exact wording". | Chunk split a sentence: the chunk boundary fell mid-sentence. | Not yet. Options: larger chunks, more overlap, or return neighbouring chunks with each hit. | |
| *(all questions, step 2)* | Citations used PDF page numbers, but the PDF is two-page spreads, so "p. 21" was printed page 40–41. | PDF layout: one PDF page held two printed pages. | Split landscape pages down the middle and number printed pages in order. | All 46 numbered pages now match their printed footer. |
| *(eval run 2026-11-28_1902, all 20)* | Judge scored 20 / 20 correct, but answers average ~180 words (max 336) despite the "short" rule. The judge doesn't grade length, so this failure is invisible in the score. | Prompt rule 5 ("short") is too vague and outweighed by rule 2 (also check exclusions, limits, excesses), so the model lists every related condition. | Not yet. Options: a word limit in the prompt, or "lead with a one-sentence answer". Add a word-count column to the eval so the change can be measured. | |
| *How much will my premium be for a 2020 Toyota Corolla?* (#12, unanswerable) | Didn't use the exact phrase "The policy doesn't answer this question." It explained that the premium is in the policy details document instead. The judge still graded it correct. | The PDS partly answers (it describes how premiums are set), so the model treated it as answerable. The judge is lenient about the exact phrase. | Not yet. Option: a code check that unanswerable answers contain the exact phrase, alongside the judge. | |
| *(eval run 2026-11-28_1902)* | A perfect 20 / 20 suggests the test set is too easy to separate good changes from bad ones. | Questions mostly match the policy's own wording, so retrieval finds them easily. | Next: add harder questions (customer slang, multi-part, two conditions interacting) and check the judge against my own grading. | |
| | | | | |
