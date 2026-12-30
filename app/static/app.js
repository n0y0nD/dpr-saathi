const $ = (id) => document.getElementById(id);
const LEVELS = ["Critical", "Major", "Minor", "Advisory"];
let data = { findings: [], documents: [] };
let current = null;
let level = "";

// All text comes from uploaded documents, so it is only ever added as text nodes.
function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else if (k in node && k !== "list") node[k] = v;
    else node.setAttribute(k, v);
  }
  node.append(...children.filter((c) => c !== null && c !== undefined));
  return node;
}

const docLabel = (name) => (data.documents.find((d) => d.name === name) || {}).label || name;

function notice(text, error = false) {
  $("notice").hidden = !text;
  $("notice").textContent = text;
  $("notice").classList.toggle("error", error);
}

// A random id that keeps this visitor's review apart from others on the public demo. Not personal data.
const sid = (() => {
  const make = () => [...crypto.getRandomValues(new Uint8Array(18))].map((b) => b.toString(16).padStart(2, "0")).join("");
  try { return localStorage.dprSid || (localStorage.dprSid = make()); } catch { return make(); }
})();
const api = (url) => url + (url.includes("?") ? "&" : "?") + "s=" + sid;

async function call(url, options) {
  const r = await fetch(api(url), options);
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || "The request failed.");
  return r.json();
}

const reviewed = () => data.findings.filter((f) => !f.status.startsWith("Pending")).length;
const drawProgress = () => { $("progress").textContent = `${reviewed()} of ${data.findings.length} reviewed`; };
const narrow = () => innerWidth <= 900;

async function refresh() {
  const was = data.running;
  data = await call("/api/state");
  for (const id of ["upload", "again", "drop", "sample"]) $(id).disabled = data.running;
  $("sample").hidden = !data.sample;
  $("export").href = api("/api/export.xlsx");
  if (data.public) for (const p of document.querySelectorAll(".public")) p.hidden = false;
  $("open").hidden = !data.findings.length;
  if (data.running) {
    $("step").textContent = data.step;
    notice("");
    setTimeout(refresh, 900);
  } else if (data.error) notice(data.error, true);
  else notice("");
  if (was && !data.running && !data.error) history.pushState(null, "", "#results");
  // fade from the home page into the results instead of jumping
  if (was && !data.running && document.startViewTransition) document.startViewTransition(route);
  else route();
}

let checking = false;

// Two pages in one: the home page, and #results once a review is done.
function route() {
  const results = location.hash === "#results" && data.findings.length > 0;
  const before = $("results").hidden;
  $("busy").hidden = !data.running;
  $("intro").hidden = data.running;
  $("results").hidden = data.running || !results;
  $("home").hidden = !$("results").hidden;
  if (!$("results").hidden) {
    if (!data.findings.some((f) => f.id === current)) current = data.findings[0].id;
    if (data.missing.length) notice(`Not supplied: ${data.missing.join(", ")}. Checks that need these documents were skipped.`);
    if (before) { $("results").dataset.view = "list"; scrollTo(0, 0); }
    draw();
    $("film").pause();
  } else {
    if (!before || (data.running && !checking)) scrollTo(0, 0);
    if (!matchMedia("(prefers-reduced-motion: reduce)").matches) $("film").play().catch(() => {});
    const target = !data.running && /^#(checks|documents)$/.test(location.hash) && document.querySelector(location.hash);
    if (target) target.scrollIntoView();
  }
  checking = data.running;
}
addEventListener("hashchange", () => { if (!data.error) notice(""); route(); });

function visible() {
  const q = $("search").value.trim().toLowerCase();
  const s = $("status").value;
  return data.findings.filter((f) => (!level || f.severity === level) && (!s || f.status.startsWith(s))
    && (!q || `${f.id} ${f.title} ${f.detail} ${f.evidence.map((e) => docLabel(e.doc)).join(" ")}`.toLowerCase().includes(q)));
}

function draw() {
  drawProgress();
  drawList();
  drawDetail();
}

