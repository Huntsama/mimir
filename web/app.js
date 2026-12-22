const $ = (s) => document.querySelector(s);
const $$ = (s) => [...document.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
const MODES = { hybrid: "Everything", graph: "Graph and meaning", vector: "Meaning only", lexical: "Keywords only", agent: "Agent" };
const VIEWS = { ask: "Ask", documents: "Documents", graph: "Graph" };
const plural = (n, one, many = `${one}s`) => `${Number(n).toLocaleString()} ${n === 1 ? one : many}`;
const announce = (text) => { $("#status").textContent = text; };
const sentence = (msg) => String(msg ?? "").replace(/\.?\s*$/, ".");  // server messages may or may not end in a full stop

// Readable names for the documents in the shipped corpus. Anything else shows the title the server gives.
const DOC_NAMES = {
  "be-constitution-en": "Belgian Constitution",
  "be-brussels-identity-nationality": "Brussels Region: identity and nationality",
  "be-commune-registration-guides": "Commune registration guides",
  "be-family-belgium-be": "belgium.be: family",
  "be-government-institutions-belgium-be": "belgium.be: government and institutions",
  "be-immigration-office-third-country-nationals": "Immigration Office: third-country nationals",
  "be-immigration-office-legislation": "Immigration Office: legislation",
  "be-employment-contracts-fps-employment": "FPS Employment: employment contracts",
  "be-foreign-workers-fps-employment": "FPS Employment: foreign workers",
  "be-student-job-official": "Student@work: student jobs",
  "be-minimum-wage": "Belgian minimum wage, 1 April 2026",
  "be-student-means-of-subsistence-2026": "Immigration Office: student means of subsistence 2026-2027",
  "be-search-year-universities": "UHasselt: search year",
  "be-salary-thresholds-2026-firm-summaries": "KPMG and EY: 2026 salary thresholds",
  "be-student-job-650-hours-firm-summaries": "L&E Global: the 650-hour student quota",
  "be-justice-system-e-justice": "EU e-Justice Portal: Belgian courts",
  "be-federal-structure-flanders": "Flanders: Belgium as a federal state",
  "eu-students-researchers-directive-2016-801": "EU Directive 2016/801: students and researchers",
  "eu-blue-card-directive-2021-1883": "EU Directive 2021/1883: Blue Card",
  "eu-single-permit-directive-2024-1233": "EU Directive 2024/1233: single permit",
  "eu-free-movement-directive-2004-38": "EU Directive 2004/38: free movement",
};
// Uploaded files read fine from their file name: "code-nationalite-belge" -> "code nationalite belge".
const docName = (title) => DOC_NAMES[title] || String(title).replace(/-/g, " ");

async function api(path, opts) {
  const r = await fetch(path, opts);
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || `Request failed (${r.status})`);
  return r.json();
}

const stateBlock = (kind, title, text, action = "") =>
  `<div class="state ${kind}"><p class="state-title">${esc(title)}</p>${text ? `<p>${esc(text)}</p>` : ""}${action}</div>`;
const skeleton = (n) => `<div class="skeleton" aria-hidden="true">${"<span></span>".repeat(n)}</div>`;

