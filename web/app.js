import { EXAMPLES, GUIDE, MESSAGES } from "./i18n.js";

// ================================================================= state & helpers
const store = (() => {
  const read = (k, d) => { try { return localStorage.getItem(k) ?? d; } catch { return d; } };
  const write = (k, v) => { try { localStorage.setItem(k, v); } catch { /* storage unavailable */ } };
  return { read, write };
})();

const VIEWS = ["explore", "queries", "recommend", "ask", "guide"];
const RES = "https://w3id.org/newscred/resource/";
const NC = "https://w3id.org/newscred/ontology#";
const KINDS = ["article", "claim", "factcheck", "source"];

const initialView = (() => {
  const fromHash = location.hash.slice(1);
  if (VIEWS.includes(fromHash)) return fromHash;
  const saved = store.read("nc.view", "explore");
  return VIEWS.includes(saved) ? saved : "explore";
})();

const state = {
  lang: store.read("nc.lang", "en") === "ar" ? "ar" : "en",
  view: initialView,
  classes: [], queries: [], users: [], topics: new Map(), cy: null, resultCy: null,
  // Last selections and results, so a language or theme switch can redraw them in place.
  currentClass: null, currentResource: null, currentQuery: null, currentUser: null,
  lastResult: null, lastRecommend: null, lastAsk: null, lastAskError: null,
};

(function assertDictionaries() {
  const en = Object.keys(MESSAGES.en), ar = new Set(Object.keys(MESSAGES.ar));
  const missing = en.filter((k) => !ar.has(k));
  if (missing.length) console.error("Missing Arabic keys:", missing);
})();

const t = (key) => MESSAGES[state.lang][key] ?? MESSAGES.en[key] ?? key;
// Interpolated values are wrapped in Unicode first-strong isolates so English data stays intact inside Arabic text.
const tf = (key, vars) => t(key).replace(/\{(\w+)\}/g, (m, k) => (k in vars ? `⁨${vars[k]}⁩` : m));
const pickLabel = (labels) => (labels && (labels[state.lang] || labels.en || Object.values(labels)[0])) || "";
const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const locale = () => (state.lang === "ar" ? "ar-EG" : "en-GB");
const fmt = (n, digits = 3) => new Intl.NumberFormat(locale(), { maximumFractionDigits: digits }).format(n);
const listSep = () => (state.lang === "ar" ? "، " : ", ");
const icon = (name, cls = "") => `<svg class="ico ${cls}" aria-hidden="true"><use href="#i-${name}"/></svg>`;
const kindOf = (iri) => {
  const seg = String(iri).startsWith(RES) ? String(iri).slice(RES.length).split("/")[0] : "";
  return KINDS.includes(seg) ? seg : "other";
};
const shortIri = (v) => String(v).replace(RES, "res:").replace(NC, "nc:");
const isNum = (v) => v !== "" && /^-?\d+(\.\d+)?(e-?\d+)?$/i.test(String(v));
// Data that only exists in English (query text, definitions, headlines) is marked so screen readers and bidi get it right.
const enAttr = () => (state.lang === "ar" ? ' lang="en" dir="auto"' : "");

function applyI18n() {
  const root = document.documentElement;
  root.lang = state.lang;
  root.dir = state.lang === "ar" ? "rtl" : "ltr";
  $$("[data-i18n]").forEach((el) => { el.textContent = t(el.dataset.i18n); });
  $$("[data-i18n-placeholder]").forEach((el) => { el.placeholder = t(el.dataset.i18nPlaceholder); });
  $$("[data-i18n-aria]").forEach((el) => { el.setAttribute("aria-label", t(el.dataset.i18nAria)); });
  $("#lang-toggle").setAttribute("lang", state.lang === "ar" ? "en" : "ar");
  $(".badge--synthetic").title = t("app.syntheticLong");
}

async function api(path, options = {}) {
  const res = await fetch(path, { headers: { "Content-Type": "application/json" }, ...options });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    const err = new Error(body.detail || `HTTP ${res.status}`);
    err.status = res.status;
    err.hosted = res.headers.get("X-LLM-Hosted") === "1";
    throw err;
  }
  return body;
}

const errorHtml = (err) => `<p class="error" role="alert">${icon("alert")}<span>${esc(t("error.generic"))}: ${esc(err.message)}</span></p>`;
const skeleton = (lines = 3, block = false) =>
  `<div class="skeleton-stack" aria-hidden="true">${block ? '<div class="skeleton skeleton--block"></div>'.repeat(lines)
    : Array.from({ length: lines }, (_, i) => `<div class="skeleton" style="width:${92 - i * 14}%"></div>`).join("")}</div>`;

let toastTimer;
function toast(message) {
  const el = $("#toast");
  el.textContent = message;
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.hidden = true; }, 1800);
}

// ================================================================= shell: tabs, indicator, routing
function moveIndicator() {
  const active = $(`.nav__tab[data-view="${state.view}"]`);
  const list = $("#tablist");
  if (!active || !list) return;
  const a = active.getBoundingClientRect(), l = list.getBoundingClientRect();
  list.style.setProperty("--ind-x", `${a.left - l.left}px`);
  list.style.setProperty("--ind-w", `${a.width}px`);
}

function showView(view, { focus = false, push = true } = {}) {
  if (!VIEWS.includes(view)) return;
  state.view = view;
  store.write("nc.view", view);
  if (push && location.hash !== `#${view}`) history.replaceState(null, "", `#${view}`);
  $$(".nav__tab").forEach((b) => {
    const on = b.dataset.view === view;
    b.setAttribute("aria-selected", String(on));
    b.tabIndex = on ? 0 : -1;
  });
  $$(".view").forEach((v) => { v.hidden = v.id !== `view-${view}`; });
  moveIndicator();
  if (view === "explore" && state.cy) requestAnimationFrame(() => { state.cy.resize(); state.cy.fit(undefined, 30); });
  if (view === "recommend" && !state.lastRecommend && state.currentUser) runRecommend(state.currentUser);
  if (focus) $(`#tab-${view}`).focus();
  window.scrollTo({ top: 0, behavior: "instant" in window ? "instant" : "auto" });
}

// Roving tabindex and arrow keys, per the WAI-ARIA tabs pattern (arrows follow reading direction).
$("#tablist").addEventListener("keydown", (e) => {
  const keys = ["ArrowLeft", "ArrowRight", "Home", "End"];
  if (!keys.includes(e.key)) return;
  e.preventDefault();
  const i = VIEWS.indexOf(state.view);
  const forward = state.lang === "ar" ? "ArrowLeft" : "ArrowRight";
  let next = i;
  if (e.key === "Home") next = 0;
  else if (e.key === "End") next = VIEWS.length - 1;
  else next = (i + (e.key === forward ? 1 : -1) + VIEWS.length) % VIEWS.length;
  showView(VIEWS[next], { focus: true });
});

