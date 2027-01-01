"""Self-contained offline AURA verification reports."""

import json
from decimal import Decimal


_FIELDS = {"id", "suite", "name", "status", "detail", "ms"}
_STATUSES = ("PASS", "FAIL", "ERROR", "NOT_TESTED")


def render(rows) -> str:
    """Build a report from up to 5000 checks. Durations are in milliseconds."""
    if not isinstance(rows, list) or len(rows) > 5000:
        raise ValueError("Expected a list of at most 5000 cases")
    seen = set()
    records = []
    for index, row in enumerate(rows):
        if not isinstance(row, dict) or row.keys() != _FIELDS:
            raise ValueError(f"Invalid fields in row {index}")
        for key in _FIELDS - {"ms"}:
            value = row[key]
            if not isinstance(value, str) or (key != "detail" and not value.strip()):
                raise ValueError(f"Invalid {key} in row {index}")
        if row["status"] not in _STATUSES or row["id"] in seen:
            raise ValueError(f"Unknown status or duplicate id in row {index}")
        seen.add(row["id"])
        ms = row["ms"]
        if ms is not None and (type(ms) is not int or ms < 0):
            raise ValueError(f"Invalid duration in row {index}")
        # Decimal strings preserve integer precision in JavaScript.
        records.append({**row, "ms": None if ms is None else str(Decimal(ms))})

    # A literal less-than could end the script element before JSON.parse runs.
    data = json.dumps(records, ensure_ascii=True, separators=(",", ":"))
    return _PAGE.replace("__DATA__", data.replace("<", r"\u003c"))


_PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Verification results · AURA</title>
<style>
:root {
  --paper:#f7f7f3; --ink:#182622; --muted:#5e6965; --line:#dee3dd; --accent:#106959;
  --mono:"SFMono-Regular",Consolas,"Liberation Mono",monospace;
  font:15px/1.45 "DM Sans","Segoe UI",system-ui,sans-serif;
  color:var(--ink); background:var(--paper); font-variant-numeric:tabular-nums;
}
* {box-sizing:border-box}
body,h1,h2,p,pre {margin:0}
button,select,input {font:inherit; color:inherit; border:none; background:none}
button,select {cursor:pointer}
button {padding:0}
button:focus,input:focus,select:focus {
  outline:3px solid #239483; outline-offset:3px
}
svg {width:18px; height:18px; stroke:currentColor; stroke-width:1.8;
     stroke-linecap:round; stroke-linejoin:round; fill:none; flex:none}
