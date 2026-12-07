// Price Change Explainer - page logic.
// Safety rule: data from the files (supplier remarks, names) is only ever inserted with
// textContent, never as HTML, so text in a spreadsheet cannot run as code in the page.
"use strict";

const TOKEN = document.querySelector('meta[name="pce-token"]').content;
const $ = (id) => document.getElementById(id);
let current = null;        // the product comparison being shown
let lastAnswer = null;     // the last AI answer shown
let status = null;
let keyTested = false;
let useSample = false;

// ---------- small helpers ----------
function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") node.className = v;
    else if (k === "text") node.textContent = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else node.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat()) {
    if (c === null || c === undefined || c === false) continue;
    node.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return node;
}
const money = (x, d = 4) => (x === null || x === undefined ? "–" : x.toLocaleString("en-MY", { minimumFractionDigits: d, maximumFractionDigits: d }));
const signed = (x, d = 4) => (x === null || x === undefined ? "–" : (x > 0 ? "+" : x < 0 ? "−" : "") + money(Math.abs(x), d));
const pct = (x) => (x === null || x === undefined ? "–" : (x > 0 ? "+" : x < 0 ? "−" : "") + Math.abs(x).toFixed(2) + "%");
const dirClass = (x) => (x > 0 ? "dir-up" : x < 0 ? "dir-down" : "");

async function api(path, body) {
  const opts = body === undefined ? {} : {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-PCE-Token": TOKEN },
    body: JSON.stringify(body),
  };
  const resp = await fetch(path, opts);
  let data = {};
  try { data = await resp.json(); } catch (_) { /* not JSON */ }
  if (!resp.ok && !("ok" in data)) throw new Error(data.error || `The server answered ${resp.status}.`);
  return data;
}

function notice(text) { $("notice").textContent = text || ""; }

function setStatus(id, ok, text) {
  const p = $(id);
  p.textContent = text || "";
  p.className = "status" + (text ? (ok ? " ok" : " bad") : "");
}

// ---------- start ----------
async function start() {
  try {
    status = await api("/api/status");
  } catch (e) {
    notice("The program is not responding. Close it and open it again.");
    return;
  }
  if (!status.configured) { openSetup(true); return; }
  if (status.data_error) notice(status.data_error);
  await loadProducts();
}

async function loadProducts() {
  const tbody = $("products").tBodies[0];
  try {
    const data = await api("/api/products");
    tbody.replaceChildren();
    if (!data.products.length) {
      tbody.append(el("tr", {}, el("td", { colspan: 6, class: "empty", text: "No products found in the SAP export." })));
      return;
    }
    for (const p of data.products) {
      const open = () => openProduct(p.product_id);
      if (p.error) {
        tbody.append(el("tr", {}, el("td", {}, `${p.product_id} ${p.description}`),
          el("td", { colspan: 5, text: "Could not compare: " + p.error })));
        continue;
      }
      tbody.append(el("tr", { onclick: open },
        el("td", {}, el("button", { type: "button", class: "pick", onclick: (e) => { e.stopPropagation(); open(); } },
          `${p.description}`), el("span", { class: "src", text: p.product_id })),
        el("td", { class: "num", text: money(p.old) }),
        el("td", { class: "num", text: money(p.new) }),
        el("td", { class: "num " + dirClass(p.change), text: signed(p.change) }),
        el("td", { class: "num", text: pct(p.change_pct) }),
        el("td", { class: "num", text: `${p.items_up} / ${p.items_down}` + (p.checks_ok ? "" : " ⚠") })));
    }
  } catch (e) {
    tbody.replaceChildren(el("tr", {}, el("td", { colspan: 6, class: "empty", text: e.message })));
  }
}

// ---------- one product ----------
async function openProduct(pid) {
  notice("");
  let r;
  try { r = await api(`/api/products/${encodeURIComponent(pid)}`); }
  catch (e) { notice(e.message); return; }
  current = r;
  lastAnswer = null;
  $("overview").hidden = true;
  $("detail").hidden = false;
  $("detail-title").textContent = `${r.description} (${r.product_id})`;
  renderTiles(r);
  renderEffects(r);
  renderItems(r);
  $("answer").replaceChildren(el("p", { class: "hint" },
    "The comparison below is calculated from the files. Press ", el("strong", { text: "Explain with AI" }),
    " for a short explanation grouped by reason, with every reason traced to its file, sheet and row."));
  $("btn-again").hidden = true;
  $("btn-copy").hidden = true;
  $("btn-explain").hidden = false;
  $("detail-title").setAttribute("tabindex", "-1");
  $("detail-title").focus();
  window.scrollTo(0, 0);
}