async function loadStats() {
  const box = $("#stats");
  try {
    const s = await api("/api/stats");
    const items = [
      [s.triples_total, "stats.triples", ""], [s.triples_inferred, "stats.inferred", "vital--inferred"], [s.classes, "stats.classes", ""],
      [s.object_properties + s.datatype_properties, "stats.properties", ""], [s.individuals, "stats.individuals", ""],
    ];
    box.innerHTML = items.map(([v, k, cls]) => `<div class="vital ${cls}"><dt>${esc(t(k))}</dt><dd>${fmt(v, 0)}</dd></div>`).join("");
    box.title = tf("stats.endpoint", { endpoint: s.endpoint });
  } catch (err) {
    box.innerHTML = `<div class="vital"><dt>${esc(t("error.generic"))}</dt><dd>!</dd></div>`;
  }
}

// ================================================================= ontology explorer
function renderTree() {
  const byParent = new Map();
  const known = new Set(state.classes.map((c) => c.iri));
  state.classes.forEach((c) => {
    const parents = c.parents.filter((p) => known.has(p));
    (parents.length ? parents : ["root"]).forEach((p) => {
      if (!byParent.has(p)) byParent.set(p, []);
      byParent.get(p).push(c);
    });
  });
  const branch = (key) => (byParent.get(key) || [])
    .slice().sort((a, b) => pickLabel(a.labels).localeCompare(pickLabel(b.labels), locale()))
    .map((c) => `<li data-label="${esc(`${pickLabel(c.labels)} ${c.labels.en || ""} ${c.id}`.toLowerCase())}">
        <button class="node-btn" data-class="${esc(c.iri)}" aria-current="${c.iri === state.currentClass}"${c.definition ? ` data-tip="${esc(c.definition)}"` : ""}>
          <span>${esc(pickLabel(c.labels))}${c.defined ? `<span class="defined-mark" title="${esc(t("explore.defined"))}">≡</span>` : ""}</span>
          <span class="count">${fmt(c.count, 0)}</span></button>
        ${byParent.has(c.iri) ? `<ul role="list">${branch(c.iri)}</ul>` : ""}</li>`).join("");
  $("#class-tree").innerHTML = branch("root");
  $("#class-count").textContent = fmt(state.classes.length, 0);
  filterTree($("#class-filter").value);
}

function filterTree(query) {
  const q = query.trim().toLowerCase();
  const items = $$("#class-tree li");
  items.forEach((li) => li.classList.remove("is-filtered-out"));
  if (q) {
    // Keep a node visible if it or any descendant matches, so the hierarchy stays readable.
    [...items].reverse().forEach((li) => {
      const self = li.dataset.label.includes(q);
      const child = $$(":scope > ul > li", li).some((c) => !c.classList.contains("is-filtered-out"));
      li.classList.toggle("is-filtered-out", !self && !child);
    });
  }
  const none = q && items.every((li) => li.classList.contains("is-filtered-out"));
  let msg = $("#tree-empty");
  if (none) {
    if (!msg) { msg = document.createElement("p"); msg.id = "tree-empty"; msg.className = "empty"; $("#class-tree").after(msg); }
    msg.textContent = tf("explore.noMatch", { q: query.trim() });
  } else if (msg) msg.remove();
}
$("#class-filter").addEventListener("input", (e) => filterTree(e.target.value));

async function loadProperties() {
  try {
    const props = await api("/api/properties");
    $("#prop-count").textContent = fmt(props.length, 0);
    $("#prop-list").innerHTML = props.map((p) => `<li><strong>${esc(pickLabel(p.labels))}</strong>
        ${p.characteristics.map((c) => `<span class="tag">${esc(c.replace("Property", ""))}</span>`).join("")}
        ${p.chain ? `<span class="tag">${esc(t("explore.chain"))}</span>` : ""}${p.inverse.length ? `<span class="tag" dir="ltr">⇄ ${esc(p.inverse[0])}</span>` : ""}
        <div class="sig" dir="ltr">${esc(p.domain.join(" | ") || "—")} → ${esc(p.range.join(" | ") || "—")} · ${fmt(p.uses, 0)} ${esc(t("explore.uses"))}</div></li>`).join("");
  } catch (err) {
    $("#prop-list").innerHTML = errorHtml(err);
  }
}

async function selectClass(iri) {
  state.currentClass = iri;
  $$("[data-class]").forEach((b) => b.setAttribute("aria-current", String(b.dataset.class === iri)));
  const cls = state.classes.find((c) => c.iri === iri);
  $("#class-info").innerHTML = cls ? `<h3>${esc(pickLabel(cls.labels))}</h3>
      ${cls.definition ? `<p${enAttr()}>${esc(cls.definition)}</p>` : ""}
      ${cls.defined ? `<span class="badge">≡ ${esc(t("explore.defined"))}</span>` : ""}` : "";
  const list = $("#instance-list");
  list.innerHTML = `<li>${skeleton(5)}</li>`;
  try {
    const items = await api(`/api/instances?cls=${encodeURIComponent(iri)}`);
    if (state.currentClass !== iri) return;
    $("#instance-count").textContent = fmt(items.length, 0);
    list.innerHTML = items.length ? items.map((i) =>
      `<li><button class="node-btn" data-resource="${esc(i.iri)}" aria-current="${i.iri === state.currentResource}">
         <span class="kind-dot" style="--dot:var(--graph-kind-${kindOf(i.iri)})" aria-hidden="true"></span>
         <span${i.labels[state.lang] ? "" : enAttr()}>${esc(pickLabel(i.labels))}</span></button></li>`).join("")
      : `<li class="empty">—</li>`;
  } catch (err) {
    list.innerHTML = `<li>${errorHtml(err)}</li>`;
  }
}

function termHtml(term) {
  if (term.literal) {
    return `<span${term.lang ? ` lang="${esc(term.lang)}"` : ""} dir="auto">${esc(term.value)}</span>${term.datatype ? `<span class="dt" dir="ltr">${esc(term.datatype)}</span>` : ""}`;
  }
  if (term.id && term.id.startsWith("res:")) return `<button class="link" data-resource="${esc(term.value)}" dir="auto">${esc(pickLabel(term.labels) || term.id)}</button>`;
  return `<span class="iri" dir="ltr">${esc(term.id || term.value)}</span>`;
}

