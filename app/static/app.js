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

const metres = (text) => { const m = /\b(\d{2,3})\+(\d{3})\b/.exec(text); return m ? +m[1] * 1000 + +m[2] : null; };
const label = (m) => `${Math.floor(m / 1000)}+${String(m % 1000).padStart(3, "0")}`;
const docLabel = (name) => (data.documents.find((d) => d.name === name) || {}).label || name;

function notice(text, error = false) {
  $("notice").hidden = !text;
  $("notice").textContent = text;
  $("notice").classList.toggle("error", error);
}

async function call(url, options) {
  const r = await fetch(url, options);
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || "The request failed.");
  return r.json();
}

async function refresh() {
  data = await call("/api/state");
  $("sample").hidden = !data.sample;
  $("upload").disabled = $("sample").disabled = data.running;
  if (data.running) {
    notice(`Checking documents: ${data.step}`);
    setTimeout(refresh, 900);
  } else if (data.error) notice(data.error, true);
  else notice(data.missing.length ? `Not supplied: ${data.missing.join(", ")}. Checks that need these documents were skipped.` : "");
  const has = data.findings.length > 0 && !data.running;
  $("work").hidden = !has;
  $("export").hidden = !has;
  $("empty").hidden = has || data.running;
  if (has) {
    if (!data.findings.some((f) => f.id === current)) current = data.findings[0].id;
    draw();
  }
}

function visible() {
  const q = $("search").value.trim().toLowerCase();
  const s = $("status").value;
  return data.findings.filter((f) => (!level || f.severity === level) && (!s || f.status.startsWith(s))
    && (!q || `${f.id} ${f.title} ${f.detail} ${f.evidence.map((e) => e.doc).join(" ")}`.toLowerCase().includes(q)));
}

function draw() {
  drawList();
  drawRoad();
  drawDetail();
}

function drawList() {
  $("levels").replaceChildren(...["", ...LEVELS].map((l) => el("button", {
    type: "button", "aria-pressed": String(level === l),
    onclick: () => { level = l; drawList(); drawRoad(); },
  }, `${l || "All"} ${l ? data.findings.filter((f) => f.severity === l).length : data.findings.length}`)));
  const rows = visible().map((f) => el("li", {}, el("button", {
    type: "button", "aria-current": String(f.id === current), onclick: () => select(f.id),
  }, el("span", { className: "meta" }, el("span", { className: `sev ${f.severity}` }, f.severity),
    el("span", {}, f.status.startsWith("Pending") ? f.id : `${f.id}, ${f.status.split(" ")[0].toLowerCase()}`)), el("span", {}, f.title))));
  $("items").replaceChildren(...(rows.length ? rows : [el("li", { className: "none" }, "No observation matches these filters.")]));
}

function drawRoad() {
  const placed = visible().map((f) => ({ f, at: metres(f.title) })).filter((x) => x.at);
  const all = data.findings.map((f) => metres(f.title)).filter(Boolean).sort((a, b) => a - b);
  document.querySelector(".road").hidden = all.length < 2;
  if (all.length < 2) return;
  // ignore stray chainages far outside the project (they are findings themselves)
  const mid = all[Math.floor(all.length / 2)];
  const near = all.filter((m) => Math.abs(m - mid) < 80000);
  const lo = Math.floor(near[0] / 1000) * 1000, hi = Math.ceil(near[near.length - 1] / 1000) * 1000;
  $("road-from").textContent = `Km ${label(lo)}`;
  $("road-to").textContent = `Km ${label(hi)}`;
  const inside = placed.filter((x) => x.at >= lo && x.at <= hi);
  $("road-note").textContent = `${inside.length} observations have a location on the road`;
  $("road").replaceChildren(...inside.map(({ f, at }) => {
    const b = el("button", { type: "button", title: `${f.severity}: ${f.title}`, className: f.severity + (f.id === current ? " on" : ""), onclick: () => select(f.id) });
    b.setAttribute("aria-label", `${f.severity}: ${f.title}`);
    b.style.left = `${1 + 98 * (at - lo) / (hi - lo)}%`;
    return b;
  }));
}