// ---------- views: #ask, #documents, #graph
const drawn = {};
function showView(moveFocus) {
  const name = VIEWS[location.hash.slice(1)] ? location.hash.slice(1) : "ask";
  $$("[data-view]").forEach((v) => { v.hidden = v.dataset.view !== name; });
  $$("[data-view-link]").forEach((a) => { if (a.dataset.viewLink === name) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current"); });
  document.title = `${VIEWS[name]} · Mimir`;
  if (moveFocus === true) { window.scrollTo(0, 0); $(`[data-view="${name}"] h1`).focus({ preventScroll: true }); }
  // Cytoscape needs a visible container to lay out, so each view draws on first show.
  if (name === "graph" && !drawn.graph) { drawn.graph = true; loadGraph(); }
  if (name === "documents" && !drawn.docs) { drawn.docs = true; loadDocs(); }
  liveGraphs.forEach((cy) => { cy.resize(); cy.fit(undefined, 28); });
}
window.addEventListener("hashchange", () => showView(true));

// Counts, shared by every view.
function showStats(s) {
  if (!s) return;
  const counts = `${plural(s.documents, "document")}, ${plural(s.chunks, "passage")}`;
  $("#holdings").textContent = counts;
  $("#scope-count").textContent = s.documents ? `Indexed now: ${counts}.` : "Nothing is indexed yet, so questions cannot be answered. Indexing may still be running.";
}
const statsReady = api("/api/stats").catch(() => null);
statsReady.then((s) => {
  if (s) return showStats(s);
  $("#holdings").textContent = "Server unreachable";
  $("#scope-count").textContent = "The server could not be reached, so questions cannot be answered right now.";
});

// ---------- graph drawing
// Colour only what people look for; every other type is the neutral "Other".
const TYPE_COLORS = { Procedure: "--n-1", Authority: "--n-2", Law: "--n-3", Document: "--n-4", Right: "--n-6" };
const legendHtml = (nodes, filters = false) => {
  const types = new Set(nodes.map((n) => n.type));
  const named = Object.keys(TYPE_COLORS).filter((t) => types.has(t));
  const other = [...types].some((t) => !TYPE_COLORS[t]);
  const item = (t, v) => filters
    ? `<li><button type="button" class="legend-filter" data-type="${esc(t)}" aria-pressed="true"><i style="background:var(${v})"></i>${esc(t)}</button></li>`
    : `<li><i style="background:var(${v})"></i>${esc(t)}</li>`;
  return [...named.map((t) => item(t, TYPE_COLORS[t])), other ? item("Other", "--n-5") : ""].join("");
};
const typeGroup = (t) => (TYPE_COLORS[t] ? t : "Other");
const color = (t) => css(TYPE_COLORS[t] || "--n-5");
const liveGraphs = new Set();

// labelScale makes up for the zoom-out of a large graph, so its labels stay readable when fitted.
const graphStyle = (labelScale = 1) => {
  const halo = css("--surface");
  return [
    { selector: "node", style: { "background-color": (n) => color(n.data("type")), label: "data(label)", "font-family": "IBM Plex Sans, Arial, sans-serif", "font-size": 10 * labelScale, color: css("--ink-2"), "text-valign": "bottom", "text-margin-y": 4, width: "data(size)", height: "data(size)", "min-zoomed-font-size": 6, "text-wrap": "wrap", "text-max-width": 120 * labelScale, "text-outline-color": halo, "text-outline-width": 2 } },
    { selector: "node[seed = 1]", style: { width: 18, height: 18, "border-width": 2.5, "border-color": css("--accent"), "background-color": halo, "font-weight": 600, color: css("--ink") } },
    { selector: "edge", style: { width: 1, "line-color": css("--rule-strong"), "line-opacity": 0.55, "curve-style": "bezier", "target-arrow-shape": "triangle", "target-arrow-color": css("--rule-strong"), "arrow-scale": 0.6 } },
    { selector: "node.lit", style: { label: "data(name)", color: css("--ink"), "font-weight": 600, "z-index": 10, "text-background-color": halo, "text-background-opacity": 0.9, "text-background-padding": 2, "text-background-shape": "roundrectangle", "text-outline-width": 0 } },
    { selector: "edge.near", style: { width: 1.6, "line-color": css("--accent"), "line-opacity": 1, "target-arrow-color": css("--accent"), "z-index": 9 } },
    { selector: "edge[hot = 1]", style: { width: 2, "line-color": css("--accent"), "target-arrow-color": css("--accent"), label: "data(label)", "font-family": "IBM Plex Sans, Arial, sans-serif", "font-size": 9, color: css("--accent"), "text-rotation": "autorotate", "text-outline-color": halo, "text-outline-width": 2 } },
    { selector: ".faded", style: { opacity: 0.14 } },
    { selector: ".off", style: { display: "none" } },
    { selector: ".context", style: { opacity: 0.4 } },
    { selector: "node.picked", style: { "border-width": 3, "border-color": css("--accent"), color: css("--accent"), "font-weight": 600, label: "data(name)", "z-index": 11, "text-background-color": halo, "text-background-opacity": 0.95, "text-background-padding": 3, "text-background-shape": "roundrectangle", "text-outline-width": 0 } },
  ];
};

// Force layout for the large graphs. Starting from random positions keeps cose from collapsing into knots.
const forceLayout = (spread) => ({ name: "cose", animate: false, randomize: true, padding: 28, nodeDimensionsIncludeLabels: true, nodeRepulsion: (n) => 9000 * spread * (1 + (n.data("size") || 12) / 14), idealEdgeLength: () => 48 * spread, edgeElasticity: () => 80, componentSpacing: 40 * spread, gravity: 1.4, nodeOverlap: 20, numIter: 2000 });

function drawGraph(el, nodes, edges, { seeds = new Set(), path = new Set(), spread = 1, labelTop = Infinity, layout = forceLayout(spread), edgeLabels = true, labelScale = 1, sizes = null, maxZoom = 2.2 } = {}) {
  if (!window.cytoscape) { el.innerHTML = '<p class="muted graph-missing">The graph library did not load, so the drawing is missing. The facts as text are not affected.</p>'; return null; }
  const ids = new Set(nodes.map((n) => n.key)), seen = new Set();
  // One drawn edge per node pair: repeated facts from several passages would pull clusters into knots.
  edges = edges.filter((e) => { const k = `${e.source}|${e.target}`; if (seen.has(k) && !path.has(k)) return false; seen.add(k); return true; });
  const cy = cytoscape({
    container: el,
    elements: [
      ...nodes.map((n, i) => ({ data: { id: n.key, label: i < labelTop || seeds.has(n.key) ? n.name : "", name: n.name, type: n.type, seed: seeds.has(n.key) ? 1 : 0, size: sizes ? sizes[n.key] : 12 } })),
      ...edges.filter((e) => ids.has(e.source) && ids.has(e.target))
        .map((e, i) => ({ data: { id: `e${i}`, source: e.source, target: e.target, label: edgeLabels ? e.type : "", rel: e.type, hot: path.has(`${e.source}|${e.target}`) ? 1 : 0 } })),
    ],
    style: graphStyle(labelScale),
    layout,
    wheelSensitivity: 0.2,
    maxZoom,
    minZoom: 0.2,
  });
  // A force layout has no notion of the canvas shape: turn a tall drawing on its side to use a wide canvas.
  const bb = cy.elements().boundingBox();
  if (sizes && (bb.h > bb.w) !== (cy.height() > cy.width())) {
    cy.nodes().positions((n) => ({ x: n.position("y"), y: n.position("x") }));
    cy.fit(undefined, 28);
  }
  cy.scratch("labelScale", labelScale);
  liveGraphs.add(cy);
  return cy;
}
function dropGraph(cy) { if (cy) { liveGraphs.delete(cy); cy.destroy(); } }
// Canvas colours do not follow CSS, so repaint when the system theme flips.
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => liveGraphs.forEach((cy) => cy.style(graphStyle(cy.scratch("labelScale")))));

// ---------- evidence: passages with the verified quotes marked
// Words only, any punctuation or spacing between them: the same rule as the server's quote check.
const words = (q) => (q.match(/[\p{L}\p{N}_]+/gu) || []).join("[^\\p{L}\\p{N}_]+");

function markQuotes(text, quotes) {
  const ranges = quotes.flatMap((q) => { const m = words(q) && new RegExp(words(q), "iu").exec(text); return m ? [[m.index, m.index + m[0].length]] : []; })
    .sort((a, b) => a[0] - b[0]).reduce((out, r) => { const last = out[out.length - 1]; if (last && r[0] <= last[1]) last[1] = Math.max(last[1], r[1]); else out.push(r); return out; }, []);
  let html = "", at = 0;
  for (const [a, b] of ranges) { html += esc(text.slice(at, a)) + `<mark>${esc(text.slice(a, b))}</mark>`; at = b; }
  html += esc(text.slice(at));
  // PDF text breaks lines mid-sentence: keep paragraphs and article paragraphs (§), let the rest reflow.
  // Runs on the escaped string and only touches whitespace, so it cannot let source text become markup.
  return html.replace(/\s*\n\s*\n\s*/g, "<br><br>").replace(/\s*\n\s*(?=§|Artikel\s|\d+\.\s|[a-z]\)\s)/g, "<br>").replace(/\s*\n\s*/g, " ");
}

const VIA = { vector: "meaning", graph: "graph", lexical: "keywords" };
const viaText = (via) => String(via || "").split("+").map((v) => VIA[v] || v).join(", ");
const sourceOf = (m) => current && current.sources[Number(m.slice(1)) - 1];
const factOf = (m) => current && current.facts[Number(m.slice(1)) - 1];
const pageText = (s) => (s.page ? `p. ${s.page}` : "");
const chipLabel = (m) => { if (m[0] === "F") return `${m} · graph fact`; const s = sourceOf(m); return s && s.page ? `${m} · ${pageText(s)}` : m; };
const chipName = (m) => {
  if (m[0] === "F") return `Open graph fact ${m.slice(1)}`;
  const s = sourceOf(m);
  return s ? `Open source ${m.slice(1)}: ${docName(s.title)}${s.page ? `, page ${s.page}` : ""}` : m;
};
const chip = (m, claim) => `<button type="button" class="chip${m[0] === "F" ? " chip-fact" : ""}" data-cite="${esc(m)}"${claim === undefined ? "" : ` data-claim="${claim}"`} aria-label="${esc(chipName(m))}">${esc(chipLabel(m))}</button>`;

function factQuote(f) {
  const hit = (current.explanation.reasoning_path || []).find((p) => p.source === f.source && p.target === f.target && p.type === f.type);
  return hit && hit.quote;
}
const factLine = (f) => `<span class="fact-end">${esc(f.source)}</span> <span class="fact-rel">${esc(f.type)}</span> <span class="fact-end">${esc(f.target)}</span>`;

