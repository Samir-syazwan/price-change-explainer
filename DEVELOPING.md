# Developing: price-change-explainer (Scenario 1)

How to run the system from source, test it, evaluate it and build the Windows installer.
How the parts connect: [ARCHITECTURE.md](ARCHITECTURE.md).

## Requirements

- Windows 10/11, Python 3.12 or later (built and tested on 3.14)
- The legacy SAP system running (it writes the export files), or the `sample_data/` folder (3 products, cut by `sample_data/make_sample.py`)

## Set up (PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
Copy-Item .env.example .env
```

Edit `.env` and set `SAP_EXPORT_DIR` and `COMPANY_FILES_DIR` to the legacy system's `exports` and
`company_files` folders.

## Step 1: clean the legacy files

```powershell
cd src
python -m pce.clean_all --out ..\output\clean
python -m pce.verify_clean --clean ..\output\clean
```

`clean_all` writes one CSV per table to `output/clean/`, plus:

- `issues.csv`: every data problem found, with file, sheet and row
- `price_conflicts.csv`: prices that differ between the Excel price lists and SAP

`verify_clean` proves the cleaning is right by rebuilding SAP's 2026 costed BOM and the 2025 old BOM sheets
from the cleaned price lists.

## Step 2: compare this year's BOM with last year's

```powershell
python -m pce.compare --clean ..\output\clean                    # one line per product
python -m pce.compare --clean ..\output\clean --product 200001   # full report for one product
python -m pce.compare --clean ..\output\clean --out ..\output\compare   # JSON per product (input for the AI)
```

All money arithmetic happens here, in code. Each item's change is split into supplier price, exchange rate,
supplier mix and quantity effects, which add up exactly to the change.

## Step 3: the AI explanation

Set `LLM_API_KEY` (or `OPENAI_API_KEY`) and `LLM_MODEL` in `.env`, then:

```powershell
python -m pce.explain --clean ..\output\clean --product 200001 --out ..\output\answers\200001.json
python -m pce.explain --clean ..\output\clean --product 200001 --no-ai     # rule-based answer, no AI call
```

- The prompt is `prompts/explain_v1.md`. To change it, copy it to `explain_v2.md` and change `PROMPT_VERSION`
  in `src/pce/explain.py`, so old log entries still name the prompt they used.
- The AI cites remarks by id only. Code attaches the original words, the source (file, sheet, row) and the MYR
  per theme, and checks the reply: unknown ids, blank reasons used as explanations, uncovered changes,
  numbers not in the data, quoted words not in any remark.
- If the AI fails, is slow or has no key, the rule-based answer is shown instead.
- Every call is appended to `logs/ai_calls.jsonl` (input, output, tokens, seconds; never the key).

## Step 4: the web page

```powershell
python src\run_app.py               # from the project folder; opens http://127.0.0.1:8765/ in the browser
python src\run_app.py --no-browser  # start the server only
```

- One local address, served by the program itself (Flask app served by Waitress). If port 8765 is busy, a
  free port is chosen. Closing the window stops the system.
- First start without settings: the setup pop-up asks for the AI key (with a **Test key** button) and the two
  folders, or **Use sample data**. Settings go to `%APPDATA%\PriceChangeExplainer\settings.json`.
  Values in `.env` take priority over `settings.json`, so developers keep using `.env`.
- Protections: requests only from 127.0.0.1 with a 127.0.0.1/localhost host name; every POST needs the
  per-start token in the page; request bodies are limited to 64 KB; security headers on every response;
  data from the files is inserted into the page as text only; the key is never sent to the browser.

| Endpoint | Method | What it does |
| --- | --- | --- |
| `/` | GET | the page (with the session token) |
| `/api/status` | GET | configured?, masked key, folders, data loaded |
| `/api/setup/test-key` | POST | one free request to the AI service to check the key and model |
| `/api/setup/check-folder` | POST | says what a folder contains |
| `/api/setup/pick-folder` | POST | opens the Windows folder picker on this computer |
| `/api/setup/save` | POST | writes `settings.json` and loads the data |
| `/api/reload` | POST | reads the folders again |
| `/api/products` | GET | all products with 2025 and 2026 cost |
| `/api/products/<id>` | GET | the full comparison for one product |
| `/api/products/<id>/explain` | POST | the AI answer (cached per product; `{"refresh": true}` asks again) |
| `/api/data-checks` | GET | all problems found while reading, and Excel-vs-SAP conflicts |

## Step 5: evaluation

```powershell
cd src
python ..\submission\make_eval_set.py --clean ..\output\clean      # questions + answer key -> submission\eval_set.json
python -m pce.evaluate --clean ..\output\clean --models gpt-6-luna gpt-4.1-mini rules
python -m pce.evaluate --models gpt-6-luna gpt-4.1-mini rules --rescore   # score saved answers again: no AI calls
```

- `submission/make_eval_set.py` writes the 7 questions (held-out products, one hard exchange-rate case, one
  prompt-injection case) and, for every 2026 price change, where a correct answer may put it (a theme,
  `unexplained` or `warning`). It is drafted by rules plus hand corrections (`OVERRIDES`); `eval_set.json` is the
  answer key and is kept in git. Re-running the script overwrites hand edits to the JSON, so put corrections in `OVERRIDES`.
- `pce.evaluate` runs the normal `explain()` for each question and model (`rules` = the answer without AI) and
  scores placements, blank and contradicting remarks, what the answer checks caught, and the headline.
  Output: `submission/eval_results/summary.md`, one JSON per model, and every full answer in
  `submission/eval_results/answers/<model>/Q*.json` (used by `--rescore`). AI calls are logged with `"tag": "eval"`.
- A model other than `LLM_MODEL` is chosen with `default_llm(model=...)` in `src/pce/explain.py`.
- Write-ups: `submission/evaluation.md`, `submission/cost_estimate.md`, `submission/time_saved.md`.
- The default AI timeout is now 60 s (`LLM_TIMEOUT_SECONDS` in `src/pce/explain.py` and `.env.example`):
  answers took 15 to 22 s, and 30 s left little room. An existing `.env` keeps its own value; set it to 60 there too.

## Build the Windows installer

The installer is built **on Windows** (PyInstaller does not cross-compile). Two ways:

**Automatic (recommended):** push a tag that starts with `v`. `.github/workflows/release.yml` runs the tests on
a Windows runner, builds the program, starts it once to check it answers, builds the installer with Inno Setup
and attaches `PriceChangeExplainer-Setup-<version>.exe` to the GitHub Release.

```powershell
git tag v1.0.0
```

```powershell
git push origin v1.0.0
```

**By hand:** install [Inno Setup 6](https://jrsoftware.org/isdl.php), then from the project folder:

```powershell
powershell -ExecutionPolicy Bypass -File installer\build.ps1 -Version 1.0.0
```

| Step | File | Output |
| --- | --- | --- |
| 1. Bundle Python, the libraries and the page into one program | `installer/PriceChangeExplainer.spec` (PyInstaller, `requirements-build.txt`) | `dist\PriceChangeExplainer\PriceChangeExplainer.exe` + `_internal\` |
| 2. Wrap it with the prompts, the sample and the shortcuts | `installer/PriceChangeExplainer.iss` (Inno Setup) | `dist\PriceChangeExplainer-Setup-<version>.exe` |
| Icon | `installer/make_icon.py` draws `installer/app.ico` (kept in git) | |

What the installer holds, and what it never holds:

- In: the program (Python runtime and libraries), the page, `prompts\`, `sample_data\` (read only), the licence.
  Start menu and desktop shortcuts. A per-user install: no administrator rights.
- Never: a key, `.env` (the installed program does not even look for one), logs, `output\`, tests, the full
  legacy data. `build.ps1` stops if it finds a key-like string in the files it packs.
- The user's settings and data go to `%APPDATA%\PriceChangeExplainer\`, so an update keeps them. The uninstaller
  asks "Also remove my data?" (default No).
- The launcher window is the console of `PriceChangeExplainer.exe`: closing it stops the system.

Test a build without installing: copy `dist\PriceChangeExplainer\` to a folder, copy `prompts\` and `sample_data\`
next to the `.exe`, and start it. To get the first-run pop-up without touching your own settings, start it from
PowerShell with another data folder: `$env:APPDATA = "C:\temp\pce-test"; .\PriceChangeExplainer.exe`.

Known trap: build from PowerShell or the workflow. The spec puts this Python's own DLL folders first on PATH,
because Git Bash's PATH has Git's OpenSSL DLLs and bundling those breaks HTTPS inside the program
("DLL load failed while importing _ssl"). If an AI answer fails in the built program, `error_detail` in
`%APPDATA%\PriceChangeExplainer\logs\ai_calls.jsonl` says why (key-like text removed).

## Diagram

`docs/architecture.png` is drawn by `python docs/make_architecture.py` (needs matplotlib). Redraw it when the
parts change.

## Tests

```powershell
python -m pytest
```

The tests use small made-up files and never call the AI service.

## Where things live

| To change | Edit |
| --- | --- |
| How numbers, dates and prices are read | `src/pce/parsing.py` |
| SAP export reading | `src/pce/clean_sap.py` |
| Price list column names and layouts | `COLUMN_MAP` in `src/pce/clean_pricelists.py` |
| Blank / vague / pending reason rules | `classify_reason` in `src/pce/clean_pricelists.py` |
| Old BOM sheet reading | `src/pce/clean_oldbom.py` |
| Supplier name matching | `src/pce/suppliers.py` |
| Excel vs SAP conflict rules | `src/pce/reconcile.py` |
| Settings (.env / settings.json) | `src/pce/config.py` |
| BOM comparison and effect split | `src/pce/compare.py` |
| Reason-vs-numbers checks (contradictions, wrong currency) | `src/pce/reasons.py` |
| The AI prompt | `prompts/explain_v1.md` |
| What is sent to the AI, answer checks, fallback themes | `src/pce/explain.py` |
| Web server, endpoints, protections | `src/pce/app.py` |
| The page (layout, look, behaviour) | `src/pce/web/index.html`, `style.css`, `app.js` |
| Start-up, port, browser | `src/pce/launcher.py` |
| Evaluation questions and answer key | `submission/make_eval_set.py` (writes `submission/eval_set.json`) |
| Evaluation scoring | `src/pce/evaluate.py` |
| The Windows program and installer | `installer/` and `.github/workflows/release.yml` |
| The architecture diagram | `docs/make_architecture.py` |