function select(id) {
  current = id;
  draw();
  document.querySelector("#items [aria-current=true]")?.scrollIntoView({ block: "nearest" });
}

function evidence(f, e, i) {
  const url = `/api/evidence/${f.id}/${i}`;
  const box = el("div");
  const fig = el("figure", {}, el("figcaption", {},
    el("span", {}, el("b", {}, docLabel(e.doc)), el("span", { className: "small" }, e.where)),
    e.page ? el("a", { href: `${url}.png?full=1`, target: "_blank", rel: "noopener" }, "Open full page") : null), box);
  if (e.page) box.append(el("img", { src: `${url}.png`, alt: `${e.where}: ${e.value}`, loading: "lazy" }));
  else {
    box.className = "cells";
    call(`${url}.json`).then((c) => {
      box.append(el("table", {}, el("tr", {}, el("th"), ...c.cols.map((l) => el("th", {}, l))),
        ...c.rows.map((r) => el("tr", { className: r.n === c.target[0] ? "hit" : "" }, el("th", {}, String(r.n)),
          ...r.cells.map((v, k) => el("td", { className: r.n === c.target[0] && c.cols[k] === c.target[1] ? "hit" : "" }, v))))));
    }).catch((err) => box.append(el("p", {}, err.message)));
  }
  return fig;
}

function drawDetail() {
  const f = data.findings.find((x) => x.id === current);
  const remark = el("textarea", { value: f.remark, placeholder: "Remark (optional)" });
  remark.setAttribute("aria-label", "Officer remark");
  const decide = async (status) => {
    try {
      Object.assign(f, await call(`/api/findings/${f.id}`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ status, remark: remark.value }),
      }));
      draw();
    } catch (err) { notice(err.message, true); }
  };
  const choice = (text, status) => el("button", { type: "button", className: f.status === status ? "on" : "", onclick: () => decide(status) }, text);

  const draftText = el("p", {}, f.ai_note || "The local AI model can word this observation as a query to the consultant. It cannot add facts: a draft with any number that is not in the evidence is rejected.");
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

  $("detail").replaceChildren(
    el("div", {}, el("span", { className: `sev ${f.severity}` }, f.severity), el("span", { className: "small" }, `  ${f.id}`), el("h2", {}, f.title)),
    el("p", {}, f.detail),
    el("div", {}, el("h3", {}, "Suggested action"), el("p", {}, f.action)),
    el("div", {}, el("h3", {}, "Requirement relied on"), el("p", {}, f.reference)),
    el("div", { className: "evidence" }, el("h3", {}, "Evidence"), ...f.evidence.map((e, i) => evidence(f, e, i))),
    el("div", { className: "draft" }, el("h3", {}, "Query to consultant"), draftText,
      data.ai === "off" ? el("span", { className: "small" }, "Local AI model is not installed. All checks work without it.") : draftButton),
    el("div", { className: "decision" }, el("h3", {}, "Officer decision"), remark,
      el("div", {}, choice("Accept", "Accepted by officer"), choice("Reject", "Rejected by officer"), choice("Keep pending", "Pending officer review")),
      el("p", { className: "small" }, "This observation was generated by software. It is final only after an officer accepts it.")),
  );
}

$("upload").onclick = () => $("files").click();
$("files").onchange = async () => {
  const body = new FormData();
  for (const f of $("files").files) body.append("files", f);
  $("files").value = "";
  notice("Uploading documents");
  try { await call("/api/review/upload", { method: "POST", body }); await refresh(); } catch (err) { notice(err.message, true); }
};
$("sample").onclick = async () => {
  try { await call("/api/review/sample", { method: "POST" }); await refresh(); } catch (err) { notice(err.message, true); }
};
$("search").oninput = $("status").onchange = () => { drawList(); drawRoad(); };
refresh().catch((err) => notice(err.message, true));