async function selectResource(iri) {
  state.currentResource = iri;
  $$("#instance-list [data-resource]").forEach((b) => b.setAttribute("aria-current", String(b.dataset.resource === iri)));
  const detail = $("#resource-detail"), statements = $("#resource-statements");
  detail.innerHTML = skeleton(2);
  try {
    const r = await api(`/api/resource?iri=${encodeURIComponent(iri)}`);
    if (state.currentResource !== iri) return;
    const types = r.outgoing.filter((x) => x.p === "rdf:type" && !x.o.literal && x.o.id?.startsWith("nc:"));
    const rest = r.outgoing.filter((x) => !types.includes(x));
    const inferredTotal = r.outgoing.filter((x) => x.inferred).length + r.incoming.filter((x) => x.inferred).length;
    detail.innerHTML = `<div class="resource-head">
        <span class="pane__title">${esc(t(`explore.kind.${kindOf(iri)}`))}</span>
        <h2 id="detail-h"${r.labels[state.lang] ? "" : enAttr()}>${esc(pickLabel(r.labels))}</h2>
        <p class="iri-line"><span dir="ltr">${esc(r.iri)}</span>
          <button class="copy-btn" type="button" data-copy="${esc(r.iri)}">${icon("copy")}${esc(t("explore.copy"))}</button></p>
        ${types.length ? `<div class="types" aria-label="${esc(t("explore.classifiedAs"))}">${types.map((x) =>
          `<span class="type-chip ${x.inferred ? "type-chip--inferred" : ""}">${esc(pickLabel(x.o.labels) || x.o.id)}${x.inferred ? ` <small>${esc(t("explore.inferred"))}</small>` : ""}</span>`).join("")}</div>` : ""}
      </div>`;
    const row = (p, o, inferred) => `<div class="triple ${inferred ? "triple--inferred" : ""}" role="row">
        <span class="triple__p" dir="ltr" role="cell">${esc(p)}</span><span class="triple__o" role="cell">${o}</span>
        <span class="provenance" role="cell">${esc(t(inferred ? "explore.inferred" : "explore.asserted"))}</span></div>`;
    statements.innerHTML = `<div class="statements">
        <section><h3>${esc(t("explore.outgoing"))} ${inferredTotal ? `<span class="tag">${esc(tf("explore.inferredCount", { n: fmt(inferredTotal, 0) }))}</span>` : ""}</h3>
          <div class="triples" role="table">${rest.map((x) => row(x.p, termHtml(x.o), x.inferred)).join("")}</div></section>
        ${r.incoming.length ? `<section><h3>${esc(t("explore.incoming"))}</h3>
          <div class="triples" role="table">${r.incoming.map((x) => row(x.p, termHtml(x.s), x.inferred)).join("")}</div></section>` : ""}
      </div>`;
    drawGraph(iri);
  } catch (err) {
    detail.innerHTML = errorHtml(err);
  }
}

function renderLegend() {
  $("#graph-legend").innerHTML = [...KINDS, "other"].map((k) =>
    `<span><i class="dot" style="--dot:var(--graph-kind-${k})"></i>${esc(t(`explore.kind.${k}`))}</span>`).join("")
    + `<span><i class="line"></i>${esc(t("explore.legendAsserted"))}</span><span><i class="line line--inferred"></i>${esc(t("explore.legendInferred"))}</span>`;
}

async function drawGraph(iri) {
  if (!window.cytoscape) return;
  let data;
  try { data = await api(`/api/graph?iri=${encodeURIComponent(iri)}&hops=1`); } catch { return; }
  if (state.currentResource !== iri) return;
  const css = getComputedStyle(document.documentElement);
  const color = (v) => css.getPropertyValue(v).trim();
  const font = css.getPropertyValue("--font-body").trim();
  const elements = [
    ...data.nodes.map((n) => ({ data: { id: n.id, label: pickLabel(n.label).slice(0, 40), kind: kindOf(n.id), focus: n.id === iri ? 1 : 0 } })),
    ...data.edges.map((e, i) => ({ data: { id: `e${i}`, source: e.source, target: e.target, label: e.label, inferred: e.inferred ? 1 : 0 } })),
  ];
  if (state.cy) state.cy.destroy();
  const kindStyles = [...KINDS, "other"].map((k) => ({ selector: `node[kind = "${k}"]`, style: { "background-color": color(`--graph-kind-${k}`) } }));
  state.cy = window.cytoscape({
    container: $("#graph"),
    elements,
    wheelSensitivity: 0.25,
    minZoom: 0.3,
    maxZoom: 2.5,
    style: [
      { selector: "node", style: {
        "border-width": 2, "border-color": color("--graph-node-border"), width: 18, height: 18,
        label: "data(label)", "font-family": font, "font-size": 10, color: color("--graph-label"),
        "text-wrap": "ellipsis", "text-max-width": 120, "text-valign": "bottom", "text-margin-y": 5,
        "text-background-opacity": 0.92, "text-background-color": color("--graph-label-bg"), "text-background-padding": 3,
        "text-background-shape": "roundrectangle", "z-index": 10,
        "transition-property": "width height border-width", "transition-duration": 160 } },
      ...kindStyles,
      { selector: "node:active, node:selected", style: { "overlay-opacity": 0 } },
      { selector: "node.hover", style: { width: 24, height: 24, "border-width": 3 } },
      // The focus node is named in the heading above, so its label is omitted to keep the centre legible.
      { selector: "node[focus = 1]", style: { "background-color": color("--graph-focus"), "border-color": color("--graph-label-bg"), "border-width": 4, width: 30, height: 30, label: "" } },
      { selector: "edge", style: {
        width: 1.3, "line-color": color("--edge-asserted"), "target-arrow-color": color("--edge-asserted"), "target-arrow-shape": "triangle",
        "arrow-scale": 0.75, "curve-style": "bezier", label: "data(label)", "font-family": color("--font-code") || "monospace", "font-size": 8,
        color: color("--graph-edge-label"), "text-rotation": "autorotate", "text-background-opacity": 1,
        "text-background-color": color("--graph-bg"), "text-background-padding": 2, "z-index": 1 } },
      { selector: "edge[inferred = 1]", style: { "line-style": "dashed", "line-dash-pattern": [5, 4], width: 1.6, "line-color": color("--edge-inferred"), "target-arrow-color": color("--edge-inferred"), color: color("--edge-inferred") } },
    ],
    layout: { name: "concentric", animate: !matchMedia("(prefers-reduced-motion: reduce)").matches, animationDuration: 420,
      padding: 30, minNodeSpacing: 70, concentric: (n) => (n.data("focus") ? 2 : 1), levelWidth: () => 1 },
  });
  state.cy.on("tap", "node", (evt) => { if (evt.target.id() !== iri) selectResource(evt.target.id()); });
  state.cy.on("mouseover", "node", (evt) => { evt.target.addClass("hover"); $("#graph").style.cursor = "pointer"; });
  state.cy.on("mouseout", "node", (evt) => { evt.target.removeClass("hover"); $("#graph").style.cursor = ""; });
}