function tile(label, value, delta, src) {
  return el("div", { class: "tile" },
    el("div", { class: "label", text: label }),
    el("div", { class: "value", text: value }),
    delta ? el("div", { class: "delta" }, delta) : null,
    src ? el("div", { class: "src", text: src }) : null);
}

function renderTiles(r) {
  $("tiles").replaceChildren(
    tile("Material cost 2025", "MYR " + money(r.old.material_cost), `costed ${r.old.costing_date}`, r.old.source),
    tile("Material cost 2026", "MYR " + money(r.new.material_cost), `SAP costing ${r.new.costing_date}`, r.new.source),
    tile("Change", "MYR " + signed(r.change), el("span", { class: dirClass(r.change), text: pct(r.change_pct) + " vs 2025" })),
    tile("Items", `${r.items_up} up · ${r.items_down} down`, `${r.items_same} unchanged`,
      r.all_checks_ok ? "All totals checked against the source files" : "⚠ Some checks failed"));
}

function renderEffects(r) {
  const e = r.effects;
  const rows = [
    ["Supplier price changes", e.supplier_price, "suppliers changed their price in their own currency"],
    ["Exchange rates", e.exchange_rate, "the currency moved; the supplier's price did not"],
    ["Supplier added or dropped", e.supplier_mix, "the cost is the average of the item's suppliers"],
    ["Quantity changes", e.quantity, "the BOM uses more or fewer of an item"],
  ].filter(([, v]) => Math.abs(v) >= 0.00005);
  $("effects").replaceChildren(el("section", { class: "card", "aria-labelledby": "fx-title" },
    el("h3", { id: "fx-title", text: "Where the change comes from" }),
    el("table", {},
      el("caption", { class: "visually-hidden", text: "Change split by cause" }),
      el("tbody", {}, rows.map(([name, v, help]) => el("tr", {},
        el("th", { scope: "row" }, name, el("span", { class: "src", text: help })),
        el("td", { class: "num " + dirClass(v), text: "MYR " + signed(v) }),
        el("td", { class: "num", text: r.change ? (v / r.change * 100).toFixed(1) + "% of the change" : "" })))))));
}

function renderItems(r) {
  const tbody = $("items").tBodies[0];
  tbody.replaceChildren();
  const changed = r.items.filter((i) => i.direction !== "same");
  const maxAbs = Math.max(...changed.map((i) => Math.abs(i.delta)), 0.0001);
  for (const i of changed) {
    const width = (Math.abs(i.delta) / maxAbs) * 50;
    const barFill = el("span", { class: i.delta >= 0 ? "up" : "down" });
    barFill.style.width = `${width}%`;     // set via script: the security policy blocks inline style attributes
    const detailRow = el("tr", { class: "reasons", hidden: true }, el("td", { colspan: 5 }, itemDetail(i)));
    const toggle = el("button", { type: "button", class: "link", "aria-expanded": "false" }, "Show reasons");
    toggle.addEventListener("click", () => {
      const open = detailRow.hidden;
      detailRow.hidden = !open;
      toggle.setAttribute("aria-expanded", String(open));
      toggle.textContent = open ? "Hide reasons" : "Show reasons";
    });
    const nFlags = i.flags.length + i.suppliers.reduce((n, s) => n + s.flags.length +
      s.events_2026.reduce((m, e) => m + e.flags.length, 0), 0);
    tbody.append(el("tr", {},
      el("td", {}, el("strong", { text: i.description }), el("span", { class: "src", text: `${i.part_id} · qty ${i.qty_new} ${i.uom || ""}` }),
        toggle, nFlags ? el("span", { class: "src", text: `⚠ ${nFlags} warning${nFlags > 1 ? "s" : ""}` }) : null),
      el("td", { class: "num", text: `${money(i.unit_old, 5)} → ${money(i.unit_new, 5)}` }),
      el("td", { class: "num " + dirClass(i.delta), text: signed(i.delta) }),
      el("td", { class: "num", text: i.share_of_change_pct === null ? "–" : i.share_of_change_pct.toFixed(1) + "%" }),
      el("td", { title: `${i.description}: MYR ${signed(i.delta)}` },
        el("div", { class: "bar", "aria-hidden": "true" }, barFill))));
    tbody.append(detailRow);
  }
  const same = r.items.length - changed.length;
  $("unchanged").textContent = same ? `${same} item${same > 1 ? "s" : ""} did not change in cost.` : "";
}