function passageHtml(m, claimIndex) {
  if (m[0] === "F") {
    const f = factOf(m);
    if (!f) return `<p class="muted">Fact ${esc(m)} is not in this answer.</p>`;
    const q = factQuote(f);
    return `<header class="passage-head"><p class="label">Graph fact ${esc(m.slice(1))}</p><h3>${factLine(f)}</h3></header>
      ${q ? `<blockquote class="passage-text" dir="auto"><mark>${esc(q)}</mark></blockquote><p class="passage-note">This relation was kept because its quote appears in the source text.</p>`
        : '<p class="passage-note">A relation extracted from the documents. Check it against the passages cited with it.</p>'}`;
  }
  const s = sourceOf(m);
  if (!s) return `<p class="muted">Source ${esc(m)} is not in this answer.</p>`;
  const quotes = claimIndex !== undefined ? current.claims[claimIndex].quotes?.[m] || []
    : current.claims.flatMap((c) => c.quotes?.[m] || []);
  const name = docName(s.title);
  return `<header class="passage-head"><p class="label">Source ${esc(m.slice(1))}${s.page ? ` · page ${esc(s.page)}` : ""}</p><h3>${esc(name)}</h3>
      ${name !== s.title ? `<p class="passage-file">${esc(s.title)}</p>` : ""}</header>
    <div class="passage-text" dir="auto">${markQuotes(s.text, quotes)}</div>
    <p class="passage-note">${quotes.length ? "Highlighted: the words checked against this passage. " : ""}Found by ${esc(viaText(s.via))}.</p>${pageLinks(s.urls)}`;
}

// A passage can run over a page boundary: then both pages are linked, as the quote may be on either.
const pageLinks = (urls = []) => urls.length
  ? `<p class="passage-links">Read the original: ${urls.map((u) => `<a href="${esc(u)}" target="_blank" rel="noopener noreferrer">${esc(new URL(u).hostname + new URL(u).pathname)}</a>`).join(", ")}</p>` : "";

const wide = matchMedia("(min-width: 64rem)");
// Scroll only if the highlight is out of sight, stopping below the sticky document header.
function scrollToMark(box) {
  box.scrollTop = 0;
  const mark = box.querySelector("mark"), head = box.querySelector(".passage-head");
  if (!mark) return;
  const m = mark.getBoundingClientRect(), b = box.getBoundingClientRect();
  if (m.bottom > b.bottom) box.scrollTop = m.top - b.top - (head ? head.offsetHeight : 0) - 16;
}
function setActiveChip(m, claim) {
  $$("#result [data-cite]").forEach((b) => {
    if (b.dataset.cite === m && (claim === undefined || b.dataset.claim === String(claim))) b.setAttribute("aria-current", "true");
    else b.removeAttribute("aria-current");
  });
}
function openCitation(m, claim, quiet) {
  const html = passageHtml(m, claim);
  setActiveChip(m, claim);
  if (wide.matches) {
    const reader = $("#reader");
    reader.innerHTML = `<div class="reader-body">${html}</div>`;
    reader.hidden = false;
    $("#scope").hidden = true;
    scrollToMark(reader);
    if (!quiet) announce(`Showing ${m[0] === "F" ? "graph fact" : "source"} ${m.slice(1)} in the side panel.`);
  } else if (!quiet) {
    $("#passage-body").innerHTML = html;
    const dlg = $("#passage-dialog");
    dlg.showModal();
    scrollToMark($("#passage-body"));
  }
}
$("#passage-dialog").addEventListener("click", (e) => { if (e.target === e.currentTarget) e.currentTarget.close(); });

// ---------- rendering an answer
function renderClaims(r) {
  return `<ol class="claims">${r.claims.map((c, i) => {
    const quoted = c.cites.filter((m) => c.quotes?.[m]?.length);
    const bare = c.cites.filter((m) => !quoted.includes(m));
    return `<li class="claim"><p class="claim-text" dir="auto">${esc(c.text)}</p>
      ${quoted.map((m) => c.quotes[m].map((q) => `<figure class="quote"><blockquote dir="auto">${esc(q)}</blockquote><figcaption>${chip(m, i)}</figcaption></figure>`).join("")).join("")}
      ${bare.length ? `<p class="bare-cites">${bare.map((m) => chip(m, i)).join("")}</p>` : ""}</li>`;
  }).join("")}</ol><p class="check-note">Quotes are checked word for word against the cited passage, then a second model pass checks that the passage states the claim. Both can miss something: read the passage.</p>`;
}

function renderAbstain(r) {
  const retry = r.mode !== "lexical" && r.sources.length ? '<button type="button" class="btn" id="retry-keywords">Search by keywords instead</button>' : "";
  return `<div class="state abstain"><p class="state-title">No supported answer</p>
    <p dir="auto">${esc(r.answer)}</p>
    <p>Mimir answers only when it can quote a passage. This does not mean no rule exists, only that it was not found here.</p>
    <ul><li>Try the official words, such as <em>domicile</em>, <em>main residence</em> or <em>residence card</em>.</li>
    <li>If a deadline is running, contact your commune rather than waiting on this search.</li></ul>${retry}</div>`;
}

function renderSourceIndex(r) {
  const cited = new Set(r.claims.flatMap((c) => c.cites));
  const row = (s, i) => {
    const m = `S${i + 1}`;
    return { cited: cited.has(m), html: `<li><button type="button" class="source-row" data-cite="${m}" aria-label="${esc(chipName(m))}"><span class="source-mark">${m}</span><span class="source-name">${esc(docName(s.title))}</span><span class="source-page">${esc(pageText(s))}</span></button></li>` };
  };
  const rows = r.sources.map(row);
  const on = rows.filter((x) => x.cited), off = rows.filter((x) => !x.cited);
  $("#sources-title").textContent = r.claims.length ? "Sources" : "Passages looked at";
  return on.map((x) => x.html).join("") + (off.length && on.length ? `<li class="source-divider">Also looked at, not cited</li>` : "") + off.map((x) => x.html).join("");
}

const edgeKey = (e) => `${e.source}|${e.target}`;
let questionGraph = null, showingAll = false;

function citedGraphParts(r) {
  const all = r.graph?.nodes || [];
  const byKey = Object.fromEntries(all.map((n) => [n.key, n]));
  const cited = (r.explanation?.reasoning_path || []).filter((f) => f.source_key && f.target_key);
  const nodeFor = (k, name) => byKey[k] || { key: k, name, type: "Concept" };
  const nodes = [...new Map(cited.flatMap((f) => [[f.source_key, nodeFor(f.source_key, f.source)], [f.target_key, nodeFor(f.target_key, f.target)]])).values()];
  const edges = cited.map((f) => ({ source: f.source_key, target: f.target_key, type: f.type }));
  return { nodes, edges, path: new Set(edges.map(edgeKey)) };
}

// A few cited facts read top to bottom, in the direction of each relation.
const factLayout = { name: "breadthfirst", directed: true, animate: false, padding: 30, spacingFactor: 1.15, nodeDimensionsIncludeLabels: true };
// Drawing pays off only when the facts hang together: an entity shared by two facts, or a short link between them.
const isConnected = (edges) => { const deg = {}; for (const e of edges) { deg[e.source] = (deg[e.source] || 0) + 1; deg[e.target] = (deg[e.target] || 0) + 1; } return Object.values(deg).some((d) => d >= 2); };