function drawList() {
  $("levels").replaceChildren(...["", ...LEVELS].map((l) => el("button", {
    type: "button", "aria-pressed": String(level === l),
    onclick: () => { level = l; drawList(); $("items").scrollTop = 0; },
  }, el("b", {}, String(l ? data.findings.filter((f) => f.severity === l).length : data.findings.length)), l || "All")));
  const keep = $("items").scrollTop;
  const shown = visible();
  $("items").replaceChildren(...shown.map((f) => el("button", {
    type: "button", "aria-current": String(f.id === current), onclick: () => select(f.id),
  }, el("i", { className: `dot ${f.severity}`, title: f.severity }), f.title, el("span", {}, [...new Set(f.evidence.map((e) => docLabel(e.doc)))].join(", ")
    + (f.status.startsWith("Pending") ? "" : `. ${f.status.split(" ")[0]}`)))));
  if (!shown.length) $("items").append(el("p", { className: "none" }, "No observation matches these filters."));
  $("items").scrollTop = keep;
}

function select(id) {
  current = id;
  $("results").dataset.view = "detail";
  draw();
  const item = document.querySelector("#items [aria-current=true]");
  if (item && !narrow()) {
    const box = $("items").getBoundingClientRect(), r = item.getBoundingClientRect();
    if (r.top < box.top || r.bottom > box.bottom) $("items").scrollTop += r.top - box.top - box.height / 3;
  }
  scrollTo(0, 0);
}

// The value each document gives goes next to its page, when every value belongs to one of the pages shown.
function valuesByDocument(f) {
  const left = new Map(f.compare || []);
  if (left.size < 2 || left.size !== f.compare.length) return null;
  const values = f.evidence.map((e) => { const l = docLabel(e.doc), v = left.get(l); left.delete(l); return v; });
  return left.size ? null : values;
}

function evidence(f, e, i, value) {
  const url = `/api/evidence/${f.id}/${i}`;
  const box = el("div");
  const fig = el("figure", {}, el("figcaption", {}, el("b", {}, docLabel(e.doc)), value ? el("strong", {}, value) : null,
    el("span", {}, e.where, e.page ? ". " : "", e.page ? el("a", { href: api(`${url}.png?full=1`), target: "_blank", rel: "noopener" }, "Open full page") : "")), box);
  if (e.page) box.append(el("img", { src: api(`${url}.png`), alt: `${e.where}: ${e.value}`, loading: "lazy" }));
  else {
    box.className = "cells";
    box.append(el("p", { className: "quiet" }, "Opening the sheet"));
    call(`${url}.json`).then((c) => {
      box.replaceChildren(el("table", {}, el("tr", {}, el("th"), ...c.cols.map((l) => el("th", {}, l))),
        ...c.rows.map((r) => el("tr", { className: r.n === c.target[0] ? "hit" : "" }, el("th", {}, String(r.n)),
          ...r.cells.map((v, k) => el("td", { className: r.n === c.target[0] && c.cols[k] === c.target[1] ? "hit" : "" }, v))))));
      const td = box.querySelector("td.hit");
      if (td) box.scrollLeft = td.offsetLeft + td.offsetWidth / 2 - box.clientWidth / 2;     // bring the source cell into view
    }).catch((err) => box.replaceChildren(el("p", {}, err.message)));
  }
  return fig;
}