function eventLine(e) {
  return el("li", {},
    el("span", { class: dirClass(e.change_pct) }, `${e.effective_date}: ${pct(e.change_pct)} `),
    e.reason && e.reason_status !== "blank"
      ? el("span", { class: "quote", text: `“${e.reason}”` })
      : el("span", { class: "noreason", text: "No reason recorded" }),
    e.myr_effect !== null && e.myr_effect !== undefined ? ` (MYR ${signed(e.myr_effect)})` : "",
    el("span", { class: "src", text: e.source }),
    e.flags.map((f) => el("span", { class: "flag", text: f })));
}

function itemDetail(i) {
  return el("div", {},
    i.flags.map((f) => el("span", { class: "flag", text: f })),
    i.suppliers.map((s) => el("div", { class: "supplier" },
      el("div", {}, el("span", { class: "name", text: s.vendor_name || "Unknown supplier" }),
        ` (${s.currency}) ${s.old_price ?? "–"} → ${s.new_price ?? "–"} per ${s.new_per || s.old_per || 1}`,
        ` · adds MYR ${signed(s.contribution_myr)}`,
        Math.abs(s.effects_myr.exchange_rate) >= 0.00005 ? ` (of which exchange rate MYR ${signed(s.effects_myr.exchange_rate)})` : "",
        s.status !== "both years" ? ` · ${s.status}` : ""),
      s.flags.map((f) => el("span", { class: "flag", text: f })),
      s.events_2026.length
        ? el("ul", { class: "events" }, s.events_2026.map(eventLine))
        : el("p", { class: "hint", text: "No 2026 price change recorded for this supplier." }),
      s.quotes_2027.length ? el("details", {}, el("summary", { text: "2027 quotes" }),
        el("ul", { class: "events" }, s.quotes_2027.map(eventLine))) : null)));
}

// ---------- AI explanation ----------
async function runExplain(refresh = false) {
  if (!current) return;
  const btn = $("btn-explain");
  btn.disabled = true; $("btn-again").disabled = true;
  $("ai-progress").hidden = false;
  const started = Date.now();
  const tick = setInterval(() => {
    const s = Math.round((Date.now() - started) / 1000);
    $("ai-progress-text").textContent = `Asking the AI… ${s}s (usually 15–30 seconds). The comparison below is already complete.`;
  }, 1000);
  try {
    const a = await api(`/api/products/${encodeURIComponent(current.product_id)}/explain`, { refresh });
    if (a.error) throw new Error(a.error);
    lastAnswer = a;
    renderAnswer(a);
    if (a.key_rejected) {
      notice("The AI service rejected your key. Enter a new key in Settings.");
      openSetup(false);
    }
  } catch (e) {
    $("answer").replaceChildren(el("p", { class: "banner", text: e.message }));
  } finally {
    clearInterval(tick);
    $("ai-progress").hidden = true;
    $("ai-progress-text").textContent = "Asking the AI…";
    btn.disabled = false; $("btn-again").disabled = false;
  }
}

function reasonItem(r) {
  return el("li", {},
    el("span", { class: dirClass(r.change_pct) }, `${r.part} · ${r.supplier} · ${r.date} · ${pct(r.change_pct)}`),
    r.myr_effect !== null && r.myr_effect !== undefined ? ` · MYR ${signed(r.myr_effect)}` : "",
    el("br"),
    r.reason && r.reason_status !== "blank"
      ? el("span", { class: "quote", text: `“${r.reason}”` })
      : el("span", { class: "noreason", text: "No reason recorded" }),
    el("span", { class: "src", text: `${r.id} · ${r.source}` }),
    r.flags.map((f) => el("span", { class: "flag", text: f })));
}

