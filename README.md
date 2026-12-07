# Price Change Explainer

**Why did this product's material cost change since last year?** This tool answers that question for procurement
in about 20 seconds, from the files the company already has, with every reason traced to the file, sheet and row
it came from.

## Which scenario fits you?

This is **Scenario 1**: the company does not change how it works. Suppliers keep emailing prices and the item
manager keeps the Excel price lists, and this tool finds the reasons behind a price change.
If your company is **ready to adopt a new supplier price submission system**, go to
[Price change explainer extended](https://github.com/Samir-syazwan/price-change-explainer-extended) (Scenario 2).

## What it is and who uses it

The company costs its products in a legacy SAP system that can only export files. Suppliers email their prices,
and the item manager types each change, with the supplier's reason, into one Excel price list per item. When a
product's cost goes up, procurement used to open last year's costing sheet, SAP's costed BOM and a dozen price
lists to find out why.

This tool, used by **procurement buyers and managers**:

1. reads the SAP export files and the company's Excel files (read only; it never touches the SAP database);
2. cleans them (SAP's printed-report format, four different spreadsheet layouts, typos, mixed dates);
3. compares this year's (2026) BOM with last year's (2025) item by item, and splits each change into
   **supplier price**, **exchange rate**, supplier mix and quantity, all calculated by code;
4. asks an AI to group the 2026 supplier remarks into themes (raw materials, labour, import duty, ...) and write
   a short explanation, then **checks every claim against the data**;
5. shows which changes **no remark explains**, which remarks don't match the numbers, and the 2027 quotes received so far.

## Demo video

The cleaning, the product list, one product explained with every reason traced to its file, sheet and row, the hard
case (product 200011, where exchange rates moved the cost more than supplier prices) and the data checks. Captions
only, 2:27.

https://github.com/user-attachments/assets/06f0de99-49df-4711-8334-6d1b8581ab31

## Install and use (no programming needed)

1. **Download** `PriceChangeExplainer-Setup-<version>.exe` from the
   [Releases page](https://github.com/Samir-syazwan/price-change-explainer/releases/latest).
2. **Run it** and click Next, then Finish. The installer is not code-signed, so Windows may show
   "Windows protected your PC": click **More info**, then **Run anyway**. No administrator rights are needed.
3. **Open the system** from the Start menu or the desktop icon **Price Change Explainer**. A small black window
   opens (keep it open; closing it stops the system) and your browser opens the page.
4. **First time only**, the setup pop-up appears:
   - paste your **AI service key** (get one at [platform.openai.com/api-keys](https://platform.openai.com/api-keys))
     and press **Test key**;
   - choose the two folders: the legacy system's **export files** (`SAP_EXPORT_*.csv`, `SE16_*.txt`) and the
     **company's Excel files** (the folder with `price_lists` and `Old Product Bom`). The pop-up says what it found
     in each. Or press **Use sample data** to try it with three fictional products;
   - press **Save and start**.

   ![The first-run pop-up](docs/setup-popup.jpg)

5. **Use it:** choose a product, see which items went up or down and by how much, and press **Explain with AI**.
   Every reason shows its file, sheet and row. **Copy answer as text** puts it in an email. **Data checks** lists
   every problem found in the files. **Reload files** reads the folders again after they change. **Settings**
   reopens the pop-up.

### Your key and what it costs

The key is **your own**, and the AI service (OpenAI) charges **your account** for each answer: about
**USD 0.0023 per question** with the default model `gpt-6-luna`, or about USD 0.35 a month at 150 questions
(see [submission/cost_estimate.md](submission/cost_estimate.md)). Answers are kept per product, so opening a
product again costs nothing. The system stops at 200 AI answers a day. Without a key, or if the AI fails, you
still get the full comparison and every remark with its source, grouped by keywords.

### Where your data lives

- Settings (including the key): `%APPDATA%\PriceChangeExplainer\settings.json`. Only on this computer, never
  shown in full again (the page shows `****` and the last four characters).
- Cleaned data and the AI log: `%APPDATA%\PriceChangeExplainer\data\` and `logs\`.
- Your legacy folders are only read, never changed. The program and the sample are in the install folder.
- Nothing is sent anywhere except the question to the AI service: the product's numbers and the remarks
  (no whole files, no contact details).

### Uninstall

Windows Settings, Apps, **Price Change Explainer**, Uninstall (or Start menu, Uninstall Price Change Explainer).
It asks **"Also remove my data?"**: No (the default) keeps your settings for a later install; Yes deletes the
`%APPDATA%\PriceChangeExplainer` folder. Updating to a new version keeps your settings and data.

### Troubleshooting

| Problem | What to do |
| --- | --- |
| **The page does not open** | Look at the black window: it shows the address, for example `http://127.0.0.1:8765/`. Type it into your browser. If the window closed at once, start it again from the Start menu; if that keeps failing, restart the computer |
| **Key rejected** | Press **Test key** in Settings. "Rejected" means the key is wrong, revoked or the account has no credit: create a new key at platform.openai.com/api-keys or add credit. "Model not found": open **Advanced** and use `gpt-6-luna` |
| **Port in use** | Nothing to do: if 8765 is busy, the system picks another free port and opens the browser there. The black window shows which. If two copies are open, close one |
| **Folder not accepted** | The pop-up says what it is missing. The export folder must hold `SAP_EXPORT_BOM.csv`, `SAP_EXPORT_COSTED_BOM.csv` and the other SAP files; the company folder must hold `price_lists` and `Old Product Bom`. Choose the folder itself, not a file inside it |
| **A product shows warnings** | Open **Data checks**. Usually a price differs between Excel and SAP, or a remark is blank. The tool shows it rather than guessing |
| **"Windows protected your PC"** | Click **More info**, then **Run anyway** (the installer is not code-signed) |

## When not to trust the answer

- **It can only report reasons someone wrote down.** A blank remark is shown as "not explained", never filled in.
  58 of 433 price changes in the test had no reason, and many more were vague ("price up", "Annual price review").
- **A remark is the supplier's claim, not a fact.** The tool flags remarks that contradict the numbers (a price that
  fell with the remark "increase") or name the wrong currency, but it cannot check that aluminium really went up.
- **The AI groups and words; it does not calculate.** All money figures come from code. The checks remove invented
  reason ids and quotes, catch numbers not in the data and add changes the AI left out (listed under the answer).
- **Theme names are the AI's choice** and can be slightly off (4 of 235 clear remarks were put in a different theme
  in the test). Check the remark words shown under each theme.
- **The 2027 outlook** only covers the quotes received so far; suppliers without a 2027 price are listed.
- **Where Excel and SAP disagree**, the 2026 cost follows SAP and the difference is shown as a warning.

## How well it works

Tested on 7 questions with known answers, on products kept out of the sample and not used while building, plus two
hard cases (exchange rates bigger than supplier prices; a remark that tries to give the AI instructions). Full
results: [submission/evaluation.md](submission/evaluation.md).

| | gpt-6-luna (default) | gpt-4.1-mini | No AI (keywords) |
| --- | --- | --- | --- |
| Price changes placed correctly | 429/433 (99%) | 359/433 (83%) | 408/433 (94%) |
| Remarks that contradict the numbers used as reasons | 0/23 | 2/23 | 23/23 |
| Headlines correct (direction, main cause, ignores the injected text) | 7/7 | 6/7 | 6/7 |
| Price changes the AI left out (added back by the checks) | 0 | 88 | 0 |
| Seconds per answer | 18.9 | 26.4 | 0 |
| Cost per question (USD) | 0.0023 | 0.0053 | 0 |

## Time saved

The question: *"Why did the material cost of product 200005 (Blender 1.5L) change from 2025 to 2026?"*
Assumptions (from the real data): about 18 items per product, 13 to 19 of them changed price, about 4 suppliers per
item, one Excel price list per item (61 files in 4 layouts), about 60 price changes per product in 2026; the person
knows SAP and Excel. The "after" machine times are measured on the prototype (2026-12-07, Windows 11 laptop, full
data); the human minutes are estimates. Details: [submission/time_saved.md](submission/time_saved.md).

| Step | Before implementation (minutes) | After implementation (minutes) |
| --- | --- | --- |
| 1. Find last year's cost in the Old Product BOM sheet | 5 | 0.5 (pick the product; all files read in 5.1 s) |
| 2. Get this year's cost from SAP's costed BOM | 5 | 0 (shown with step 1) |
| 3. Line up the two BOMs to see which items changed and by how much | 15 | 0 (calculated in 0.07 s) |
| 4. Open each changed item's price list, find the 2026 rows for every supplier, read the remarks | 45 | 0.5 (Explain with AI: 19 s on average) |
| 5. Separate exchange-rate effects from real supplier price changes | 20 | 0 (done by code) |
| 6. Check prices where Excel and SAP disagree | 10 | 0 (shown as warnings and in Data checks) |
| 7. Write the explanation with the source of each reason | 20 | 1 (Copy answer as text) |
| 8. Read and check the answer | (part of step 7) | 5 |
| **Total** | **120** | **7** |

Time saved: **about 113 minutes per question (94%)**.

## Improvement plan

**The prototype.** What is weak, and what I would do next:

1. *Reasons are only as good as what was typed.* The AI's judgement is good (99% placed correctly), but 13% of the
   changes in the test had no reason and about 15% had a vague one. Better wording cannot fix this; better capture can (below).
2. *One product at a time.* Next: a summary across all products ("the top 5 reasons for this year's increases,
   in MYR"), which the cleaned data already supports.
3. *The supplier name matching and the column rules are hand-written* for the four layouts seen so far. A fifth
   layout would show up in Data checks but needs a code change. Next: a small screen where the item manager maps
   a new column once.
4. *The installer has not yet been tested on a clean Windows machine*, and it is not code-signed. Next:
   test on a fresh Windows virtual machine; sign the installer if the company rolls it out.
5. *Evaluation labels* were drafted by rules and checked by one person. Next: ask a buyer to label one product.

**The company's way of working.** The tool can only find reasons that someone wrote down. To capture them properly:

- **Make the reason a required column with a short list**: raw material, labour, duty or tariff, freight,
  exchange rate, discount, other (with text). The item manager picks one when typing the price; Excel data
  validation does this with no new system. "Price up" is no longer allowed.
- **Ask the supplier for it in the request.** A standard price-change email template ("new price, effective date,
  currency, reason from the list, evidence such as a metal index") so the reason arrives with the price.
- **Enter the price in SAP and Excel at the same time**, with the same number. The test found 7 prices that differ
  between them (swapped digits, changes never entered in SAP).
- **Follow up blanks within a week.** The tool's Data checks list is the to-do list for the item manager.

**Plan.**

| When | What | Effort and cost | Who changes | Risk |
| --- | --- | --- | --- | --- |
| Month 1 | Roll out the tool to procurement as it is; use Data checks to clean up blanks and Excel-vs-SAP differences | 1 day to install and show; AI cost under USD 1 a month | Procurement (new tool), item manager (fixes) | The key and cost are per user; a company key would be simpler |
| Month 1-2 | Reason list and data validation in the price list template; supplier email template | 2-3 days for the item manager to update 61 files (or one script) | Item manager, suppliers | Suppliers keep writing free text: the item manager maps it to the list |
| Month 3 | Cross-product summary page; test on a clean machine and sign the installer | 1-2 weeks of development; a code-signing certificate costs about USD 200-400 a year | IT | |
| Later | If remarks stay poor, move suppliers to a submission page with a required reason: that is [Scenario 2](https://github.com/Samir-syazwan/price-change-explainer-extended) | a larger project | Suppliers, item manager, IT | Suppliers who will not use a new page |

The first two steps come first because they cost almost nothing and fix the real problem (missing reasons), and
everything the tool shows gets better with them.

## Assumptions and what is only designed

- The legacy system's exports are as in the course's Capstone_1 folder; the SAP costing rule (average of the
  item's SAP suppliers, price per unit times the exchange rate) was worked out from the files and reproduces SAP's
  2026 costs exactly, apart from 2 items whose prices really differ between Excel and SAP (shown as warnings).
- All data is the course's fictional data; `sample_data/` holds 3 products cut from it by `sample_data/make_sample.py`.
- Working: everything above. Only designed: the improvement plan.

## For developers

- [DEVELOPING.md](DEVELOPING.md): run from source, tests, the evaluation, building the installer.
- [ARCHITECTURE.md](ARCHITECTURE.md): how the parts connect, the path from the files to one answer, the protection points.
- Evidence: [submission/](submission/) (evaluation, cost, time saved), [logs/](logs/) (AI run log), [prompts/](prompts/).

## AI assistance

I used an AI coding assistant while building this project:
- to draft and review code, tests, the installer scripts and the documentation;
- to run the checks and the evaluation.

I read the results, tested the system and made the decisions. Separately, the system itself uses the OpenAI API
(gpt-6-luna) to group the suppliers' remarks into the explanation.

## Licence

[MIT](LICENSE)