// ================================================================= SPARQL workbench
function renderQueryList() {
  $("#query-list").innerHTML = state.queries.map((q) => `<li><button data-query="${esc(q.id)}" aria-current="${q.id === state.currentQuery}">
      <span class="q-id" dir="ltr">${esc(q.id)}</span><span class="q-type" data-type="${esc(q.type)}">${esc(q.type)}</span>
      <span class="q-title"${enAttr()}>${esc(q.title)}</span></button></li>`).join("");
}

// Lightweight SPARQL highlighter: tokens are escaped one by one, so no query text reaches innerHTML unescaped.
const SPARQL_KW = /^(SELECT|CONSTRUCT|ASK|DESCRIBE|WHERE|FILTER|OPTIONAL|UNION|MINUS|GRAPH|SERVICE|BIND|VALUES|AS|GROUP|BY|ORDER|HAVING|LIMIT|OFFSET|DISTINCT|REDUCED|NOT|EXISTS|IN|COUNT|SUM|MIN|MAX|AVG|SAMPLE|GROUP_CONCAT|COALESCE|IF|STR|LANG|LANGMATCHES|REGEX|CONTAINS|BOUND|DESC|ASC|PREFIX|SEPARATOR|a|true|false)$/i;
function highlightSparql(src) {
  const re = /(#[^\n]*)|("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')|(<[^>\s]*>)|([?$]\w+)|\b([A-Za-z][\w-]*:[\w-]*)|\b([A-Za-z_]+)\b/g;
  let out = "", last = 0, m;
  while ((m = re.exec(src))) {
    out += esc(src.slice(last, m.index));
    const [tok, cmt, str, iri, v, pfx, word] = m;
    if (cmt) out += `<span class="cmt">${esc(tok)}</span>`;
    else if (str) out += `<span class="str">${esc(tok)}</span>`;
    else if (iri) out += `<span class="pfx">${esc(tok)}</span>`;
    else if (v) out += `<span class="var">${esc(tok)}</span>`;
    else if (pfx) out += `<span class="pfx">${esc(tok)}</span>`;
    else if (word && SPARQL_KW.test(word)) out += `<span class="kw">${esc(tok)}</span>`;
    else out += esc(tok);
    last = re.lastIndex;
  }
  return out + esc(src.slice(last));
}

async function selectQuery(id) {
  const q = state.queries.find((x) => x.id === id);
  if (!q) return;
  if (state.currentQuery !== id) { state.lastResult = null; $("#query-results").innerHTML = ""; }
  state.currentQuery = id;
  $$("[data-query]").forEach((b) => b.setAttribute("aria-current", String(b.dataset.query === id)));
  const fields = await Promise.all(q.params.map(async (p) => {
    let opts = [];
    try { opts = await api(`/api/instances?cls=${encodeURIComponent(`nc:${p.class}`)}`); } catch { /* shown as empty select */ }
    const def = p.default.replace("res:", RES);
    return `<label class="field"><span class="field__label">${esc(p.name)} <span dir="ltr">(${esc(p.class)})</span></span>
      <select class="select" name="${esc(p.name)}">${opts.map((o) =>
        `<option value="${esc(o.iri)}" ${o.iri === def ? "selected" : ""}>${esc(pickLabel(o.labels))}</option>`).join("")}</select></label>`;
  }));
  if (state.currentQuery !== id) return;
  const features = q.features.split(/,\s*/).filter(Boolean);
  $("#query-form").innerHTML = `<div class="query-head">
      <span class="pane__title"><span dir="ltr">${esc(q.id)}</span> · <span class="q-type" data-type="${esc(q.type)}">${esc(q.type)}</span></span>
      <h2${enAttr()}>${esc(q.title)}</h2><p${enAttr()}>${esc(q.description)}</p>
      <div class="features" aria-label="${esc(t("queries.features"))}" dir="ltr">${features.map((f) => `<span>${esc(f)}</span>`).join("")}</div></div>
      <form class="param-form${fields.length ? "" : " param-form--bare"}" id="param-form">${fields.join("")}
        <button class="btn btn--primary" type="submit">${icon("play")}${esc(t("queries.run"))}</button></form>
      <details class="disclosure sparql-box"><summary>${icon("code")}${esc(t("queries.showSparql"))}</summary>
        <pre class="sparql" dir="ltr"><code>${highlightSparql(q.sparql)}</code></pre></details>`;
  $("#param-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const params = Object.fromEntries(new FormData(e.target).entries());
    await runAndRender(() => api(`/api/queries/${id}`, { method: "POST", body: JSON.stringify({ params }) }), e.submitter);
  });
}

async function runAndRender(fn, button) {
  const box = $("#query-results");
  box.innerHTML = `<p class="loading-line"><span class="spinner"></span>${esc(t("queries.running"))}</p>${skeleton(4)}`;
  button?.setAttribute("aria-busy", "true");
  const started = performance.now();
  try {
    const result = await fn();
    result._ms = Math.round(performance.now() - started);
    renderResult(result);
  } catch (err) {
    box.innerHTML = errorHtml(err);
  } finally {
    button?.removeAttribute("aria-busy");
  }
}

