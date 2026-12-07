# Cost estimate

**Model:** `gpt-6-luna` (OpenAI), prompt `explain_v1`. **Run date:** 2026-12-07.
**Run log:** [`logs/ai_calls.jsonl`](../logs/ai_calls.jsonl): 31 AI calls, 17 of them with gpt-6-luna
(3 while building the page, 14 in the evaluation, tagged `eval`). The other 14 were gpt-4.1-mini, for the comparison in `evaluation.md`.

## Prices

From <https://developers.openai.com/api/docs/pricing> (Standard tier; platform.openai.com/docs/pricing redirects there), read on **2026-12-07**:

| Model | Input, USD per 1M tokens | Output, USD per 1M tokens |
| --- | --- | --- |
| gpt-6-luna | 0.10 | 0.50 |
| gpt-4.1-mini (comparison only) | 0.40 | 1.60 |

## Tokens per question (from the log)

One question = one product explained = one AI call. The whole comparison for the product is sent; the system
prompt (3 KB) is about 800 tokens of that.

| gpt-6-luna calls | Calls | Input tokens: avg (min to max) | Output tokens: avg (min to max) | Seconds, avg |
| --- | --- | --- | --- | --- |
| while building (products 200001, 200011) | 3 | 8,372 (8,305 to 8,506) | 2,215 (2,035 to 2,492) | 18.9 |
| evaluation (7 questions × 2 runs) | 14 | 9,522 (7,928 to 10,764) | 2,726 (1,976 to 3,434) | 17.7 |
| **all 17** | 17 | **9,319** | **2,636** | 17.9 |

The input depends on how many price changes a product has (48 to 72 here); the output on how much the model writes.

## Cost of one question

Using the averages over all 17 gpt-6-luna calls:

- input: 9,319 / 1,000,000 × USD 0.10 = USD 0.00093
- output: 2,636 / 1,000,000 × USD 0.50 = USD 0.00132
- **total: about USD 0.0023 per question** (upper bound, using the largest input and the largest output in the log: 10,764 in and 3,434 out = USD 0.0028)

Check against the log: the 17 calls cost USD 0.0382 in total at these prices (USD 0.0022 each), so the
estimate is within 3% of the log, well inside the 20% allowed. The `cost_usd` the program wrote for each of the 14 evaluation
calls (from `LLM_PRICE_INPUT_PER_M` / `LLM_PRICE_OUTPUT_PER_M`) gives the same figures; the 3 earlier calls have none
because the prices were not set yet.
(The `cost_usd` values on the gpt-4.1-mini entries are wrong: `.env` held gpt-6-luna's prices during that run.
gpt-4.1-mini's real cost from its tokens is USD 0.0053 per question.)

## Cost per month

**Expected volume: about 150 questions a month.** Reasoning: the company has 12 products. Prices change
mainly in January, April, July and September (the effective dates in the price lists), and each time a buyer and
a manager look at each product a few times, including "Ask the AI again" after files are reloaded.
3 people × 12 products × 4 questions = 144, rounded to 150. Answers are cached per product, so opening a product
again costs nothing until someone presses "Ask the AI again".

| Volume | Questions / month | Cost / month |
| --- | --- | --- |
| Expected | 150 | 150 × 0.0023 = **USD 0.35** (about MYR 1.50) |
| Busy month (price round, every product checked daily) | 12 × 22 working days × 2 = 528 | USD 1.21 |
| Hard ceiling: the app stops at 200 AI calls a day | 200 × 22 = 4,400 | USD 10.12 |

Even at the ceiling the cost is about USD 10 a month. The key is the user's own and the AI service bills that
account. The rule-based answer is free and is used whenever the AI is switched off or fails.

**What would change it:** a bigger product (more price changes, more tokens, roughly in proportion), a longer
prompt, or a more expensive model. Using gpt-4.1-mini instead would cost about 2.3 times as much and gave worse answers
(see `evaluation.md`).