// What the answer used, and how it hangs together: the cited facts, plus only the entities on the shortest
// links (at most 3 steps) between them, or between them and the question's own entities.
function focusedParts(r) {
  const parts = citedGraphParts(r);
  if (!parts.nodes.length) return parts;
  const all = r.graph?.nodes || [], gEdges = r.graph?.edges || [];
  const byKey = Object.fromEntries(all.map((n) => [n.key, n]));
  const adj = {};
  for (const e of [...gEdges, ...parts.edges]) { (adj[e.source] ||= new Set()).add(e.target); (adj[e.target] ||= new Set()).add(e.source); }
  const cited = new Set(parts.nodes.map((n) => n.key)), seeds = new Set(all.filter((n) => n.hops === 0).map((n) => n.key));
  const keep = new Set(cited);
  for (const start of cited) {
    // Breadth first from one cited entity until another cited entity or a question entity is reached.
    const prev = new Map([[start, null]]); let frontier = [start], hit = null;
    for (let d = 0; d < 3 && frontier.length && !hit; d++) {
      const next = [];
      for (const k of frontier) for (const nb of adj[k] || []) {
        if (prev.has(nb)) continue;
        prev.set(nb, k);
        if ((cited.has(nb) || seeds.has(nb)) && nb !== start) { hit = nb; break; }
        next.push(nb);
      }
      frontier = next;
    }
    for (let k = hit; k; k = prev.get(k)) keep.add(k);
  }
  const nodes = [...keep].map((k) => parts.nodes.find((n) => n.key === k) || byKey[k]).filter(Boolean);
  const seen = new Set(parts.edges.map(edgeKey));
  const links = gEdges.filter((e) => keep.has(e.source) && keep.has(e.target) && !seen.has(edgeKey(e)) && seen.add(edgeKey(e)));
  return { nodes, edges: [...parts.edges, ...links], path: parts.path, seeds: new Set([...keep].filter((k) => seeds.has(k))), linkers: [...keep].filter((k) => !cited.has(k)).length };
}
const degreeSizes = (nodes, edges, min, span) => {
  const deg = {}; for (const e of edges) { deg[e.source] = (deg[e.source] || 0) + 1; deg[e.target] = (deg[e.target] || 0) + 1; }
  const top = Math.max(1, ...Object.values(deg)), sizes = {};
  for (const n of nodes) sizes[n.key] = Math.round(min + span * Math.sqrt((deg[n.key] || 0) / top));
  return sizes;
};

function drawQuestionGraph(r) {
  const el = $("#qgraph"), parts = citedGraphParts(r), focus = focusedParts(r), all = r.graph?.nodes || [];
  dropGraph(questionGraph); questionGraph = null;
  const showAll = showingAll && all.length;
  const toggle = $("#graph-toggle");
  toggle.hidden = !all.length;
  toggle.setAttribute("aria-expanded", showAll ? "true" : "false");
  toggle.textContent = showAll ? (parts.nodes.length ? "Show only the cited facts" : "Hide the surrounding graph") : `Show the surrounding graph (${plural(all.length, "entity", "entities")})`;
  el.classList.toggle("compact-all", Boolean(showAll));
  const seedKey = '<li><i class="seed-key"></i>In your question</li>';
  $("#qlegend").innerHTML = showAll || isConnected(focus.edges) ? seedKey + legendHtml(showAll ? all : focus.nodes) : "";
  const drawable = parts.nodes.length && isConnected(focus.edges);
  $("#qnote").textContent = !showAll && parts.nodes.length && !drawable ? "These facts share no entity and no short link joins them, so the list above says all there is." : "";
  if (!showAll && !drawable) { el.hidden = true; return; }
  el.hidden = false;
  el.innerHTML = "";
  el.setAttribute("aria-label", showAll ? "Graph of the entities around the question, with the cited facts highlighted" : "Graph of the facts listed above");
  const seeds = new Set(all.filter((n) => n.hops === 0).map((n) => n.key));
  questionGraph = showAll ? drawGraph(el, all, r.graph.edges || [], { seeds, path: parts.path, labelTop: 0, labelScale: 2.1, sizes: degreeSizes(all, r.graph.edges || [], 8, 14), maxZoom: 1 })
    : drawGraph(el, focus.nodes, focus.edges, { seeds: focus.seeds, path: parts.path, layout: factLayout, edgeLabels: true, labelScale: 1.4, maxZoom: 1.3 });
  if (questionGraph && showAll) {
    // Name only what the answer used: the cited relations, their ends and the question's own entities.
    const used = new Set(parts.nodes.map((n) => n.key));
    questionGraph.nodes().forEach((n) => { if (used.has(n.id()) || n.data("seed")) n.addClass("lit"); else n.addClass("context"); });
    questionGraph.edges().forEach((e) => { if (!e.data("hot")) e.addClass("context"); });
  }
  if (questionGraph && !showAll) questionGraph.edges().forEach((e) => { if (!e.data("hot")) e.addClass("context"); });
}

function renderFacts(r) {
  const cited = [...new Set(r.claims.flatMap((c) => c.cites).filter((m) => m[0] === "F"))].sort((a, b) => a.slice(1) - b.slice(1));
  const usesGraph = (r.graph?.nodes || []).length > 0;
  $("#graph-block").hidden = !r.claims.length || (!cited.length && !usesGraph);  // no answer, so no facts behind it
  if (!cited.length) return usesGraph ? '<p class="muted">This answer quotes passages only and needed no graph facts. You can still explore the graph around your question.</p>' : '<p class="muted">This answer cites passages only, no graph facts.</p>';
  return `<ul class="fact-list">${cited.map((m) => { const f = factOf(m); return f ? `<li><span class="fact-line">${factLine(f)}</span>${chip(m)}</li>` : ""; }).join("")}</ul>`;
}

// ---------- consumption: where the time and the model calls of an answer went
const USAGE_KEY = "mimir-usage-history";
const loadHistory = () => { try { return JSON.parse(localStorage.getItem(USAGE_KEY)) || []; } catch { return []; } };
function remember(entry) {
  const list = [...loadHistory(), entry].slice(-30);
  try { localStorage.setItem(USAGE_KEY, JSON.stringify(list)); } catch { /* private mode: only this answer is shown */ }
  return list;
}
// Repeated steps (a second search) are merged, so each step appears once.
function stepUsage(r) {
  const rows = new Map();
  let t = r.started, calls = 0, tokens = 0;
  for (const s of r.trace) {
    const row = rows.get(s.step) || { step: s.step, seconds: 0, calls: 0, tokens: 0 };
    row.seconds += s.t - t; row.calls += (s.calls || 0) - calls; row.tokens += (s.tokens || 0) - tokens;
    t = s.t; calls = s.calls || 0; tokens = s.tokens || 0;
    rows.set(s.step, row);
  }
  return [...rows.values()];
}
const bars = (rows, max, label) => `<ul class="bars">${rows.map((x) =>
  `<li title="${esc(x.title)}"><span class="bar-name" dir="auto">${esc(x.name)}</span><span class="bar-track"><i style="width:${max ? Math.max(1, (x.value / max) * 100) : 0}%"></i></span><span class="bar-value">${esc(x.text)}</span></li>`).join("")}</ul>${label ? `<p class="small muted">${esc(label)}</p>` : ""}`;