[hidden] {display:none!important}
.wrap {width:90%; max-width:1160px; margin:auto}
header {border-bottom:1px solid var(--line); background:#fffefa}
header .wrap,.headline,.section-head,.inline,.wordmark,.chip,.toggle,.blank {
  display:flex; align-items:center
}
header .wrap {height:70px}
.product {margin-left:18px}
.wordmark {font:700 21px "Manrope",system-ui,sans-serif; letter-spacing:.12em}
.wordmark svg {width:34px; height:34px; margin-right:10px; color:var(--accent); stroke:none; fill:currentColor}
.product {padding-left:18px; border-left:1px solid #d5d9d3; color:#48554f}
.inline svg {margin-right:7px}
.offline {margin-left:auto; color:var(--muted); font-size:13px}
main {padding:40px 0 64px}
.headline,.section-head {justify-content:space-between}
h1,h2,.rate strong {font-family:"Manrope","DM Sans",system-ui,sans-serif; line-height:1.2}
h1 {font-size:clamp(31px,3.1vw,43px); letter-spacing:-.047em}
.stats {display:flex; align-items:center; font-size:14px; color:#495853}
.stats svg {color:#74807b}
.stats .inline + .inline {margin-left:20px}
.compare {display:flex; align-items:center; margin:20px 0 -6px}
.runs {display:grid; grid-auto-flow:column; grid-auto-columns:auto; flex:none; grid-gap:3px;
       padding:3px; border:1px solid #d9ded8; background:#eaece7; border-radius:11px}
.runs button {padding:7px 16px; color:#495851; border-radius:8px; font-weight:700; font-size:14px}
.runs button:hover {background:#f3f6f2}
.runs button[aria-pressed=true] {background:#146b5a; color:white; box-shadow:0 1px 3px #233f3524}
.runs span {margin-left:7px; font-size:12px; font-weight:400}
.compare p {margin-left:20px; font-size:14px; color:#52625a}
.compare b {color:var(--ink)}
.summary,.results {
  background:white; border:1px solid var(--line); border-radius:15px;
  box-shadow:0 2px 3px #1b322308,0 6px 20px #1b322303
}
.summary {
  display:grid; grid-template-columns:210px minmax(0,1fr); align-items:center; gap:36px;
  padding:27px 34px; margin:24px 0 34px
}
.rate {border-right:1px solid var(--line); color:var(--muted); font-size:14px}
.rate strong {display:block; font-size:46px; color:var(--ink); letter-spacing:-.05em; margin-bottom:4px}
.rate small {font-size:.66em; margin-left:2px}
.rate span {display:block; font-size:13px}
.PASS {--solid:#14816a; --soft:#e4f4eb; --text:#116148}
.FAIL {--solid:#df5548; --soft:#ffebe6; --text:#a72f25}
.ERROR {--solid:#e9a22b; --soft:#fff2d6; --text:#894f00}
.NOT_TESTED {--solid:#aeb7b4; --soft:#eff1f0; --text:#4e5c56}
.bar {display:flex; height:30px}
.bar i {flex:var(--n) 1 0%; background:var(--solid); border-radius:2px; min-width:2px}
.bar i + i {margin-left:3px}
.bar:empty {background:#eef0ed; border-radius:4px}
.legend {display:flex; justify-content:space-between; margin-top:20px}
.legend div {display:flex; align-items:center; color:#4a5853; font-size:14px}
.legend b {font-size:17px; color:var(--ink); margin-right:7px}
.legend div::before {content:""; width:10px; height:10px; border-radius:3px;
                     margin-right:8px; background:var(--solid)}
h2 {font-size:23px; letter-spacing:-.035em}
#count {font-size:14px; color:var(--muted); margin-right:auto; padding-left:12px}
.action {color:var(--accent); font-weight:700; font-size:14px; padding:6px 2px}
.action:hover {text-decoration:underline; text-underline-offset:4px}
.action svg {width:17px}
#expand[aria-pressed=true] svg {transform:rotate(180deg)}
.tools {display:grid; grid-template-columns:1fr 188px 208px auto; gap:12px; margin:15px 0 18px}
.control {position:relative; min-width:0}
.control svg,.shortcut {position:absolute; top:50%; transform:translateY(-50%); pointer-events:none}
.control svg {left:14px; color:var(--muted)}
.control .arrow {left:auto; right:12px; width:16px; color:var(--ink)}
.control input,.control select {
  width:100%; height:44px; border-radius:9px; padding:0 34px 0 42px; border:1px solid #d3d9d3;
  background:white; -webkit-appearance:none; appearance:none; font-size:14px; box-shadow:0 1px 2px #17332b05
}
.control input {padding-right:12px}
.control input:hover,.control select:hover {border-color:#899791}
.control input::placeholder {color:#687570}
.shortcut {right:13px; font:13px var(--mono); border:1px solid var(--line);
  border-radius:5px; padding:2px 6px; color:var(--muted)}
input:focus ~ .shortcut,input:not(:placeholder-shown) ~ .shortcut {display:none}
#reset {justify-content:center; padding-left:9px; padding-right:9px}
table {border-collapse:collapse; width:100%; table-layout:fixed; text-align:left}
th,td {padding:14px 20px}
th {font-size:12px; color:#586560; letter-spacing:.055em; text-transform:uppercase;
  background:#f0f2ee; padding-top:13px; padding-bottom:13px}
th:first-child {width:41%; border-top-left-radius:14px}
th:nth-child(2) {width:23%}
th:nth-child(3) {width:17%}
th:last-child {width:60px; border-top-right-radius:14px}
td {border-top:1px solid #e7eae5; overflow-wrap:anywhere}
tr[data-id] {cursor:pointer}
tr[data-id]:hover,tr.open,.detail {background:#f8fbf8}
tr[data-id]:last-child td:first-child {border-bottom-left-radius:14px}
tr[data-id]:last-child td:last-child {border-bottom-right-radius:14px}
td:first-child,th:first-child {padding-left:24px}
.name {font-weight:700; letter-spacing:-.01em}
.identifier {font:12px/1.45 var(--mono); color:var(--muted); margin-top:3px}
.name,.identifier,.suite {white-space:pre-wrap}
.suite {font-size:14px; color:#46534f}
.chip { width:fit-content; padding:4px 10px 4px 8px; border-radius:30px;
       background:var(--soft); color:var(--text); font-weight:700; font-size:13px}
.chip svg {margin-right:6px; width:16px; height:16px; stroke-width:2.3}
.duration {text-align:right}
td.duration {font:14px var(--mono); color:#394841}
.toggle {justify-content:center; width:34px; height:34px; margin:-7px; border-radius:7px; color:var(--muted)}
.toggle:hover {background:#e6eee9; color:var(--accent)}
.open .toggle svg {transform:rotate(180deg)}
.detail td {padding-top:0; border:0}
pre {font:13px/1.6 var(--mono); padding:15px 18px; border-radius:7px; background:#eff3ef;
     white-space:pre-wrap; overflow-wrap:anywhere; border-left:3px solid var(--solid)}
.blank {flex-direction:column; padding:50px 18px; text-align:center; color:var(--muted)}
.blank > * + * {margin-top:8px}
.blank svg {width:30px; height:30px}
.blank b {color:var(--ink); font-size:18px}
@media(max-width:950px){
  .wrap {width:94%}
  .summary {grid-template-columns:150px 1fr; padding:24px; gap:22px}
  .rate strong {font-size:38px}
  th,td {padding-left:10px; padding-right:10px}
  th:first-child {width:37%}
  th:last-child {width:48px}
  th:nth-child(3) {width:19%}
  .tools {grid-template-columns:1fr 166px 185px auto; gap:8px}
  .shortcut {display:none}
}
@media(max-width:760px){
  .wrap {width:calc(100% - 36px)}
  header .wrap {height:58px}
  .wordmark {font-size:16px}
  .wordmark svg {width:27px; height:27px; margin-right:6px}
  .product {font-size:13px; margin-left:11px; padding-left:11px}
  .offline {font-size:12px}
  .inline svg {margin-right:5px}
  .offline svg {width:15px}
  main {padding:25px 0}
  .headline {align-items:flex-start; flex-direction:column}
  .stats {font-size:13px; margin-top:8px}
  .stats .inline + .inline {margin-left:14px}
  .compare {display:block; margin-top:15px}
  .runs button {font-size:13px; padding:8px 3px}
  .runs span {margin-left:4px}
  .compare p {font-size:13px; margin:10px 0 0}
  .stats svg {width:16px}
  .summary {display:block; padding:16px 18px 18px; margin:17px 0 22px}
  .rate {display:flex; align-items:baseline; border:0}
  .rate strong {font-size:34px; margin-right:12px}
  .bar {height:21px; margin-top:9px}
  .bar i {min-width:1px; border-radius:1px}
  .bar i + i {margin-left:1px}
  .legend {display:grid; grid-template-columns:1fr 1fr; gap:9px 16px; margin-top:14px}
  .legend div {justify-self:start; font-size:13px}
  .legend b {margin-right:5px}
  .legend b {font-size:15px}
  h2 {font-size:20px}
  #count {font-size:13px; padding-left:8px}
  .action {font-size:13px}
  .tools {grid-template-columns:1fr 1fr; margin:10px 0 14px}
  .search {grid-row:1; grid-column:1/-1; margin-right:72px}
  #reset {grid-column:2; grid-row:1; justify-self:end; padding:0}
  .control select {padding-left:12px; padding-right:22px; font-size:14px}
  .control:not(.search) svg:first-child {display:none}
  .control .arrow {right:7px}
  .control input {font-size:16px; padding-left:35px}
  .control input::placeholder {font-size:14px}
  .search svg {left:10px}
  table,tbody,.detail,.detail td {display:block}
  thead {position:absolute; width:1px; height:1px; overflow:hidden; clip-path:inset(50%)}
  tr[data-id] {display:grid; grid-template-columns:1fr auto 24px; align-items:center;
    border-top:1px solid var(--line); padding:15px 16px; gap:9px 12px}
  tr[data-id]:first-child {border:0; border-radius:14px 14px 0 0}
  td,td:first-child {border:0; padding:0; min-width:0}
  td:first-child {grid-column:1/3}
  .suite {grid-column:1; font-size:13px}
  td.duration {font-size:12px; grid-row:2; grid-column:2/4; max-width:100px}
  td:nth-child(3) {grid-row:3; grid-column:1/4}
  td:last-child {grid-column:3; grid-row:1; align-self:start}
  .detail td {padding:0 14px 14px}
  .toggle {width:40px; height:40px; margin:-9px}
  .chip {font-size:12px; padding:3px 8px}
}
@media(max-width:360px){
  .offline {display:none}
  .tools {grid-template-columns:1fr}
  .search {margin:0}
  #reset {grid-column:1; grid-row:auto; justify-self:start}
  .section-head {flex-wrap:wrap}
}
</style>
</head>
<body>
<svg style="display:none" aria-hidden="true">
  <symbol id="down" viewBox="0 0 24 24"><path d="m6 9 6 6 6-6"/></symbol>
  <symbol id="pass" viewBox="0 0 24 24"><circle cx="12" cy="12" r="9.3"/><path d="m8 12 3 3 5-6"/></symbol>
  <symbol id="fail" viewBox="0 0 24 24"><circle cx="12" cy="12" r="9.3"/><path d="m9 9 6 6m0-6-6 6"/></symbol>
  <symbol id="error" viewBox="0 0 24 24"><path d="M10.3 4a2 2 0 0 1 3.4 0l8.1 14a2 2 0 0 1-1.7 3H3.9a2 2 0 0 1-1.7-3Z M12 10v4m0 3v.1"/></symbol>
  <symbol id="not_tested" viewBox="0 0 24 24"><circle cx="12" cy="12" r="9.3"/><path d="M8 12h8"/></symbol>
  <symbol id="magnify" viewBox="0 0 24 24"><circle cx="10" cy="10" r="7"/><path d="m15 15 6 6"/></symbol>
</svg>
<header>
  <div class="wrap">
    <div class="wordmark">
      <svg viewBox="0 0 36 36" aria-hidden="true">
        <path d="M1 32 16 4h5L7 32Z M10 32 22.5 8 35 32h-7L22.5 21 17 32Z"/>
        <path d="M20 32h5l-2.5-5Z"/>
      </svg>AURA
    </div>
    <span class="product">Verification</span>
    <span class="inline offline">
      <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 3h9l5 5v13H5ZM14 3v6h5M8 14l3 3 5-5"/></svg>
      Offline report
    </span>
  </div>
</header>
<main class="wrap">
  <div class="headline">
    <h1>Verification results</h1>
    <div class="stats">
      <span class="inline"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="m2 7 10-5 10 5-10 5ZM2 12l10 5 10-5M2 17l10 5 10-5"/></svg><span id="suites"></span></span>
      <span class="inline"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 4h7v7H3ZM14 4h7v7h-7ZM3 15h7v6H3ZM14 15h7v6h-7Z"/></svg><span id="total"></span></span>
    </div>
  </div>
  <div class="compare" hidden>
    <div class="runs" role="group" aria-label="Compare runs" aria-describedby="comparison"></div>
    <p id="comparison"></p>
  </div>
  <section class="summary" aria-label="Outcomes for visible cases">
    <div class="rate" title="Passed ÷ executed. Not tested cases are excluded.">
      <strong id="percent"></strong>
      <div>Pass rate<span id="executed"></span></div>
    </div>
    <div>
      <div class="bar" aria-hidden="true"></div>
      <div class="legend"></div>
    </div>
  </section>
  <div class="section-head">
    <h2>Test cases</h2>
    <span id="count" role="status"></span>
    <button class="inline action" id="expand">
      <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m6 10 6-6 6 6m-12 4 6 6 6-6"/></svg>
      <span>Expand all</span>
    </button>
  </div>
  <div class="tools">
    <div class="control search">
      <input type="search" id="search" placeholder="Search test cases…" aria-label="Search IDs, suites, names and details" autocomplete="off">
      <svg aria-hidden="true"><use href="#magnify"/></svg><kbd class="shortcut">/</kbd>
    </div>
    <div class="control">
      <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 6h18M6 12h12M10 18h4"/></svg>
      <select id="status" aria-label="Filter by status">
        <option value="ALL">All statuses</option>
        <option value="PASS">Pass</option><option value="FAIL">Fail</option>
        <option value="ERROR">Error</option><option value="NOT_TESTED">Not tested</option>
      </select>
      <svg class="arrow" aria-hidden="true"><use href="#down"/></svg>
    </div>
    <div class="control">
      <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 4v16m-4-4 4 4 4-4m1-11h9m-9 5h6m-6 5h3"/></svg>
      <select id="sort" aria-label="Sort test cases">
        <option value="original">Original order</option>
        <option value="duration-desc">Longest first</option>
        <option value="duration-asc">Shortest first</option>
        <option value="name">Name (A–Z)</option>
      </select>
      <svg class="arrow" aria-hidden="true"><use href="#down"/></svg>
    </div>
    <button class="inline action" id="reset">
      <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 4v6h6M3.5 10a8.6 8.6 0 1 1 1 7"/></svg>Reset
    </button>
  </div>
  <div class="results">
    <table aria-label="Test cases">
      <thead><tr>
        <th scope="col">Test case</th><th scope="col">Suite</th>
        <th scope="col">Status</th><th scope="col" class="duration">Duration</th>
        <th scope="col" aria-label="Details"></th>
      </tr></thead>
      <tbody></tbody>
    </table>
    <div class="blank" hidden>
      <svg aria-hidden="true"><use href="#magnify"/></svg>
      <b>No matching test cases</b>
      <p>Try a different search or reset the filters.</p>
    </div>
  </div>
</main>
<template id="case-row">
  <tr>
    <td><div class="name"></div><div class="identifier"></div></td>
    <td class="suite"></td>
    <td><span class="chip"><svg aria-hidden="true"><use/></svg><span></span></span></td>
    <td class="duration"></td>
    <td><button class="toggle"><svg aria-hidden="true"><use href="#down"/></svg></button></td>
  </tr>
</template>
<script type="application/json" id="data">__DATA__</script>
<script>
"use strict";
const get = selector => document.querySelector(selector);
const cases = JSON.parse(get("#data").textContent);
const search = get("#search"), statusFilter = get("#status"), sort = get("#sort");
const body = get("tbody"), expand = get("#expand");
const labels = {PASS:"Pass", FAIL:"Fail", ERROR:"Error", NOT_TESTED:"Not tested"};
const expanded = new Set();
const total = cases.length;
let visible = [];

let selectedRun = "All";

function runOf(row) {
  if (row.suite.endsWith(" · Verified")) return "Verified";
  if (row.suite.endsWith(" · Baseline")) return "Baseline";
  return "";
}

function comparison() {
  const verified = cases.filter(row => runOf(row) === "Verified");
  const baseline = cases.filter(row => runOf(row) === "Baseline");
  if (!verified.length && !baseline.length) return;
  get(".compare").hidden = false;
  const note = get("#comparison");
  if (verified.length) {
    const issues = verified.filter(row => row.status === "FAIL" || row.status === "ERROR").length;
    const current = document.createElement("b");
    current.textContent = "Verified (current) · " + issues + " failed or errored.";
    note.append(current);
  }
  if (baseline.length) note.append(" Baseline shows earlier results.");
  for (const [name, rows] of [["All",cases], ["Verified",verified], ["Baseline",baseline]]) {
    if (!rows.length) continue;
    const button = document.createElement("button");
    const count = document.createElement("span");
    count.textContent = rows.length;
    button.dataset.run = name;
    button.setAttribute("aria-label", name);
    button.append(name, count);
    button.addEventListener("click", () => {
      selectedRun = name;
      render();
    });
    get(".runs").appendChild(button);
  }
}

function summary() {
  const suiteCount = new Set(visible.map(row => row.suite)).size;
  get("#suites").textContent = suiteCount + (suiteCount === 1 ? " suite" : " suites");
  get("#total").textContent = visible.length + (visible.length === 1 ? " case" : " cases");
  const counts = {PASS:0, FAIL:0, ERROR:0, NOT_TESTED:0};
  for (const row of visible) counts[row.status]++;
  const bar = get(".bar"), legend = get(".legend");
  bar.textContent = "";
  legend.textContent = "";
  const captions = {PASS:"Passed", FAIL:"Failed", ERROR:"Errors", NOT_TESTED:"Not tested"};
  for (const key in labels) {
    const item = document.createElement("div");
    item.className = key;
    const count = document.createElement("b");
    count.textContent = counts[key];
    item.append(count, captions[key]);
    legend.appendChild(item);
    // Bound the number of segments on small screens, preserving outcome weights.
    const segments = Math.min(counts[key], Math.ceil(72 * counts[key] / (visible.length || 1)));
    for (let i = 0; i < segments; i++) {
      const segment = document.createElement("i");
      segment.className = key;
      segment.style.setProperty("--n", counts[key] / segments);
      bar.appendChild(segment);
    }
  }
  const executed = visible.length - counts.NOT_TESTED;
  get("#executed").textContent = executed + " executed";
  const rate = get("#percent");
  rate.textContent = executed ? Number((100 * counts.PASS / executed).toFixed(1)) : "—";
  if (executed) {
    const unit = document.createElement("small");
    unit.textContent = "%";
    rate.appendChild(unit);
  }
  if (!total) {
    get(".blank b").textContent = "No test cases";
    get(".blank p").textContent = "This report contains no recorded checks.";
  }
}

function filteredCases() {
  const query = search.value.toLowerCase();
  const selected = statusFilter.value;
  const rows = cases.filter(row =>
    (selectedRun === "All" || runOf(row) === selectedRun) &&
    (selected === "ALL" || selected === row.status) &&
    (!query || [row.id, row.suite, row.name, row.detail].some(s => s.toLowerCase().includes(query)))
  );
  // Each stable sort starts from the input order.
  if (sort.value === "name") {
    rows.sort((a,b) => {
      const x = a.name.toLowerCase(), y = b.name.toLowerCase();
      return x < y ? -1 : x > y ? 1 : 0;
    });
  } else if (sort.value !== "original") {
    const direction = sort.value === "duration-asc" ? 1 : -1;
    rows.sort(({ms:a},{ms:b}) => {
      if (a === null || b === null) return (a === null) - (b === null);
      return direction * (a.length - b.length || (a < b ? -1 : a > b ? 1 : 0));
    });
  }
  return rows;
}

function details(tr, row, open) {
  tr.classList.toggle("open", open);
  tr.querySelector("button").setAttribute("aria-expanded", String(open));
  if (!open) {
    expanded.delete(row.id);
    if (tr.nextElementSibling && tr.nextElementSibling.classList.contains("detail")) tr.nextElementSibling.remove();
    return;
  }
  expanded.add(row.id);
  const detail = document.createElement("tr");
  detail.className = "detail " + row.status;
  const cell = detail.insertCell();
  cell.colSpan = 5;
  const text = document.createElement("pre");
  text.textContent = row.detail || "No details recorded.";
  cell.append(text);
  tr.after(detail);
}

function updateExpand() {
  const allOpen = visible.every(row => expanded.has(row.id));
  expand.hidden = !visible.length;
  expand.querySelector("span").textContent = allOpen ? "Collapse all" : "Expand all";
  expand.setAttribute("aria-pressed", String(allOpen));
}

function render() {
  visible = filteredCases();
  get("#count").textContent = visible.length + " of " + total;
  summary();
  for (const button of get(".runs").children) {
    button.setAttribute("aria-pressed", String(button.dataset.run === selectedRun));
  }
  const template = get("#case-row").content.firstElementChild;
  const fragment = document.createDocumentFragment();
  for (const row of visible) {
    const tr = template.cloneNode(true);
    tr.dataset.id = row.id;
    tr.querySelector(".name").textContent = row.name;
    tr.querySelector(".identifier").textContent = row.id;
    tr.querySelector(".suite").textContent = row.suite;
    tr.querySelector(".chip").classList.add(row.status);
    tr.querySelector(".chip use").setAttribute("href", "#" + row.status.toLowerCase());
    tr.querySelector(".chip span").textContent = labels[row.status];
    tr.querySelector(".duration").textContent = row.ms === null ? "—" : row.ms + " ms";
    tr.querySelector("button").setAttribute("aria-label", "Details for " + row.name + " (" + row.id + ")");
    tr.addEventListener("click", event => {
      if (!event.target.closest("button") && !window.getSelection().isCollapsed) return;
      details(tr, row, !expanded.has(row.id));
      updateExpand();
    });
    fragment.append(tr);
    details(tr, row, expanded.has(row.id));
  }
  body.textContent = "";
  body.appendChild(fragment);
  get("table").hidden = !visible.length;
  get(".blank").hidden = !!visible.length;
  updateExpand();
}

search.addEventListener("input", render);
statusFilter.addEventListener("change", render);
sort.addEventListener("change", render);
get("#reset").addEventListener("click", () => {
  search.value = "";
  sort.value = "original";
  statusFilter.value = "ALL";
  selectedRun = "All";
  expanded.clear();
  render();
});
expand.addEventListener("click", () => {
  const close = visible.every(row => expanded.has(row.id));
  for (const row of visible) {
    if (close) expanded.delete(row.id);
    else expanded.add(row.id);
  }
  render();
});
document.addEventListener("keydown", event => {
  if (event.key === "/" && !event.metaKey && !event.ctrlKey && !event.altKey &&
      !event.target.matches("input,select")) {
    event.preventDefault();
    search.focus();
  }
});
comparison();
render();
</script>
</body>
</html>
"""