function renderAnswer(a) {
  const m = a.meta;
  const parts = [];
  if (m.mode !== "ai") {
    parts.push(el("p", { class: "banner", text: `AI not available: ${m.fallback_reason}. Showing an automatic summary: reasons are grouped by keywords, and the numbers and raw reasons are complete.` }));
  }
  parts.push(el("p", { class: "headline", text: a.headline }));
  for (const t of a.themes) {
    parts.push(el("div", { class: "theme" },
      el("h4", {}, el("span", { text: t.theme }), el("span", { class: "num " + dirClass(t.myr), text: "MYR " + signed(t.myr) })),
      t.explanation ? el("p", { text: t.explanation }) : null,
      el("ul", {}, t.reasons.map(reasonItem))));
  }
  if (Math.abs(a.exchange_rate.myr) >= 0.0001) {
    parts.push(el("div", { class: "theme" },
      el("h4", {}, el("span", { text: "Exchange rates" }), el("span", { class: "num " + dirClass(a.exchange_rate.myr), text: "MYR " + signed(a.exchange_rate.myr) })),
      el("p", { text: a.exchange_rate.note || "The currency moved; suppliers did not change these prices." })));
  }
  if (a.unexplained.length) {
    const reasons = a.unexplained.flatMap((u) => u.reasons.map((r) => ({ ...r, note: u.note })));
    const total = a.unexplained.reduce((s, u) => s + (u.myr || 0), 0);
    parts.push(el("div", { class: "theme" },
      el("h4", {}, el("span", { text: "Not explained by any recorded reason" }), el("span", { class: "num " + dirClass(total), text: "MYR " + signed(total) })),
      el("p", { class: "hint", text: "These price changes have no usable reason in the price lists. Ask the supplier or the item manager." }),
      el("ul", {}, reasons.map((r) => { const li = reasonItem(r); li.append(el("span", { class: "src", text: r.note })); return li; }))));
  }
  if (a.ai_data_warnings.length || a.checked_warnings.length) {
    parts.push(el("div", { class: "theme" }, el("h4", { text: "Warnings" }),
      el("ul", {}, a.ai_data_warnings.map((w) => el("li", { text: w }))),
      el("details", {}, el("summary", { text: `All ${a.checked_warnings.length} warnings found by the checks` }),
        el("ul", {}, a.checked_warnings.map((w) => el("li", { text: w }))))));
  }
  const o = a.outlook_2027;
  parts.push(el("div", { class: "theme" }, el("h4", { text: "What is likely next (2027 quotes)" }),
    el("p", { text: o.note || `Estimated MYR ${money(o.estimated_material_cost_2027)} (${pct(o.change_pct)}).` }),
    o.suppliers_without_a_2027_price.length ? el("p", { class: "hint", text: "Still waiting on: " + o.suppliers_without_a_2027_price.join(", ") }) : null));
  const usage = m.usage && m.usage.input_tokens ? ` · ${m.usage.input_tokens} tokens in, ${m.usage.output_tokens} out` : "";
  parts.push(el("div", { class: "meta" },
    el("p", { text: `${m.mode === "ai" ? "AI model " + m.model : "No AI"} · prompt ${m.prompt_version} · ${m.seconds}s${usage}. Numbers, quotes and sources come from the files, not from the AI.` }),
    m.validation_problems.length ? el("details", {}, el("summary", { text: `${m.validation_problems.length} problem(s) found in the AI reply and corrected` }),
      el("ul", {}, m.validation_problems.map((p) => el("li", { text: p })))) : el("p", { text: "All answer checks passed." })));
  $("answer").replaceChildren(...parts);
  $("btn-explain").hidden = true;
  $("btn-again").hidden = false;
  $("btn-copy").hidden = false;
}

function answerAsText(a) {
  const L = [];
  L.push(`${a.product} (${a.product_id})`);
  L.push(`Material cost 2025: MYR ${money(a.old_material_cost)} | 2026: MYR ${money(a.new_material_cost)} | change MYR ${signed(a.change)} (${pct(a.change_pct)})`);
  L.push("", a.headline);
  for (const t of a.themes) {
    L.push("", `${t.theme} (MYR ${signed(t.myr)})`);
    if (t.explanation) L.push(t.explanation);
    for (const r of t.reasons) L.push(`- ${r.part}, ${r.supplier}, ${r.date}, ${pct(r.change_pct)}: "${r.reason}" [${r.source}]`);
  }
  if (Math.abs(a.exchange_rate.myr) >= 0.0001) L.push("", `Exchange rates (MYR ${signed(a.exchange_rate.myr)}): ${a.exchange_rate.note}`);
  if (a.unexplained.length) {
    L.push("", "Not explained by any recorded reason:");
    for (const u of a.unexplained) for (const r of u.reasons) L.push(`- ${r.part}, ${r.supplier}, ${r.date}, ${pct(r.change_pct)}: ${u.note} [${r.source}]`);
  }
  if (a.ai_data_warnings.length) { L.push("", "Warnings:"); a.ai_data_warnings.forEach((w) => L.push("- " + w)); }
  if (a.outlook_2027.note) L.push("", "2027: " + a.outlook_2027.note);
  return L.join("\n");
}