const nf = (n) => Number(n).toLocaleString();
function renderUsage(r, q) {
  const steps = stepUsage(r), u = r.usage || { calls: 0, tokens: 0 };
  const history = remember({ q, seconds: r.latency_s, tokens: u.tokens, calls: u.calls });
  const stepRows = steps.map((s) => ({ name: STEP_NAMES[s.step] || s.step, value: s.seconds, text: `${s.seconds.toFixed(1)} s`, title: `${s.calls} model calls, ${nf(s.tokens)} tokens` }));
  const recent = history.slice(-8);
  const histRows = recent.map((h) => ({ name: h.q, value: h.tokens, text: `${nf(h.tokens)} tokens`, title: `${h.q}: ${h.seconds} s, ${h.calls} model calls` }));
  return `<dl class="usage-tiles"><div><dt>Time</dt><dd>${esc(r.latency_s)} s</dd></div><div><dt>Model calls</dt><dd>${nf(u.calls)}</dd></div><div><dt>Tokens</dt><dd>${nf(u.tokens)}</dd></div></dl>
    <h4 class="usage-sub">Time per step</h4>${bars(stepRows, Math.max(...steps.map((s) => s.seconds), 0))}
    <h4 class="usage-sub">Tokens, your recent questions</h4>${bars(histRows, Math.max(...recent.map((h) => h.tokens), 0), "Last is this one. Kept in this browser only.")}`;
}

const STEP_NAMES = { analyze: "Read the question", retrieve: "Searched the passages and the graph", grade: "Checked whether the evidence is enough", generate: "Wrote claims and checked each quote", verify: "Checked each claim against its sources", agent: "Agent step" };
function stepDetail(t) {
  switch (t.step) {
    case "analyze": return t.keywords?.length ? `Key terms: ${t.keywords.join(", ")}` : "";
    case "retrieve": return [t.chunks !== undefined && plural(t.chunks, "passage"), t.facts !== undefined && plural(t.facts, "graph fact")].filter(Boolean).join(", ");
    case "grade": return t.sufficient ? "Enough evidence" : `Not enough. Searched again with: ${t.query}`;
    case "generate": return t.abstained ? "No evidence to answer from" : `${plural(t.claims, "claim")} kept, ${t.rejected} removed`;
    case "agent": return `${t.n ? `${t.n}. ` : ""}${t.tool}${t.input ? ` "${t.input}"` : ""}${t.error ? ` (${t.error})` : t.tool === "answer" ? "" : `: ${plural(t.new, "new passage")}`}${t.thought ? `. ${t.thought}` : ""}`;
    case "verify": return `${plural(t.kept, "claim")} kept, ${t.unsupported} unsupported, ${t.off_topic} off topic`;
    default: return "";
  }
}
const renderTrace = (trace) => trace.map((t) => {
  const d = stepDetail(t);
  return `<li><span>${esc(STEP_NAMES[t.step] || t.step)}</span>${d ? `<span class="muted"> ${esc(d)}</span>` : ""}</li>`;
}).join("");

// ---------- the route: every step the answer went through, in order, with what it found
const ROUTE_NAMES = { analyze: "Read", retrieve: "Search", grade: "Enough?", generate: "Write", verify: "Verify", agent: "Agent" };
function routeSteps(r) {
  const out = []; let t = r.started;
  for (const s of r.trace || []) {
    const sec = t ? s.t - t : 0; t = s.t;
    const last = out[out.length - 1];
    if (s.step === "agent" && last && last.step === "agent") { last.n += 1; last.seconds += sec; continue; }
    out.push({ step: s.step, seconds: sec, n: 1, raw: s });
  }
  return out.map((x) => {
    const s = x.raw; let o = "", state = "ok";
    switch (x.step) {
      case "analyze": o = s.abroad ? "Another country: stopped" : plural(s.keywords?.length || 0, "key term"); if (s.abroad) state = "retry"; break;
      case "retrieve": o = [s.chunks !== undefined && plural(s.chunks, "passage"), s.facts && plural(s.facts, "fact")].filter(Boolean).join(" · "); break;
      case "grade": o = s.sufficient ? "Enough evidence" : "Too thin: searched again"; if (!s.sufficient) state = "retry"; break;
      case "generate": o = s.abstained ? "Nothing to quote" : `${plural(s.claims, "claim")}${s.rejected ? ` · ${s.rejected} failed the quote check` : ""}`; break;
      case "verify": { const d = (s.unsupported || 0) + (s.off_topic || 0); o = !s.kept && !d ? "Nothing to check" : `${s.kept} kept${d ? ` · ${d} dropped` : ""}`; break; }
      case "agent": o = plural(x.n, "tool step"); break;
    }
    return { name: ROUTE_NAMES[x.step] || x.step, full: STEP_NAMES[x.step] || x.step, detail: x.step === "agent" ? "" : stepDetail(s), o, state, seconds: x.seconds };
  });
}
const routeHtml = (steps, pending = false) => steps.map((s, i) =>
  `<li class="route-step" data-state="${pending ? "pending" : s.state}" style="--i:${i}"${s.detail ? ` title="${esc(s.detail)}"` : ""}>
    <b>${esc(s.name)}</b><span class="route-what">${esc(pending ? s.full : s.o)}</span>${!pending && s.seconds > 0.05 ? `<span class="route-time">${s.seconds.toFixed(1)} s</span>` : ""}</li>`).join("");
const pendingRoute = (mode) => mode === "agent"
  ? [["Agent", "Choose where to look, search, read, repeat"], ["Write", "Write claims and check each quote"], ["Verify", "Check each claim against its sources"]]
  : [["Read", "Read the question"], ["Search", mode === "lexical" ? "Search by keywords" : "Search passages and graph"], ...(mode === "graph" || mode === "hybrid" ? [["Enough?", "Check the evidence is enough"]] : []), ["Write", "Write claims and check each quote"], ["Verify", "Check each claim against its sources"]];


