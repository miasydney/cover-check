# Failure log

Every wrong, partial or hallucinated answer from an eval run goes here, with what I think caused it and what I tried.
Likely causes to choose from: retrieval missed the chunk · chunk split a sentence or table · answer ignored an exclusion · answer used outside knowledge · cited the wrong page · judge graded unfairly.

| Question | What went wrong | Likely cause | Fix tried | Result after fix |
|---|---|---|---|---|
| *Am I covered for hail damage, and is there an excess?* (manual test, step 3) | Claude said a passage about the Under 25 excess "was cut off, so I can't confirm the exact wording". | Chunk split a sentence: the chunk boundary fell mid-sentence. | Not yet. Options: larger chunks, more overlap, or return neighbouring chunks with each hit. | |
| *(all questions, step 2)* | Citations used PDF page numbers, but the PDF is two-page spreads, so "p. 21" was printed page 40–41. | PDF layout: one PDF page held two printed pages. | Split landscape pages down the middle and number printed pages in order. | All 46 numbered pages now match their printed footer. |
| | | | | |