// ---------- setup pop-up ----------
function openSetup(firstRun) {
  const d = $("setup");
  keyTested = false;
  $("f-key").value = "";
  $("f-key").placeholder = status && status.key !== "(not set)" ? `Saved key ${status.key} (leave empty to keep it)` : "Paste your key here";
  $("f-model").value = (status && status.model) || "";
  $("f-exports").value = (status && status.exports_dir) || "";
  $("f-company").value = (status && status.company_dir) || "";
  setSample(!!(status && status.use_sample));
  $("btn-sample").disabled = !(status && status.sample_available);
  $("sample-note").textContent = status && status.sample_available
    ? "Try the system with a small fictional sample instead of your own folders."
    : "The sample data is not included in this copy.";
  ["key-status", "exports-status", "company-status", "save-status"].forEach((id) => setStatus(id, true, ""));
  $("btn-cancel").hidden = firstRun;
  $("setup-title").textContent = firstRun ? "Welcome: set up Price Change Explainer" : "Settings";
  updateSave();
  if (!d.open) d.showModal();
  if ($("f-exports").value) checkFolder("exports");
  if ($("f-company").value) checkFolder("company");
  $("f-key").focus();
}

function setSample(on) {
  useSample = on;
  $("btn-sample").setAttribute("aria-pressed", String(on));
  $("btn-sample").textContent = on ? "Using sample data (press to use my folders)" : "Use sample data";
  $("folders").disabled = on;
  updateSave();
}

const folderOk = { exports: false, company: false };
async function checkFolder(kind) {
  const input = kind === "exports" ? $("f-exports") : $("f-company");
  const id = kind === "exports" ? "exports-status" : "company-status";
  if (!input.value.trim()) { folderOk[kind] = false; setStatus(id, false, ""); updateSave(); return; }
  try {
    const r = await api("/api/setup/check-folder", { kind, path: input.value.trim() });
    folderOk[kind] = !!r.ok;
    setStatus(id, r.ok, r.message);
  } catch (e) { folderOk[kind] = false; setStatus(id, false, e.message); }
  updateSave();
}

function updateSave() {
  const foldersReady = useSample || (folderOk.exports && folderOk.company);
  $("btn-save").disabled = !(keyTested && foldersReady);
}

async function testKey() {
  setStatus("key-status", true, "Testing…");
  $("btn-test-key").disabled = true;
  try {
    const r = await api("/api/setup/test-key", { api_key: $("f-key").value.trim(), model: $("f-model").value.trim() });
    keyTested = !!r.ok;
    setStatus("key-status", r.ok, r.message);
  } catch (e) { keyTested = false; setStatus("key-status", false, e.message); }
  $("btn-test-key").disabled = false;
  updateSave();
}

async function saveSetup() {
  setStatus("save-status", true, "Saving and reading the files…");
  $("btn-save").disabled = true;
  try {
    const r = await api("/api/setup/save", {
      api_key: $("f-key").value.trim(), model: $("f-model").value.trim(), use_sample: useSample,
      exports_dir: $("f-exports").value.trim(), company_dir: $("f-company").value.trim(),
    });
    if (!r.ok) { setStatus("save-status", false, r.message); updateSave(); return; }
    $("f-key").value = "";
    $("setup").close();
    status = await api("/api/status");
    notice("");
    backToList();
    await loadProducts();
  } catch (e) { setStatus("save-status", false, e.message); updateSave(); }
}

