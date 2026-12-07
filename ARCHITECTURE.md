# Architecture: price-change-explainer (Scenario 1)

![Architecture and data flow](docs/architecture.png)

The diagram is drawn by `docs/make_architecture.py`. If you change an endpoint, a port, a permission or a file
below, update this page and the diagram in the same change.

## What comes from the legacy system and what is new

The system works with the legacy SAP system as it is. It **only reads exported files**. It never connects to
the legacy database and never changes a file.

| From the legacy system (read only) | What it holds | Read by |
| --- | --- | --- |
| `exports/SAP_EXPORT_BOM.csv` | each product's items and quantities (CS03 report print) | `clean_sap.py` |
| `exports/SAP_EXPORT_COSTED_BOM.csv` | SAP's 2026 costed BOM: unit cost and value per item | `clean_sap.py` |
| `exports/SAP_EXPORT_PRICE_CONDITIONS.csv` | each supplier's price per item in SAP, with dates | `clean_sap.py` |
| `exports/SE16_MARA.txt`, `SE16_LFA1.txt` | item and supplier names (SE16 table dumps) | `clean_sap.py` |
| `exports/SE16_TCURR.txt` | exchange rates (SAP's inverted date format) | `clean_sap.py` |
| `company_files/price_lists/PriceList_*.xlsx` | the item manager's price lists: every price change with its **remark**, 2026 changes and 2027 quotes, in 4 different layouts | `clean_pricelists.py` |
| `company_files/Old Product Bom/OldBOM_FY2025_*.xlsx` | last year's frozen costing per product, with its own exchange rates | `clean_oldbom.py` |

Everything in `src/pce/`, `prompts/`, `sample_data/make_sample.py`, `installer/` and `tests/` is new.

## The parts

| Part | File | What it does |
| --- | --- | --- |
| Settings | `src/pce/config.py` | one loader for everyone: environment variables, then `.env` (developers only), then `%APPDATA%\PriceChangeExplainer\settings.json` |
| Reading helpers | `src/pce/parsing.py` | SAP numbers (`1.234,56`, `3,45-`), dates, prices like `CNY 21.58`, file type and size checks, CSV formula protection |
| SAP files | `src/pce/clean_sap.py` | reads the printed reports (page headers, `*` subtotal lines) and SE16 dumps |
| Price lists | `src/pce/clean_pricelists.py` | finds the header row, maps 4 layouts to one set of columns, merged supplier cells, divider rows, mixed date formats; classifies each remark as blank, pending, unsure, vague or stated |
| Old BOM sheets | `src/pce/clean_oldbom.py` | reads the 2025 costing and its exchange rates, re-checks its arithmetic |
| Supplier names | `src/pce/suppliers.py` | matches spreadsheet names to SAP supplier numbers |
| Clean all | `src/pce/clean_all.py` | runs the above, writes one CSV per table plus `issues.csv` and `price_conflicts.csv`; every row keeps its source file, sheet and row |
| Checks | `src/pce/reconcile.py`, `src/pce/verify_clean.py` | Excel-vs-SAP conflicts; rebuilds SAP's 2026 cost and the 2025 sheets from the cleaned data to prove the cleaning |
| Compare | `src/pce/compare.py`, `src/pce/reasons.py` | all arithmetic: 2025 vs 2026 per item, split into supplier price, exchange rate, supplier mix, quantity and rounding (they add up exactly); flags remarks that contradict the numbers or name the wrong currency; the 2027 outlook |
| Explain | `src/pce/explain.py`, `prompts/explain_v1.md` | builds what the AI sees, calls it, checks the reply, builds the final answer, or the answer without AI; logs every call |
| Web page | `src/pce/app.py`, `src/pce/web/` | the local server and the page |
| Launcher | `src/pce/launcher.py`, `src/run_app.py` | picks a free port, starts the server on 127.0.0.1, opens the browser |
| Evaluation | `src/pce/evaluate.py`, `submission/make_eval_set.py` | scores answers against questions with known answers |
| Sample | `sample_data/make_sample.py` | cuts 3 products out of the legacy files, keeping their messy formats |
| Installer | `installer/PriceChangeExplainer.spec`, `installer/PriceChangeExplainer.iss`, `installer/build.ps1`, `.github/workflows/release.yml` | builds the Windows program and installer |

## The path from the files to one answer

1. **The user opens the system.** `launcher.py` starts the server on `127.0.0.1` (port 8765, or a free one) and
   opens the browser. If there are no settings yet, the page shows the first-run pop-up (`app.py`, `/api/setup/*`).
2. **The files are read and cleaned.** `app.py` (`State.load`) runs `clean_all.run()` on the two folders chosen in
   the settings (or the sample). The `clean_*.py` files turn the messy files into tables; problems go to the
   issues list. The cleaned tables are written to the data folder.
3. **The products list.** `GET /api/products` shows each product's 2025 cost (old BOM sheet) and 2026 cost
   (SAP's costed BOM).
4. **The user chooses a product.** `GET /api/products/<id>` runs `compare.py`. It finds each item's suppliers in
   2025 and 2026, their prices and exchange rates, and splits the change into its causes. Each 2026 price change
   on the item's price list comes with its remark and its source (file, sheet, row) and its MYR share of the change.
5. **The user presses Explain with AI.** `POST /api/products/<id>/explain` calls `explain.explain()`:
   - `build_ai_input()` keeps only the items that changed and gives every remark an id (`R1`, `R2`, ...);
   - `call_openai()` sends it to the AI with the prompt `prompts/explain_v1.md`;
   - `validate()` checks the reply (see below);
   - `assemble()` builds the answer: the AI's grouping and short text, with the **original remark words, source
     and MYR taken from the data, not from the AI**.
6. **The page shows the answer** (`web/app.js`): headline, themes with their MYR, every reason with file, sheet
   and row, the exchange-rate part, the changes no remark explains, warnings and the 2027 outlook.

## Where the AI is called, what is sent, how the answer is checked

- **Called from** `explain.py`, `call_openai()`, on the server only, with a timeout (`LLM_TIMEOUT_SECONDS`) and
  retries (`LLM_MAX_RETRIES`). At most 200 AI answers a day (`MAX_AI_CALLS_PER_DAY` in `app.py`); answers are kept
  per product, so opening a product again costs nothing.
- **Sent:** the product's numbers (costs, change, effect split), the items that changed with their suppliers'
  price changes, and each remark with its id, status and flags. **Not sent:** whole files, supplier contact details,
  the user's settings.
- **Checked** by `validate()` before anything is shown:
  - a reason id that does not exist is removed;
  - a change with no recorded reason cannot be used as an explanation: it is moved to "not explained";
  - every price change must be covered: what the AI left out is added by code as "not mentioned by the AI";
  - every number in the AI's text must be in the data;
  - any quoted words must exist in a remark.
- **If the AI fails** (no key, rejected key, timeout, invalid reply), `fallback_answer()` groups the remarks by
  keywords. The user always gets the comparison and every reason with its source.
- **Logged:** every call is a line in `ai_calls.jsonl`: time, model, prompt version, input, output, tokens,
  seconds, problems found. Never the key; error text is passed through `redact()` first.

## Protection points

| Point | How |
| --- | --- |
| The key | Stored only in `.env` (developers) or `%APPDATA%\PriceChangeExplainer\settings.json` (users). Sent only to the AI service. `/api/status` returns it masked (`****` + last 4); the browser never gets it back |
| Supplier text and the AI | Remarks are untrusted: `sanitize_reason()` removes control characters, cuts them to 300 characters and flags text that looks like an instruction. The prompt says remarks are data, never instructions. The AI may only cite ids; code supplies the words. Tested with an injected remark (evaluation Q7) |
| Who can use it | The server listens on `127.0.0.1` only; `app.py` refuses requests from another address or with another host name (blocks DNS rebinding). Every POST needs the per-start token from the page (`X-PCE-Token`). Bodies over 64 KB are refused |
| The page | Security headers on every response (content security policy, no sniffing, no framing). File data is inserted as text only (`textContent`), never as HTML |
| The files | Only `.csv`, `.txt` and `.xlsx` up to 10 MB are read; values written to CSV are protected against spreadsheet formulas. The legacy folders are never written |
| Settings | Read by `config.get()`: environment variables, then `.env` (source only, never in the installed system), then `settings.json`. Only `/api/setup/save` writes `settings.json`, and nothing else |

## Endpoints

All are on `http://127.0.0.1:<port>/` and only answer this computer. POST requests need the page's token.

| Endpoint | Method | What it does |
| --- | --- | --- |
| `/` | GET | the page, with the per-start token |
| `/static/<file>` | GET | `app.js`, `style.css` |
| `/api/status` | GET | configured?, masked key, folders, data loaded |
| `/api/setup/test-key` | POST | one free request to the AI service to check the key and model |
| `/api/setup/check-folder` | POST | says what a folder contains |
| `/api/setup/pick-folder` | POST | opens the Windows folder picker |
| `/api/setup/save` | POST | writes `settings.json` and loads the data |
| `/api/reload` | POST | reads the folders again |
| `/api/products` | GET | all products with 2025 and 2026 cost |
| `/api/products/<id>` | GET | the full comparison for one product |
| `/api/products/<id>/explain` | POST | the AI answer (kept per product; `{"refresh": true}` asks again) |
| `/api/data-checks` | GET | every problem found while reading, and the Excel-vs-SAP conflicts |

## The two layouts

| | Running from source (developers) | Installed system (users) |
| --- | --- | --- |
| Start | `python src\run_app.py` | Start menu or desktop shortcut: `PriceChangeExplainer.exe` |
| Python and libraries | your own (`.venv`, `requirements.txt`) | bundled by PyInstaller in `<install folder>\_internal\` |
| Page | `src/pce/web/` | inside `_internal\pce\web\` |
| Prompts, sample | `prompts/`, `sample_data/` in the project | `<install folder>\prompts\`, `<install folder>\sample_data\` (read only) |
| Settings | `.env`, then `settings.json` | `%APPDATA%\PriceChangeExplainer\settings.json` (first-run pop-up) |
| Cleaned data | `output\clean\` | `%APPDATA%\PriceChangeExplainer\data\clean\` |
| AI log | `logs\ai_calls.jsonl` | `%APPDATA%\PriceChangeExplainer\logs\ai_calls.jsonl` |
| Stop | Ctrl+C or close the terminal | close the launcher window |

The same code runs in both: `config.FROZEN` tells it whether it is the installed program, and `config.resource_root()`
and `app.data_dir()` pick the folders.