function renderResult(result) {
  state.lastResult = result;
  const box = $("#query-results");
  const ms = result._ms != null ? ` <span class="ms">· ${esc(tf("queries.elapsed", { ms: fmt(result._ms, 0) }))}</span>` : "";
  if (result.kind === "ASK") {
    const ok = !result.boolean;
    box.innerHTML = `<div class="result-bar"><h3>${esc(t("queries.results"))}${ms}</h3></div>
      <div class="verdict ${ok ? "verdict--ok" : "verdict--bad"}">${icon(ok ? "check" : "alert")}
        <div><strong>${esc(t(ok ? "queries.ask.falseTitle" : "queries.ask.trueTitle"))}</strong>
        <span>${esc(t(result.boolean ? "queries.ask.true" : "queries.ask.false"))}</span></div></div>`;
    return;
  }
  const isGraph = result.kind === "CONSTRUCT" || result.kind === "DESCRIBE";
  const count = `${fmt(result.rows.length, 0)} ${esc(t(isGraph ? "queries.triples" : "queries.rows"))}`;
  const hasNumeric = !isGraph && result.variables.some((v) => result.rows.length && result.rows.every((r) => isNum(r[v] ?? "")));
  const modes = isGraph ? ["table", "graph"] : hasNumeric ? ["table", "chart"] : ["table"];
  box.innerHTML = `<div class="result-bar"><h3>${esc(t("queries.results"))} · ${count}${ms}</h3>
      ${modes.length > 1 ? `<div class="segmented" role="group" aria-label="${esc(t("queries.results"))}">${modes.map((m, i) =>
        `<button type="button" data-mode="${m}" aria-pressed="${i === 0}">${esc(t(`queries.${m}`))}</button>`).join("")}</div>` : ""}</div>
      <div id="result-body"></div>`;
  const body = $("#result-body");
  const show = (mode) => {
    $$("[data-mode]", box).forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.mode === mode)));
    if (state.resultCy) { state.resultCy.destroy(); state.resultCy = null; }
    body.innerHTML = !result.rows.length ? `<p class="empty">${esc(t("queries.empty"))}</p>`
      : mode === "chart" ? barChart(result)
      : mode === "graph" ? `<div id="result-graph" class="graph" role="img" aria-label="${esc(t("queries.graph"))}"></div><p class="graph-card__hint">${esc(t("queries.graphHint"))}</p>`
      : table(result);
    if (mode === "graph" && result.rows.length) drawResultGraph(result);
  };
  $$("[data-mode]", box).forEach((b) => b.addEventListener("click", () => show(b.dataset.mode)));
  show("table");
}

