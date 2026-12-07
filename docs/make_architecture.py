"""Draw docs/architecture.png (the diagram in README.md and ARCHITECTURE.md).

    python docs/make_architecture.py        (needs matplotlib, a developer-only tool)
"""
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

INK, MUTED, LINE = "#191919", "#595959", "#8a8f98"
LEGACY, NEW, AI, STORE = "#efefef", "#e3eefb", "#fde8e8", "#fff4d6"

fig, ax = plt.subplots(figsize=(16, 10.5), dpi=110)
ax.set_xlim(0, 160)
ax.set_ylim(0, 105)
ax.axis("off")


def box(x, y, w, h, title, lines=(), fill=NEW, edge=LINE, size=10.5):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.4,rounding_size=1.6",
                                fc=fill, ec=edge, lw=1.2))
    ax.text(x + 1.2, y + h - 1.6, title, fontsize=size, fontweight="bold", color=INK, va="top")
    for i, line in enumerate(lines):
        ax.text(x + 1.2, y + h - 5.0 - i * 2.9, line, fontsize=8.6, color=MUTED, va="top", family="DejaVu Sans")


def arrow(x1, y1, x2, y2, label="", dash=False, lx=0, ly=0):
    ax.add_patch(FancyArrowPatch((x1, y1), (x2, y2), arrowstyle="-|>", mutation_scale=13, lw=1.3,
                                 color=INK, linestyle=(0, (4, 3)) if dash else "-"))
    if label:
        ax.text((x1 + x2) / 2 + lx, (y1 + y2) / 2 + ly, label, fontsize=8.3, color=INK, ha="center",
                va="center", bbox=dict(fc="white", ec="none", pad=1.2))


def group(x, y, w, h, title):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.6,rounding_size=2.4",
                                fc="none", ec=LINE, lw=1.0, linestyle=(0, (6, 4))))
    ax.text(x + 1, y + h + 1.4, title, fontsize=11.5, fontweight="bold", color=INK)


ax.text(0, 103, "Price Change Explainer (Scenario 1): architecture and data flow", fontsize=15, fontweight="bold", color=INK)
ax.text(0, 99.6, "Grey = legacy system, read only.  Blue = new code (src/pce).  Red = outside service.  "
        "Yellow = where files live in each layout.", fontsize=9.5, color=MUTED)

# legacy, read only
group(1, 33, 33, 60, "Legacy system (read only)")
box(2.5, 66, 30, 24, "SAP export folder", ["SAP_EXPORT_BOM.csv", "SAP_EXPORT_COSTED_BOM.csv",
    "SAP_EXPORT_PRICE_CONDITIONS.csv", "SE16_MARA.txt, SE16_LFA1.txt", "SE16_TCURR.txt (exchange rates)"], fill=LEGACY)
box(2.5, 36, 30, 26, "Company files folder", ["price_lists\\PriceList_*.xlsx", "  4 layouts, remarks per price",
    "  2026 changes + 2027 quotes", "Old Product Bom\\OldBOM_FY2025_*.xlsx", "  last year's frozen costing"], fill=LEGACY)
ax.text(2.5, 34.3, "No database access. Files are never changed.", fontsize=8.2, color=MUTED)

# pipeline
group(40, 33, 72, 60, "The system (Python, one program)")
box(42, 72, 32, 18, "1  Clean", ["parsing.py, clean_sap.py,", "clean_pricelists.py, clean_oldbom.py,",
    "suppliers.py  ->  clean_all.py", "every row keeps file, sheet, row"])
box(78, 72, 32, 18, "2  Check", ["reconcile.py: Excel vs SAP conflicts", "verify_clean.py: rebuilds SAP 2026",
    "cost and the 2025 sheets exactly", "issues.csv lists every problem"])
box(42, 50, 32, 18, "3  Compare (all arithmetic)", ["compare.py: 2025 vs 2026 per item,", "split into supplier price, exchange",
    "rate, supplier mix, quantity;", "reasons.py flags bad remarks"])
box(78, 50, 32, 18, "4  Explain", ["explain.py: sends remark ids + numbers,", "prompt prompts/explain_v1.md;",
    "validate() checks ids, blanks, numbers,", "quotes; fallback answer without AI"])
box(42, 36, 68, 10, "5  Web page: app.py (Flask on Waitress, 127.0.0.1 only)",
    ["web/index.html, app.js, style.css; launcher.py picks a free port, opens the browser"])

arrow(32.5, 78, 42, 81, "read")
arrow(32.5, 50, 42, 76, "read", ly=-2)
arrow(74, 81, 78, 81)
arrow(94, 72, 58, 68, "cleaned tables", ly=1.5)
arrow(74, 59, 78, 59)
arrow(94, 50, 94, 46)
arrow(58, 50, 58, 46)

# AI service
box(122, 64, 35, 22, "AI service (OpenAI API)", ["model from settings (gpt-6-luna)", "sent: product numbers, items that",
    "changed, remark text with ids R1, R2..", "not sent: whole files, contact details", "timeout, retries, daily call cap"], fill=AI)
arrow(110, 61, 122, 71, "JSON request", ly=2.5)
arrow(122, 67, 110, 56, "JSON answer\n(ids only)", ly=-3)

# user
box(122, 36, 35, 20, "Procurement user", ["browser at http://127.0.0.1:<port>/", "chooses a product, presses",
    "Explain with AI, reads themes with", "file / sheet / row for every reason"], fill="white")
arrow(110, 39, 122, 39, "page + JSON", ly=1.8)

# stores
group(1, 2, 156, 25, "Two layouts")
box(3, 4, 74, 19, "Running from source (developers)", ["python src\\run_app.py      settings: .env (from .env.example), then settings.json",
    "cleaned data: output\\clean\\          AI log: logs\\ai_calls.jsonl",
    "sample: sample_data\\ (cut by sample_data\\make_sample.py)      tests: python -m pytest",
    "evaluation: python -m pce.evaluate      build: installer\\build.ps1, .github\\workflows\\release.yml"], fill=STORE)
box(81, 4, 74, 19, "Installed system (users)", ["PriceChangeExplainer-Setup-<version>.exe (Inno Setup) installs:",
    "  <install folder>\\PriceChangeExplainer.exe + _internal\\ (Python and libraries, PyInstaller)",
    "  <install folder>\\prompts\\, sample_data\\ (read only)",
    "%APPDATA%\\PriceChangeExplainer\\: settings.json (key), data\\clean\\, logs\\ai_calls.jsonl"], fill=STORE)

out = Path(__file__).with_name("architecture.png")
fig.savefig(out, bbox_inches="tight", facecolor="white")
print(f"written {out}")