// ---------- asking
let current = null, busy = false, lastQuestion = "";
// The question stays in the box, so the answer repeats it only once the box says something else.
function showAskedLine() {
  const el = $("#asked"), edited = lastQuestion && $("#q").value.trim() !== lastQuestion;
  el.textContent = edited ? `Answer to: ${lastQuestion}` : "";
  el.hidden = !edited;
}
async function askQuestion(q) {
  if (busy) return;
  busy = true;
  const mode = $("#mode").value, btn = $("#ask-btn");
  btn.disabled = true; btn.textContent = "Asking…";
  document.body.classList.add("asked");
  $("#q").rows = 2; fitQuestion();
  $("#start").hidden = true;
  $("#result").hidden = false;
  $("#after-answer").hidden = true;
  $("#reader").hidden = true;
  $("#scope").hidden = false;
  lastQuestion = q; showAskedLine();
  $("#meta").textContent = "";
  $("#route").hidden = true;
  $("#warnings").innerHTML = "";
  dropGraph(questionGraph); questionGraph = null; showingAll = false;
  current = null;
  const started = Date.now();
  $("#answer").innerHTML = `<div class="working"><div class="working-bar" aria-hidden="true"></div>
    <p class="state-title">Working through the documents <span id="elapsed" class="muted" aria-hidden="true"></span></p>
    <ol class="route" aria-label="Steps Mimir will take">${routeHtml(pendingRoute(mode).map(([name, full]) => ({ name, full })), true)}</ol>
    <p class="muted">The answer appears when the last step is done. On the free API tier this can take up to about two minutes.</p></div>`;
  announce("Searching the documents. This can take up to about two minutes.");
  const tick = setInterval(() => { const el = $("#elapsed"); if (el) el.textContent = `${Math.round((Date.now() - started) / 1000)} s`; }, 1000);
  try {
    const r = current = await api("/api/ask", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ question: q, mode }) });
    const noAnswer = r.abstained || !r.claims.length;
    const retried = r.explanation.agent_steps ? plural(r.explanation.agent_steps, "agent step") : r.explanation.corrective_retries ? "question rewritten once" : "";
    $("#meta").textContent = [!noAnswer && plural(r.claims.length, "claim"), MODES[r.mode] || r.mode, retried, r.latency_s !== undefined && `${r.latency_s} s`].filter(Boolean).join(" · ");
    $("#warnings").innerHTML = r.warnings.map((w) => `<div class="state warning"><p class="state-title">Check this answer</p><p dir="auto">${esc(w)}</p></div>`).join("");
    $("#answer").innerHTML = noAnswer ? renderAbstain(r) : renderClaims(r);
    $("#sources").innerHTML = renderSourceIndex(r);
    $("#sources-block").hidden = !r.sources.length;
    $("#facts").innerHTML = renderFacts(r);
    showingAll = false;
    $("#usage").innerHTML = renderUsage(r, q);
    $("#trace").innerHTML = renderTrace(r.trace);
    const route = routeSteps(r);
    $("#route").innerHTML = routeHtml(route); $("#route").hidden = !route.length;
    $("#route").style.maxWidth = `${route.length * 9}rem`;  // a short route keeps its stops close together
    $("#after-answer").hidden = false;
    if (!$("#graph-block").hidden) drawQuestionGraph(r);
    const first = r.claims.flatMap((c) => c.cites).find((m) => m[0] === "S");
    if (first) openCitation(first, r.claims.findIndex((c) => c.cites.includes(first)), true);
    else { $("#reader").hidden = true; $("#scope").hidden = false; }
    announce(noAnswer ? "No supported answer was found." : `Answer ready: ${plural(r.claims.length, "claim")}${r.warnings.length ? ", with a warning" : ""}.`);
  } catch (e) {
    current = null;
    $("#answer").innerHTML = stateBlock("error", "Mimir could not answer this", `${sentence(e.message)} Your question is still in the box.`, '<button type="button" class="btn" id="retry-ask">Try again</button>');
    announce("The question could not be answered.");
  } finally {
    clearInterval(tick);
    busy = false;
    btn.disabled = false; btn.textContent = "Ask";
  }
}

$("#result").addEventListener("click", (e) => {
  const c = e.target.closest("[data-cite]");
  if (c && current) return openCitation(c.dataset.cite, c.dataset.claim === undefined ? undefined : Number(c.dataset.claim));
  if (e.target.closest("#retry-ask")) return askQuestion(lastQuestion);
  if (e.target.closest("#retry-keywords")) { $("#mode").value = "lexical"; return askQuestion(lastQuestion); }
  if (e.target.closest("#graph-toggle") && current) { showingAll = !showingAll; drawQuestionGraph(current); }
});

function fitQuestion() { const q = $("#q"); q.style.height = "auto"; q.style.height = `${q.scrollHeight + 2}px`; }
$("#q").addEventListener("input", () => { fitQuestion(); showAskedLine(); });
$("#ask-form").addEventListener("submit", (e) => { e.preventDefault(); const q = $("#q").value.trim(); if (q.length >= 2) askQuestion(q); });
// On a touch keyboard Enter stays a new line; the Ask button submits.
$("#q").addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !matchMedia("(pointer: coarse)").matches) { e.preventDefault(); $("#ask-form").requestSubmit(); } });
$("#suggest").addEventListener("click", (e) => {
  const b = e.target.closest("button"); if (!b) return;
  $("#q").value = b.querySelector(".ex").textContent.trim(); $("#ask-form").requestSubmit();
});

// ---------- graph view
let bigGraph = null, graphNodes = [], graphDegree = {};
const hiddenTypes = new Set();
function renderEntityList() {
  const f = $("#entity-find").value.trim().toLowerCase();
  const shown = graphNodes.filter((n) => !hiddenTypes.has(typeGroup(n.type)) && (!f || n.name.toLowerCase().includes(f))).slice(0, f ? 30 : 14);
  $("#entity-list-title").textContent = f ? `Matching “${$("#entity-find").value.trim()}”` : "Most connected";
  $("#entity-list").innerHTML = shown.length
    ? shown.map((n) => `<li><button type="button" data-key="${esc(n.key)}" aria-pressed="${bigGraph && bigGraph.getElementById(n.key).hasClass("picked")}"><span><i class="dot" style="background:var(${TYPE_COLORS[n.type] || "--n-5"})"></i>${esc(n.name)}</span><span class="muted">${graphDegree[n.key] || 0}</span></button></li>`).join("")
    : '<li class="muted entity-none">No entity in this view matches.</li>';
}
function applyTypeFilter() {
  if (!bigGraph) return;
  bigGraph.batch(() => bigGraph.nodes().forEach((n) => n.toggleClass("off", hiddenTypes.has(typeGroup(n.data("type"))))));
  const picked = bigGraph.$("node.picked");
  if (picked.length && picked.hasClass("off")) pickEntity(null);
  renderEntityList();
}
const retryButton = (id) => `<button type="button" class="btn" id="${id}">Try again</button>`;