// CONSTRUCT / DESCRIBE results as a node-link diagram: resources become nodes, links between resources become edges.
// Literal values are not drawn; a node is labelled with its label, headline, claim text or name when the result has one.
function drawResultGraph(result) {
  if (!window.cytoscape) return;
  const LABEL_PREDICATES = [/#headline$/, /#claimText$/, /rdf-schema#label$/, /schema\.org\/name$/, /schema\.org\/text$/];
  const labels = new Map();
  for (const r of result.rows) {
    if (LABEL_PREDICATES.some((rx) => rx.test(r.predicate)) && !labels.has(r.subject)) labels.set(r.subject, r.object);
  }
  const isResource = (v) => v.startsWith(RES);
  const nodeIds = new Set();
  const edges = [];
  for (const r of result.rows) {
    if (!isResource(r.subject) || !isResource(r.object) || r.subject === r.object) continue;
    nodeIds.add(r.subject); nodeIds.add(r.object);
    edges.push({ data: { id: `r${edges.length}`, source: r.subject, target: r.object, label: shortIri(r.predicate).replace(/^nc:/, "") } });
  }
  if (!edges.length) { $("#result-graph").innerHTML = `<p class="empty">${esc(t("queries.noGraph"))}</p>`; return; }
  const css = getComputedStyle(document.documentElement);
  const color = (v) => css.getPropertyValue(v).trim();
  const font = css.getPropertyValue("--font-body").trim();
  const nodes = [...nodeIds].map((id) => ({ data: { id, label: String(labels.get(id) || shortIri(id)).slice(0, 36), kind: kindOf(id) } }));
  const kindStyles = [...KINDS, "other"].map((k) => ({ selector: `node[kind = "${k}"]`, style: { "background-color": color(`--graph-kind-${k}`) } }));
  state.resultCy = window.cytoscape({
    container: $("#result-graph"),
    elements: [...nodes, ...edges],
    wheelSensitivity: 0.25, minZoom: 0.2, maxZoom: 2.5,
    style: [
      { selector: "node", style: { "border-width": 2, "border-color": color("--graph-node-border"), width: 18, height: 18,
        label: "data(label)", "font-family": font, "font-size": 9, color: color("--graph-label"), "text-wrap": "ellipsis", "text-max-width": 110,
        "text-valign": "bottom", "text-margin-y": 5, "text-background-opacity": 0.92, "text-background-color": color("--graph-label-bg"),
        "text-background-padding": 3, "text-background-shape": "roundrectangle" } },
      ...kindStyles,
      { selector: "edge", style: { width: 1.2, "line-color": color("--edge-asserted"), "target-arrow-color": color("--edge-asserted"),
        "target-arrow-shape": "triangle", "arrow-scale": 0.7, "curve-style": "bezier", label: "data(label)", "font-size": 7,
        color: color("--graph-edge-label"), "text-rotation": "autorotate", "text-background-opacity": 1,
        "text-background-color": color("--graph-bg"), "text-background-padding": 2 } },
    ],
    layout: { name: "preset" },
  });
  // Lay out only once the container has its real size; a layout computed while it is still 0×0 piles every node on top
  // of the others.
  const cy = state.resultCy;
  requestAnimationFrame(() => {
    if (state.resultCy !== cy) return;
    cy.resize();
    cy.layout({ name: "concentric", animate: false, padding: 30, fit: true, minNodeSpacing: 60,
      concentric: (n) => n.degree(), levelWidth: () => 1 }).run();
    if (cy.zoom() > 1.4) { cy.zoom(1.4); cy.center(); }
  });
  state.resultCy.on("tap", "node", (evt) => { showView("explore"); selectResource(evt.target.id()); });
}

function table(result) {
  const head = result.variables.map((v) => `<th scope="col">${esc(v)}</th>`).join("");
  const rows = result.rows.map((r) => `<tr>${result.variables.map((v) => {
    const value = r[v] ?? "";
    if (isNum(value)) return `<td class="num">${fmt(Number(value))}</td>`;
    if (value.startsWith(RES)) return `<td><button class="link mono" data-resource-jump="${esc(value)}" dir="ltr">${esc(shortIri(value))}</button></td>`;
    return `<td dir="auto">${esc(shortIri(value))}</td>`;
  }).join("")}</tr>`).join("");
  return `<div class="table-wrap" tabindex="0"><table class="data"><thead><tr>${head}</tr></thead><tbody>${rows}</tbody></table></div>`;
}

// One series, one hue: a horizontal bar chart of the first numeric column against the first text column.
function barChart(result) {
  const numCol = result.variables.find((v) => result.rows.length && result.rows.every((r) => isNum(r[v] ?? "")));
  const labelCol = result.variables.find((v) => v !== numCol && result.rows.some((r) => !isNum(r[v] ?? "") && !String(r[v] ?? "").startsWith("http"))) || result.variables[0];
  if (!numCol) return `<p class="empty">${esc(t("queries.noNumeric"))}</p>`;
  const rows = result.rows.slice(0, 30);
  const max = Math.max(...rows.map((r) => Number(r[numCol])), 0) || 1;
  const rowH = 30, left = 240, width = 780, plot = width - left - 64;
  const rtl = state.lang === "ar";
  const bars = rows.map((r, i) => {
    const w = Math.max(2, (Number(r[numCol]) / max) * plot);
    const y = i * rowH + 8;
    const x = rtl ? width - left - w : left;
    const tx = rtl ? width - 8 : left - 10;
    const vx = rtl ? x - 6 : x + w + 6;
    return `<g><text class="axis-label" x="${tx}" y="${y + 15}" text-anchor="end" ${rtl ? 'direction="rtl"' : ""}>${esc(String(r[labelCol] ?? "").slice(0, 34))}</text>
      <rect class="bar" x="${x}" y="${y}" width="${w}" height="${rowH - 12}" rx="5" data-tip="${esc(`${r[labelCol]}: ${r[numCol]}`)}"></rect>
      <text class="value-label" x="${vx}" y="${y + 15}" text-anchor="${rtl ? "end" : "start"}">${fmt(Number(r[numCol]))}</text></g>`;
  }).join("");
  const height = rows.length * rowH + 16;
  return `<div class="chart"><p class="pane__title" dir="ltr">${esc(numCol)} · ${esc(labelCol)}</p>
    <svg viewBox="0 0 ${width} ${height}" role="img" aria-label="${esc(`${numCol} / ${labelCol}`)}">${bars}</svg></div>`;
}

// ================================================================= recommend
function topicName(shortId) {
  const iri = shortId.startsWith("res:") ? RES + shortId.slice(4) : shortId;
  const labels = state.topics.get(iri);
  return labels ? pickLabel(labels) : shortId.split("/").pop();
}

// The backend explains the trust basis as an English sentence; parse its known forms and translate them.
function translateBasis(text) {
  let m = /^topicTrustScore for (\S+) based on (\d+) reviewed claim\(s\)$/.exec(text);
  if (m) return tf("basis.topic", { topic: topicName(m[1]), n: fmt(Number(m[2]), 0) });
  m = /^overall trustScore \(no assessment for (\S+)\)$/.exec(text);
  if (m) return tf("basis.overallNoTopic", { topic: topicName(m[1]) });
  if (text === "overall trustScore") return t("basis.overall");
  return text;
}

function pathStep(step) {
  const m = /^trust used: ([\d.]+) \((.*)\)$/.exec(step);
  // The path is a technical trace and stays LTR; the translated trust sentence is isolated so Arabic reads correctly inside it.
  if (m) return `<li class="path__trust" dir="ltr"><bdi dir="auto">${esc(tf("basis.trustUsed", { score: fmt(Number(m[1])), basis: translateBasis(m[2]) }))}</bdi></li>`;
  return `<li dir="ltr">${esc(step)}</li>`;
}

function ring(score, label, index) {
  const pct = Math.max(0, Math.min(1, score)) * 100;
  return `<div class="ring" role="meter" aria-valuemin="0" aria-valuemax="1" aria-valuenow="${score}" aria-label="${esc(`${t("recommend.credibility")}: ${fmt(score, 2)} (${t(`label.${label}`)})`)}">
      <svg viewBox="0 0 36 36" aria-hidden="true"><circle class="ring__track" cx="18" cy="18" r="15.9155" pathLength="100"/>
        <circle class="ring__fill" cx="18" cy="18" r="15.9155" pathLength="100" style="--off:${100 - pct};--i:${index}"/></svg>
      <span class="ring__value" aria-hidden="true">${fmt(score, 2)}</span></div>`;
}

function warningsFor(a, threshold) {
  const out = a.claims.map((c) => {
    if (c.status === "disputed") {
      const checkers = [...new Set(c.reports.map((r) => r.checker))].sort().join(listSep());
      return ["disputed", "x", tf("warn.disputed", { text: c.text, checkers })];
    }
    if (c.status === "contested") return ["contested", "alert", tf("warn.contested", { text: c.text })];
    if (c.status === "unverified") return ["unverified", "info", tf("warn.unverified", { text: c.text })];
    return null;
  }).filter(Boolean);
  if (a.topic_trust < threshold) out.push(["lowTrust", "shield", tf("warn.lowTrust", { source: a.source_name, score: fmt(a.topic_trust) })]);
  return out;
}

function readerParts(user) {
  const label = pickLabel(user.labels);
  const m = /^(.*?)\s*\((.*)\)$/.exec(label);
  const name = m ? m[1] : label;
  const note = m ? (m[2] === "test profile" ? t("recommend.testProfile") : m[2]) : "";
  return { name, note };
}

function renderUsers() {
  $("#user-options").innerHTML = state.users.map((u) => {
    const { name, note } = readerParts(u);
    return `<label class="reader"><input type="radio" name="user" value="${esc(u.iri)}" ${u.iri === state.currentUser ? "checked" : ""}>
      <span class="reader__avatar" aria-hidden="true">${esc(name.slice(0, 1))}</span>
      <span><span class="reader__name"${enAttr()}>${esc(name)}</span>${note ? ` <span class="reader__note">· ${esc(note)}</span>` : ""}</span></label>`;
  }).join("");
}

async function loadUsers() {
  try {
    state.users = await api(`/api/instances?cls=${encodeURIComponent("nc:UserProfile")}`);
    if (!state.currentUser && state.users.length) state.currentUser = state.users[0].iri;
    renderUsers();
  } catch (err) {
    $("#user-options").innerHTML = errorHtml(err);
  }
}

$("#user-options").addEventListener("change", (e) => {
  if (e.target.name !== "user") return;
  state.currentUser = e.target.value;
  runRecommend(state.currentUser);
});
$("#recommend-form").addEventListener("submit", (e) => { e.preventDefault(); if (state.currentUser) runRecommend(state.currentUser); });

function renderRecommend(r) {
  const box = $("#recommendations");
  const cards = r.recommendations.map((a, i) => {
    const warnings = warningsFor(a, r.low_trust_threshold);
    return `<article class="card" style="--i:${i}" aria-labelledby="rec-${i}">
      <span class="card__rank" aria-hidden="true">${fmt(i + 1, 0)}</span>
      <div class="card__body">
        <h3 class="card__headline" id="rec-${i}"${enAttr()}>${esc(a.headline)}</h3>
        <p class="byline"><bdi>${esc(a.source_name)}</bdi><span class="pill">${esc(t("recommend.bias"))}: ${esc(t(`bias.${a.bias}`))}</span></p>
        ${warnings.length ? `<ul class="warnings" role="list">${warnings.map(([kind, ic, text]) =>
          `<li class="warning warning--${kind}">${icon(ic)}<span>${esc(text)}</span></li>`).join("")}</ul>` : ""}
        <details class="disclosure evidence"><summary>${esc(t("recommend.evidence"))} · ${esc(tf("recommend.steps", { n: fmt(a.evidence_paths.length, 0) }))}</summary>
          <ol class="path">${a.evidence_paths.map(pathStep).join("")}</ol></details>
      </div>
      <div class="score" data-level="${esc(a.credibility_label)}">
        ${ring(a.credibility, a.credibility_label, i)}
        <span class="level">${esc(t(`label.${a.credibility_label}`))}</span>
        <p class="score__meta">${esc(t("recommend.trustUsed"))}: <b>${fmt(a.topic_trust)}</b><br>${esc(translateBasis(a.trust_basis))}</p>
      </div>
    </article>`;
  }).join("");
  const held = r.excluded_low_trust.length ? `<section class="held"><h3>${icon("shield")}${esc(t("recommend.excluded"))}</h3><ul role="list">
      ${r.excluded_low_trust.map((e) => `<li><s${enAttr()}><bdi>${esc(e.headline)}</bdi></s><span><bdi>${esc(e.sourceName)}</bdi> · ${fmt(Number(e.score))}</span></li>`).join("")}</ul></section>` : "";
  const interests = r.interest_labels.map((l) => `<span class="interest">${esc(pickLabel(l))}</span>`).join("");
  box.innerHTML = `<div class="policy"><span><strong>${esc(t("recommend.interests"))}:</strong>${interests}</span>
      <span class="policy__rule">${icon("shield")}<span><strong>${esc(t("recommend.policy"))}:</strong> ${esc(tf("recommend.policyText", { threshold: fmt(r.low_trust_threshold) }))}</span></span></div>
    ${cards ? `<div class="cards">${cards}</div>` : `<p class="empty">${esc(t("recommend.none"))}</p>`}${held}`;
}

async function runRecommend(user) {
  const box = $("#recommendations");
  const u = state.users.find((x) => x.iri === user);
  box.innerHTML = `<p class="loading-line"><span class="spinner"></span>${esc(tf("recommend.loading", { name: u ? readerParts(u).name : "" }))}</p>${skeleton(3, true)}`;
  try {
    const result = await api(`/api/recommend?user=${encodeURIComponent(user)}&limit=8`);
    if (state.currentUser !== user) return;
    state.lastRecommend = result;
    renderRecommend(result);
  } catch (err) {
    state.lastRecommend = null;
    box.innerHTML = errorHtml(err);
  }
}

// ================================================================= ask
function answerHtml(result, title, kind, evidence) {
  const byId = new Map((evidence || []).map((e) => [e.id, e]));
  const text = esc(result.answer).replace(/\[(E\d+)\]/g, (m, id) =>
    `<button type="button" class="cite" data-cite="${id}" data-tip="${esc(byId.get(id)?.text || t("ask.unknownEvidence"))}">${id}</button>`);
  const ok = result.citations.length && !result.invalid_citations.length;
  return `<section class="answer answer--${kind}"><h3>${icon(kind === "grounded" ? "shield" : "chat")}${esc(title)}</h3>
    <div class="answer__text" dir="auto">${text}</div>
    <p class="trace ${ok ? "trace--ok" : "trace--bad"}">${icon(ok ? "check" : "alert")}${esc(ok ? t("ask.traceable") : t("ask.untraceable"))}
    ${result.invalid_citations.length ? ` · ${esc(t("ask.invalid"))}: <span dir="ltr">${esc(result.invalid_citations.join(", "))}</span>` : ""}</p></section>`;
}

function llmNotice(err) {
  if (err.hosted) {
    return `<div class="notice-card" role="alert">${icon("alert")}<div>
      <h3>${esc(t("ask.busyTitle"))}</h3><p>${esc(t("ask.busyBody"))}</p>
      <details><summary>${esc(t("ask.llmDetails"))}</summary><p dir="ltr">${esc(err.message)}</p></details></div></div>`;
  }
  return `<div class="notice-card" role="alert">${icon("alert")}<div>
      <h3>${esc(t("ask.llmTitle"))}</h3><p>${esc(t("ask.llmBody"))}</p>
      <pre dir="ltr"><code>$env:LLM_PROVIDER = "ollama"; $env:LLM_MODEL = "llama3.1:8b"
python -m newscred serve</code></pre>
      <details><summary>${esc(t("ask.llmDetails"))}</summary><p dir="ltr">${esc(err.message)}</p></details></div></div>`;
}

async function runAsk(question, compare) {
  const box = $("#answers");
  const btn = $("#ask-form button[type=submit]");
  btn.setAttribute("aria-busy", "true");
  box.innerHTML = `<p class="loading-line"><span class="spinner"></span>${esc(t("ask.loading"))}</p>${skeleton(compare ? 2 : 1, true)}`;
  try {
    state.lastAsk = await api("/api/ask", { method: "POST", body: JSON.stringify({ question, baseline: compare }) });
    state.lastAskError = null;
    renderAsk(state.lastAsk);
  } catch (err) {
    state.lastAsk = null;
    state.lastAskError = err;
    box.innerHTML = err.status === 503 ? llmNotice(err) : errorHtml(err);
  } finally {
    btn.removeAttribute("aria-busy");
  }
}

function renderAsk(r) {
  const g = r.grounded;
  const cited = new Set(g.citations);
  $("#answers").innerHTML = `<p class="model-line">${icon("spark")}<span dir="ltr">${esc(tf("ask.model", { model: r.model }))}</span></p>
    <div class="answers">${answerHtml(g, t("ask.grounded"), "grounded", g.evidence)}
    ${r.baseline ? answerHtml(r.baseline, t("ask.baseline"), "baseline", []) : ""}</div>
    <details class="disclosure disclosure--card" open><summary>${esc(t("ask.evidence"))} · ${fmt(g.evidence.length, 0)}</summary>
    <div class="evidence-list" dir="ltr">${g.evidence.map((e) => `<div class="evidence-item ${cited.has(e.id) ? "is-cited" : ""}" id="ev-${esc(e.id)}">
      <b>[${esc(e.id)}]</b><span>${esc(e.text)}</span>${e.inferred ? `<span class="tag">${esc(t("explore.inferred"))}</span>` : ""}</div>`).join("")}</div></details>`;
}

$("#ask-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const q = $("#question").value.trim();
  if (!q) { toast(t("ask.empty")); $("#question").focus(); return; }
  runAsk(q, $("#compare").checked);
});
$("#question").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); $("#ask-form").requestSubmit(); }
});