function drawDetail() {
  const f = data.findings.find((x) => x.id === current);
  const order = visible();
  const at = order.findIndex((x) => x.id === current);
  const go = (text, n) => el("button", { type: "button", disabled: !order[at + n] || at < 0, onclick: () => select(order[at + n].id) }, text);
  const remark = el("textarea", { value: f.remark, placeholder: "Remark (optional)" });
  remark.setAttribute("aria-label", "Officer remark");
  const decide = async (status) => {
    try {
      Object.assign(f, await call(`/api/findings/${f.id}`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ status, remark: remark.value }),
      }));
      drawProgress();
      drawList();
      choices.replaceWith(choices = buttons());
    } catch (err) { notice(err.message, true); }
  };
  const choice = (text, status, kind) => el("button", {
    type: "button", className: f.status === status ? "on" : f.status.startsWith("Pending") ? kind : "", onclick: () => decide(status),
  }, f.status === status ? `${text}ed` : text);
  const buttons = () => el("div", { className: "bar" }, choice("Accept", "Accepted by officer", "accept"), choice("Reject", "Rejected by officer", ""),
    f.status.startsWith("Pending") ? null : el("button", { type: "button", onclick: () => decide("Pending officer review") }, "Undo"));
  let choices = buttons();

  const draftText = el("p", {}, f.ai_note || "A small AI model on this computer can write this observation as a query. If it adds a number that is not in the evidence, the draft is discarded.");
  const draftButton = el("button", { type: "button", disabled: data.ai !== "ready" }, f.ai_note ? "Write again" : "Draft query");
  draftButton.onclick = async () => {
    draftButton.disabled = true;
    draftButton.textContent = "Writing...";
    try {
      const r = await call(`/api/findings/${f.id}/draft`, { method: "POST" });
      if (r.ok) f.ai_note = r.text;
      draftText.textContent = r.ok ? r.text : r.reason;
    } catch (err) { draftText.textContent = err.message; }
    draftButton.disabled = false;
    draftButton.textContent = "Write again";
  };

  const values = valuesByDocument(f);
  $("detail").replaceChildren(...[
    el("div", { className: "bar" }, el("i", { className: `dot ${f.severity}` }), el("span", {}, f.severity), el("span", { className: "quiet" }, f.id)),
    el("h2", {}, f.title),
    !values && f.compare && f.compare.length > 1 ? el("div", { className: "versus" }, ...f.compare.map(([source, value]) => el("div", {}, el("span", {}, source), el("strong", {}, value)))) : null,
    el("div", { className: `evidence${f.evidence.length === 1 ? " one" : ""}` }, ...f.evidence.map((e, i) => evidence(f, e, i, values && values[i]))),
    el("div", { className: "facts" },
      el("div", {}, el("h3", {}, "What is wrong"), el("p", {}, f.detail)),
      el("div", {}, el("h3", {}, "What to do"), el("p", {}, f.action)),
      el("div", {}, el("h3", {}, "Requirement relied on"), el("p", {}, f.reference))),
    el("div", { className: "draft" }, el("h3", {}, "Query to consultant"), draftText,
      data.ai === "off" ? el("span", { className: "quiet" }, "The AI model is not installed. All checks work without it.") : draftButton),
    el("div", { className: "decision" }, remark, choices, go("Previous", -1), go("Next", 1),
      el("span", { className: "quiet" }, "Found by software. Final only after an officer accepts it.")),
  ].filter(Boolean));
}

async function send(files) {
  const body = new FormData();
  for (const f of files) body.append("files", f);
  notice("Uploading documents");
  try { await call("/api/review/upload", { method: "POST", body }); await refresh(); } catch (err) { notice(err.message, true); }
}
$("upload").onclick = $("again").onclick = $("drop").onclick = () => $("files").click();
$("files").onchange = () => { const files = [...$("files").files]; $("files").value = ""; if (files.length) send(files); };
addEventListener("dragover", (e) => { e.preventDefault(); $("drop").classList.add("over"); });
addEventListener("dragleave", (e) => { if (!e.relatedTarget) $("drop").classList.remove("over"); });
addEventListener("drop", (e) => { e.preventDefault(); $("drop").classList.remove("over"); if (!data.running && e.dataTransfer.files.length) send(e.dataTransfer.files); });
$("sample").onclick = async () => {
  try { await call("/api/review/sample", { method: "POST" }); await refresh(); } catch (err) { notice(err.message, true); }
};
$("search").oninput = $("status").onchange = () => drawList();
$("back").onclick = () => { $("results").dataset.view = "list"; document.querySelector("#items [aria-current=true]")?.scrollIntoView({ block: "center" }); };

// The 3D road loads only when the visitor comes near it. Without WebGL the three buttons still explain the checks.
new IntersectionObserver(async ([e], seen) => {
  if (!e.isIntersecting) return;
  seen.disconnect();
  try { (await import("./road.js")).start($("stage"), [...document.querySelectorAll("[data-view]:is(button)")]); } catch (err) { console.warn(err); }
}, { rootMargin: "600px" }).observe($("stage"));

refresh().catch((err) => { $("home").hidden = false; notice(err.message, true); });