function entityDetail(cy, node) {
  const rels = node.connectedEdges().map((e) => {
    const out = e.source().id() === node.id();
    return `<li><span class="fact-rel${out ? "" : " in"}">${esc(e.data("label"))}</span><span class="sr">${out ? " to" : " from"}</span> <span class="fact-end">${esc((out ? e.target() : e.source()).data("name"))}</span></li>`;
  }).join("");
  const d = node.data("description");
  return `<p class="label">${esc(node.data("type"))}</p><h2>${esc(node.data("name"))}</h2>${d ? `<p>${esc(d)}</p>` : ""}
    ${rels ? `<ul class="rel-list">${rels}</ul>` : '<p class="muted">No relations in this view.</p>'}
    <button type="button" class="btn-text" id="entity-clear">Clear selection</button>`;
}
const ENTITY_HINT = '<p class="muted">Select an entity to see what it is linked to.</p>';
// A selection opens its neighbourhood into a ring around it, grouped by type; clearing puts every node back.
const EASE = "ease-out-cubic";
function restorePositions(cy) {
  const home = cy.scratch("home"); if (!home) return;
  cy.nodes().forEach((n) => { const p = home[n.id()]; if (p) n.animate({ position: p }, { duration: 260, easing: EASE }); });
  cy.removeScratch("home");
}
function ringAround(cy, node) {
  const home = {}; cy.nodes().forEach((n) => { home[n.id()] = { ...n.position() }; });
  cy.scratch("home", home);
  const c = node.position(), ring = node.neighborhood("node").sort((a, b) => typeGroup(a.data("type")).localeCompare(typeGroup(b.data("type"))) || a.data("name").localeCompare(b.data("name")));
  const r = Math.max(230, ring.length * 30);
  ring.forEach((n, i) => {
    const a = -Math.PI / 2 + (2 * Math.PI * i) / ring.length;
    n.animate({ position: { x: c.x + 1.7 * r * Math.cos(a), y: c.y + r * Math.sin(a) } }, { duration: 260, easing: EASE });
  });
  return { x1: c.x - 1.7 * r - 140, x2: c.x + 1.7 * r + 140, y1: c.y - r - 60, y2: c.y + r + 60 };
}
function pickEntity(key) {
  const cy = bigGraph; if (!cy) return;
  restorePositions(cy);
  cy.elements().removeClass("faded picked near lit");
  $$("#entity-list button").forEach((b) => b.setAttribute("aria-pressed", b.dataset.key === key));
  if (!key) { $("#entity-detail").innerHTML = ENTITY_HINT; setTimeout(() => cy.animate({ fit: { eles: cy.elements(":visible"), padding: 28 }, duration: 260, easing: EASE }), 280); return; }
  const node = cy.getElementById(key);
  if (!node.length) return;
  cy.elements().not(node.closedNeighborhood()).addClass("faded");
  node.addClass("picked"); node.connectedEdges().addClass("near"); node.neighborhood("node").addClass("lit");
  const box = ringAround(cy, node);
  const z = Math.min(cy.maxZoom(), cy.width() / (box.x2 - box.x1), cy.height() / (box.y2 - box.y1));
  cy.animate({ zoom: z, pan: { x: cy.width() / 2 - z * (box.x1 + box.x2) / 2, y: cy.height() / 2 - z * (box.y1 + box.y2) / 2 } }, { duration: 260, easing: EASE });
  $("#entity-detail").innerHTML = entityDetail(cy, node);
}

async function loadGraph() {
  const state = $("#graph-state"), layout = $("#graph-layout");
  layout.hidden = true;
  state.innerHTML = `${skeleton(1)}<p class="muted">Loading the graph…</p>`;
  try {
    const [s, g] = await Promise.all([statsReady, api("/api/graph?limit=90")]);
    if (s) $("#stats").textContent = [plural(s.documents, "document"), plural(s.chunks, "passage"), plural(s.entities, "entity", "entities"), plural(s.relations, "relation")].join(" · ");
    if (!g.nodes.length) {
      state.innerHTML = stateBlock("empty", "The graph is empty", "Entities and relations appear here once documents are indexed. If indexing is running, look again when it finishes.", retryButton("graph-retry"));
      return;
    }
    state.innerHTML = "";
    layout.hidden = false;
    // The most connected first, whichever order the backend sends: only these get a label.
    const degree = {};
    for (const e of g.edges) { degree[e.source] = (degree[e.source] || 0) + 1; degree[e.target] = (degree[e.target] || 0) + 1; }
    // An entity with no relation in this sample says nothing about connections: leave it out of the drawing.
    const nodes = [...g.nodes].filter((n) => degree[n.key]).sort((a, b) => degree[b.key] - degree[a.key]);
    const top = degree[nodes[0].key], sizes = {};
    for (const n of nodes) sizes[n.key] = Math.round(9 + 25 * Math.sqrt(degree[n.key] / top));
    graphNodes = nodes; graphDegree = degree;
    dropGraph(bigGraph);
    const el = $("#biggraph"); el.innerHTML = "";
    const narrow = matchMedia("(max-width: 40rem)").matches;  // a phone zooms out further, so fewer and larger labels
    bigGraph = drawGraph(el, nodes, g.edges, { spread: 2.1, labelTop: narrow ? 6 : 12, labelScale: narrow ? 3.4 : 2.5, sizes, maxZoom: narrow ? 0.5 : 0.7 });
    if (bigGraph) {
      for (const n of nodes) bigGraph.getElementById(n.key).data("description", n.description || "");
      bigGraph.on("tap", "node", (e) => pickEntity(e.target.id()));
      bigGraph.on("tap", (e) => { if (e.target === bigGraph) pickEntity(null); });
      // Hover previews a neighbourhood without changing the selection.
      bigGraph.on("mouseover", "node", (e) => { if (!bigGraph.$("node.picked").length) { e.target.addClass("lit"); e.target.connectedEdges().addClass("near"); } });
      bigGraph.on("mouseout", "node", (e) => { if (!bigGraph.$("node.picked").length) { e.target.removeClass("lit"); e.target.connectedEdges().removeClass("near"); } });
    }
    $("#legend").innerHTML = legendHtml(nodes, true);
    hiddenTypes.clear(); $("#entity-find").value = "";
    renderEntityList();
    $("#entity-detail").innerHTML = bigGraph ? ENTITY_HINT : "";
  } catch (e) {
    state.innerHTML = stateBlock("error", "The graph could not be loaded", sentence(e.message), retryButton("graph-retry"));
  }
}
$("#graph-state").addEventListener("click", (e) => { if (e.target.closest("#graph-retry")) loadGraph(); });
$("#entity-list").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) pickEntity(b.getAttribute("aria-pressed") === "true" ? null : b.dataset.key); });
$("#legend").addEventListener("click", (e) => {
  const b = e.target.closest(".legend-filter"); if (!b) return;
  const on = b.getAttribute("aria-pressed") !== "true";
  b.setAttribute("aria-pressed", on); on ? hiddenTypes.delete(b.dataset.type) : hiddenTypes.add(b.dataset.type);
  applyTypeFilter();
});
$("#entity-find").addEventListener("input", renderEntityList);
$("#entity-detail").addEventListener("click", (e) => { if (e.target.closest("#entity-clear")) pickEntity(null); });
const zoomBy = (f) => { if (bigGraph) bigGraph.zoom({ level: bigGraph.zoom() * f, renderedPosition: { x: bigGraph.width() / 2, y: bigGraph.height() / 2 } }); };
$("#zoom-in").addEventListener("click", () => zoomBy(1.3));
$("#zoom-out").addEventListener("click", () => zoomBy(1 / 1.3));
$("#zoom-fit").addEventListener("click", () => { if (bigGraph) bigGraph.fit(undefined, 28); });