// ================================================================= guide
function renderGuide() {
  $("#guide").innerHTML = GUIDE[state.lang].map(([h, p, view], i) => `<li style="--i:${i}"><h3>${esc(h)}</h3><p>${esc(p)}</p>
      <button type="button" class="btn btn--ghost" data-view="${esc(view)}">${esc(tf("guide.open", { view: t(`nav.${view}`) }))}${icon("arrow", "ico--flip")}</button></li>`).join("");
  $("#examples").innerHTML = `<span class="label">${esc(t("ask.examples"))}</span>` +
    EXAMPLES.map((q) => `<button type="button" class="chip" data-example="${esc(q)}" dir="ltr" lang="en">${esc(q)}</button>`).join("");
}

// ================================================================= global wiring
function rerender() {
  applyI18n();
  renderGuide();
  renderTree();
  renderLegend();
  renderQueryList();
  renderUsers();
  loadStats();
  loadProperties();
  syncThemeButton();
  requestAnimationFrame(moveIndicator);
}

// After a language switch, redraw whatever the reader already had open.
function redrawOpenViews() {
  if (state.currentClass) selectClass(state.currentClass);
  if (state.currentResource) selectResource(state.currentResource);
  if (state.currentQuery) {
    const result = state.lastResult;
    selectQuery(state.currentQuery).then(() => { if (result) renderResult(result); });
  }
  if (state.lastRecommend) renderRecommend(state.lastRecommend);
  if (state.lastAsk) renderAsk(state.lastAsk);
  else if (state.lastAskError) $("#answers").innerHTML = state.lastAskError.status === 503 ? llmNotice(state.lastAskError) : errorHtml(state.lastAskError);
}

