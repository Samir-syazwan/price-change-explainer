# Time saved (draft for the README)

> **To do before handing in:** the "Before" minutes are my estimates. Time yourself doing one product by hand
> (or ask someone in procurement how long it takes) and replace them. The "After" machine times are measured.

The question: *"Why did the material cost of product 200005 (Blender 1.5L) change from 2025 to 2026?"*

**Assumptions** (from the real data): a product has about 18 items (214 BOM lines over 12 products); about 15
to 19 of them changed price (200005: 13 up, 6 down); each item has about 4 suppliers; there is one Excel price list
per item (61 files, in 4 different layouts) and 2026 has about 60 price changes per product. The person knows SAP
and Excel. Reading and checking the final answer is included in both columns.

| Step | Before implementation (minutes) | After implementation (minutes) |
| --- | --- | --- |
| 1. Find last year's cost: open the product's Old Product BOM sheet | 5 | 0.5 (open the page, pick the product; all files are read at start-up in **5.1 s**, measured) |
| 2. Get this year's cost: SAP costed BOM report | 5 | 0 (shown with step 1) |
| 3. Line up the two BOMs to see which items changed and by how much | 15 | 0 (comparison and effect split in **0.07 s**, measured) |
| 4. Open each changed item's price list, find the 2026 rows for every supplier, read the remarks (15 items × 3 min) | 45 | 0.5 (press **Explain with AI**: **19 s** on average, 15 to 22 s, measured over 7 questions, see `evaluation.md`) |
| 5. Separate exchange-rate effects from real supplier price changes (rates from TCURR and the old BOM's FX sheet, recalculate) | 20 | 0 (done by code in step 3) |
| 6. Check prices where Excel and SAP disagree | 10 | 0 (listed under warnings and in **Data checks**) |
| 7. Write the explanation with the source of each reason | 20 | 1 (**Copy answer as text**; sources are already attached) |
| 8. Read and check the answer | (part of step 7) | 5 (read the themes, open 2 or 3 flagged items, check their source rows) |
| **Total** | **120** | **7** |

**Time saved: about 113 minutes per question (94%).**

How the "after" times were measured (2026-12-07, Windows 11 laptop, full legacy data):

- Reading and cleaning all files: `clean_all.run()` timed with `time.perf_counter()`: 5.1 s; loading the cleaned
  tables 0.23 s; comparing three products 0.067 s.
- AI answer: the `seconds` field of each gpt-6-luna call in `logs/ai_calls.jsonl` (evaluation run: average 18.9 s).
- The human steps (pick the product, read and check, copy) are my estimate of the clicks and reading involved.
  Time them while recording the demo video and update this table.

If the AI is switched off or fails, steps 1 to 6 still take under a minute (the comparison, effects and every raw
remark with its source are shown); grouping the reasons into themes by hand would then add about 10 minutes.