// ---------- data checks ----------
async function openChecks() {
  const body = $("checks-body");
  body.replaceChildren(el("p", { text: "Loading…" }));
  $("checks").showModal();
  try {
    const d = await api("/api/data-checks");
    const sev = (s) => d.issues.filter((i) => i.severity === s).length;
    body.replaceChildren(
      el("p", { class: "hint", text: `Problems found while reading the files: ${sev("error")} errors, ${sev("warning")} warnings, ${sev("info")} notes. The source files are never changed; each problem points to its file and row.` }),
      el("h3", { text: `Excel price lists vs SAP (${d.conflicts.length} conflicts)` }),
      el("div", { class: "table-wrap" }, el("table", {},
        el("thead", {}, el("tr", {}, ["Item", "Supplier", "Date", "Excel", "SAP", "Problem", "Source"].map((h) => el("th", { scope: "col", text: h })))),
        el("tbody", {}, d.conflicts.map((c) => el("tr", {},
          el("td", { text: c.item_id }), el("td", { text: c.vendor_name }), el("td", { text: c.effective_date }),
          el("td", { class: "num", text: `${c.excel_price}/${c.excel_per}` }),
          el("td", { class: "num", text: c.sap_price === null ? "–" : `${c.sap_price}/${c.sap_per}` }),
          el("td", { text: c.problem }), el("td", { class: "src", text: `${c.source_file}, row ${c.source_row}` })))))),
      el("h3", { text: "All problems found" }),
      el("div", { class: "table-wrap" }, el("table", {},
        el("thead", {}, el("tr", {}, ["Severity", "File", "Sheet", "Row", "Problem"].map((h) => el("th", { scope: "col", text: h })))),
        el("tbody", {}, d.issues.map((i) => el("tr", {},
          el("td", { text: i.severity }), el("td", { class: "src", text: i.file }), el("td", { text: i.sheet || "" }),
          el("td", { class: "num", text: i.row || "" }), el("td", { text: i.message })))))));
  } catch (e) { body.replaceChildren(el("p", { class: "banner", text: e.message })); }
}

function backToList() {
  current = null;
  $("detail").hidden = true;
  $("overview").hidden = false;
}

// ---------- wiring ----------
document.addEventListener("DOMContentLoaded", () => {
  $("btn-back").addEventListener("click", backToList);
  $("btn-explain").addEventListener("click", () => runExplain(false));
  $("btn-again").addEventListener("click", () => runExplain(true));
  $("btn-copy").addEventListener("click", async () => {
    if (!lastAnswer) return;
    try { await navigator.clipboard.writeText(answerAsText(lastAnswer)); notice("Answer copied. Paste it into an email or a document."); }
    catch (_) { notice("Copy failed. Select the text on the page and copy it instead."); }
  });
  $("btn-settings").addEventListener("click", () => openSetup(false));
  $("btn-checks").addEventListener("click", openChecks);
  $("btn-close-checks").addEventListener("click", () => $("checks").close());
  $("btn-reload").addEventListener("click", async () => {
    notice("Reading the files again…");
    try {
      const r = await api("/api/reload", {});
      notice(r.message);
      backToList();
      await loadProducts();
    } catch (e) { notice(e.message); }
  });
  $("btn-show-key").addEventListener("click", () => {
    const show = $("f-key").type === "password";
    $("f-key").type = show ? "text" : "password";
    $("btn-show-key").setAttribute("aria-pressed", String(show));
    $("btn-show-key").textContent = show ? "Hide" : "Show";
  });
  $("btn-test-key").addEventListener("click", testKey);
  $("f-key").addEventListener("input", () => { keyTested = false; setStatus("key-status", true, ""); updateSave(); });
  $("f-model").addEventListener("input", () => { keyTested = false; updateSave(); });
  $("f-exports").addEventListener("change", () => checkFolder("exports"));
  $("f-company").addEventListener("change", () => checkFolder("company"));
  document.querySelectorAll("[data-pick]").forEach((b) => b.addEventListener("click", async () => {
    const input = $(b.dataset.pick);
    const r = await api("/api/setup/pick-folder", {});
    if (r.path) { input.value = r.path; checkFolder(b.dataset.pick === "f-exports" ? "exports" : "company"); }
    else if (r.message) setStatus(b.dataset.pick === "f-exports" ? "exports-status" : "company-status", false, r.message);
  }));
  $("btn-sample").addEventListener("click", () => setSample(!useSample));
  $("btn-save").addEventListener("click", saveSetup);
  $("btn-cancel").addEventListener("click", () => $("setup").close());
  $("setup").addEventListener("cancel", (e) => { if (!status || !status.configured) e.preventDefault(); });
  start();
});