document.addEventListener("click", (e) => {
  const el = e.target.closest("[data-view],[data-class],[data-resource],[data-query],[data-example],[data-resource-jump],[data-copy],[data-cite]");
  if (!el) return;
  if (el.dataset.view) { e.preventDefault(); showView(el.dataset.view); }
  else if (el.dataset.class) selectClass(el.dataset.class);
  else if (el.dataset.resource) selectResource(el.dataset.resource);
  else if (el.dataset.query) selectQuery(el.dataset.query);
  else if (el.dataset.example) { $("#question").value = el.dataset.example; $("#question").focus(); }
  else if (el.dataset.resourceJump) { showView("explore"); selectResource(el.dataset.resourceJump); }
  else if (el.dataset.copy) {
    navigator.clipboard?.writeText(el.dataset.copy).then(() => toast(t("explore.copied")), () => {});
  } else if (el.dataset.cite) {
    const target = document.getElementById(`ev-${el.dataset.cite}`);
    if (target) {
      target.closest("details")?.setAttribute("open", "");
      target.scrollIntoView({ block: "center", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
      target.classList.add("is-flash");
      setTimeout(() => target.classList.remove("is-flash"), 1400);
    }
  }
});

// Tooltips follow the pointer and also appear on keyboard focus.
const tip = $("#tooltip");
function placeTip(text, x, y) {
  tip.textContent = text;
  tip.hidden = false;
  const w = tip.offsetWidth, h = tip.offsetHeight;
  tip.style.left = `${Math.max(12, Math.min(x + 12, window.innerWidth - w - 12))}px`;
  tip.style.top = `${y + 16 + h > window.innerHeight ? y - h - 12 : y + 16}px`;
}
document.addEventListener("pointermove", (e) => {
  const target = e.target.closest?.("[data-tip]");
  if (!target || e.pointerType === "touch") { if (!tip.dataset.focus) tip.hidden = true; return; }
  placeTip(target.dataset.tip, e.clientX, e.clientY);
});
document.addEventListener("focusin", (e) => {
  const target = e.target.closest?.("[data-tip]");
  if (!target) { tip.hidden = true; delete tip.dataset.focus; return; }
  const r = target.getBoundingClientRect();
  tip.dataset.focus = "1";
  placeTip(target.dataset.tip, r.left, r.bottom - 8);
});
document.addEventListener("keydown", (e) => { if (e.key === "Escape") { tip.hidden = true; delete tip.dataset.focus; } });

$("#lang-toggle").addEventListener("click", () => {
  state.lang = state.lang === "en" ? "ar" : "en";
  store.write("nc.lang", state.lang);
  rerender();
  redrawOpenViews();
  toast(t("lang.switched"));
});

const isDark = () => {
  const root = document.documentElement;
  return root.dataset.theme ? root.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
};
function syncThemeButton() { $("#theme-toggle").setAttribute("aria-pressed", String(isDark())); }
$("#theme-toggle").addEventListener("click", () => {
  const next = isDark() ? "light" : "dark";
  document.documentElement.dataset.theme = next;
  store.write("nc.theme", next);
  syncThemeButton();
  toast(t(next === "dark" ? "theme.dark" : "theme.light"));
  if (state.currentResource) drawGraph(state.currentResource); // graph colours are read from the tokens
});
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => {
  syncThemeButton();
  if (state.currentResource) drawGraph(state.currentResource);
});

$("#run-custom").addEventListener("click", (e) =>
  runAndRender(() => api("/api/sparql", { method: "POST", body: JSON.stringify({ query: $("#sparql-editor").value }) }), e.currentTarget));
window.addEventListener("resize", () => requestAnimationFrame(moveIndicator));
window.addEventListener("hashchange", () => { const v = location.hash.slice(1); if (VIEWS.includes(v) && v !== state.view) showView(v, { push: false }); });
document.fonts?.ready.then(moveIndicator);

(async function init() {
  applyI18n();
  syncThemeButton();
  renderGuide();
  renderLegend();
  showView(state.view);
  try {
    const [classes, queries, topics] = await Promise.all([
      api("/api/classes"), api("/api/queries"), api(`/api/instances?cls=${encodeURIComponent("nc:Topic")}`).catch(() => []),
    ]);
    state.classes = classes;
    state.queries = queries;
    state.topics = new Map(topics.map((x) => [x.iri, x.labels]));
  } catch (err) {
    $("#main").insertAdjacentHTML("afterbegin", errorHtml(err));
    return;
  }
  await loadUsers();
  rerender();
  selectClass(`${NC}FlaggedArticle`);
  selectResource(`${RES}article/a09`);
  selectQuery("q01");
  if (state.view === "recommend" && state.currentUser) runRecommend(state.currentUser);
})();