// ---------- documents view
let docs = [];
function renderDocs() {
  const f = $("#doc-filter").value.trim().toLowerCase();
  const shown = docs.filter((d) => `${docName(d.title)} ${d.title} ${d.source || ""}`.toLowerCase().includes(f));
  $("#doc-count").textContent = docs.length ? `${shown.length} of ${docs.length}` : "";
  $("#doclist").setAttribute("aria-busy", "false");
  $("#doclist").innerHTML = shown.length
    ? shown.map((d) => {
      const meta = [d.source || d.title, d.chars ? `${Math.round(d.chars / 1000)}k characters` : "", d.ocr ? "scanned" : ""].filter(Boolean).join(" · ");
      return `<li class="doc"><button type="button" class="doc-open" data-id="${esc(d.id)}" aria-pressed="false"><span class="doc-name">${esc(docName(d.title))}</span><span class="doc-meta">${esc(meta)}</span></button>
        <button type="button" class="btn-text doc-remove" data-remove="${esc(d.id)}" aria-label="Remove ${esc(docName(d.title))}">Remove</button></li>`;
    }).join("")
    : docs.length ? `<li>${stateBlock("empty", "No document matches that filter", "Try part of the name, such as commune or residence.")}</li>`
      : `<li>${stateBlock("empty", "No documents yet", "Nothing is indexed. If indexing is running, look again when it finishes. New documents can be added with scripts/ingest.py or under Manage.", retryButton("docs-retry"))}</li>`;
}
async function loadDocs() {
  $("#doclist").setAttribute("aria-busy", "true");
  $("#doclist").innerHTML = `<li>${skeleton(5)}</li><li class="sr">Loading documents</li>`;
  try { docs = await api("/api/documents"); renderDocs(); }
  catch (e) {
    $("#doclist").setAttribute("aria-busy", "false");
    $("#doc-count").textContent = "";
    $("#doclist").innerHTML = `<li>${stateBlock("error", "The documents could not be loaded", sentence(e.message), retryButton("docs-retry"))}</li>`;
  }
}
$("#doc-filter").addEventListener("input", renderDocs);
$("#manage-toggle").addEventListener("click", (e) => {
  const on = e.currentTarget.getAttribute("aria-expanded") !== "true";
  e.currentTarget.setAttribute("aria-expanded", on);
  $("#manage-bar").hidden = !on;
  $("#doclist").classList.toggle("managing", on);
});

$("#doclist").addEventListener("click", async (e) => {
  if (e.target.closest("#docs-retry")) return loadDocs();
  const rm = e.target.closest("[data-remove]");
  if (rm) return openDelete(docs.find((d) => d.id === rm.dataset.remove));
  const b = e.target.closest(".doc-open"); if (!b) return;
  $$("#doclist .doc-open").forEach((x) => x.setAttribute("aria-pressed", x === b));
  const panel = $("#similar");
  panel.innerHTML = '<p class="muted">Finding the closest documents…</p>';
  try {
    const recs = await api(`/api/recommend?doc_id=${encodeURIComponent(b.dataset.id)}`);
    panel.innerHTML = `<p class="label">Closest to</p><h2>${esc(b.querySelector(".doc-name").textContent)}</h2>` + (recs.length
      ? `<ul class="plain-list">${recs.map((r) => `<li><span>${esc(docName(r.title))}</span><span class="score">${Number(r.score).toFixed(2)}</span></li>`).join("")}</ul><p class="small">Score: 70% meaning, 30% shared entities.</p>`
      : '<p class="muted">No other document came close.</p>');
  } catch (err) { panel.innerHTML = stateBlock("error", "Could not compare this document", sentence(err.message)); }
});

// ---------- upload and remove (need the server's admin token)
// The token is kept only for this tab, so it is not retyped for every file.
const TOKEN_KEY = "mimir-admin-token";
const savedToken = () => { try { return sessionStorage.getItem(TOKEN_KEY) || ""; } catch { return ""; } };
const saveToken = (t) => { try { sessionStorage.setItem(TOKEN_KEY, t); } catch { /* private mode: ask again next time */ } };

async function refreshAfterChange() {
  showStats(await api("/api/stats").catch(() => null));
  drawn.graph = false;  // redraw the graph view next time it is opened
  if (drawn.docs) await loadDocs();
}

function prepareDialog(dlg, tokenInput) {
  tokenInput.value = savedToken();
  dlg.showModal();
}
$$("[data-close]").forEach((b) => b.addEventListener("click", () => b.closest("dialog").close()));

let picked = [];
function showPicked() {
  $("#upload-list").innerHTML = picked.map((f, i) => `<li data-i="${i}"><span>${esc(f.name)}</span><span class="state-text">${f.size < 1048576 ? `${Math.max(1, Math.round(f.size / 1024))} KB` : `${(f.size / 1048576).toFixed(1)} MB`}</span></li>`).join("");
  $("#upload-submit").disabled = !picked.length;
}
$("#upload-open").addEventListener("click", () => { picked = []; $("#upload-files").value = ""; showPicked(); prepareDialog($("#upload-dialog"), $("#admin-token")); });
$("#upload-files").addEventListener("change", (e) => { picked = [...e.target.files]; showPicked(); });
const dz = $("#dropzone");
dz.addEventListener("dragover", (e) => { e.preventDefault(); dz.classList.add("over"); });
dz.addEventListener("dragleave", () => dz.classList.remove("over"));
dz.addEventListener("drop", (e) => { e.preventDefault(); dz.classList.remove("over"); picked = [...e.dataTransfer.files]; showPicked(); });

$("#upload-form").addEventListener("submit", async (e) => {
  e.preventDefault();  // keep the dialog open to show each file's result
  const token = $("#admin-token").value.trim(), btn = $("#upload-submit");
  if (!token) { $("#admin-token").focus(); return; }
  btn.disabled = true; btn.textContent = "Indexing…";
  let changed = false;
  for (const [i, f] of picked.entries()) {
    const state = $(`#upload-list li[data-i="${i}"] .state-text`);
    state.className = "state-text"; state.textContent = "Indexing…";
    const body = new FormData(); body.append("file", f);
    try {
      const r = await api("/api/ingest", { method: "POST", headers: { "X-Admin-Token": token }, body });
      saveToken(token); changed = true;
      state.className = "state-text ok";
      state.textContent = r.duplicate ? "Already indexed" : `Indexed: ${r.chunks} passages, ${r.relations} relations${r.replaced ? " (replaced old version)" : ""}`;
    } catch (err) {
      state.className = "state-text bad"; state.textContent = err.message;
      if (/token/i.test(err.message)) break;  // a wrong token fails every file the same way
    }
  }
  btn.textContent = "Upload and index"; btn.disabled = false;
  if (changed) refreshAfterChange();
});

let removing = null;
function openDelete(d) {
  if (!d) return;
  removing = d;
  $("#delete-text").textContent = `"${docName(d.title)}" will be removed with its passages, the relations extracted from it, and any entity no other document mentions. This cannot be undone.`;
  $("#delete-error").textContent = "";
  prepareDialog($("#delete-dialog"), $("#admin-token-2"));
}
$("#delete-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const token = $("#admin-token-2").value.trim(), btn = $("#delete-submit");
  if (!token) { $("#admin-token-2").focus(); return; }
  btn.disabled = true; btn.textContent = "Removing…";
  try {
    await api(`/api/documents/${encodeURIComponent(removing.id)}`, { method: "DELETE", headers: { "X-Admin-Token": token } });
    saveToken(token);
    $("#delete-dialog").close();
    $("#similar").innerHTML = '<p class="muted">Pick a document to compare it with the rest of the collection.</p>';
    await refreshAfterChange();
  } catch (err) { $("#delete-error").textContent = err.message; }
  finally { btn.disabled = false; btn.textContent = "Remove document"; }
});

// Shareable questions: /?q=...&mode=hybrid opens the page and asks right away.
const params = new URLSearchParams(location.search);
showView();
if (params.get("q")) {
  $("#q").value = params.get("q");
  if (MODES[params.get("mode")]) $("#mode").value = params.get("mode");
  askQuestion(params.get("q"));
}
