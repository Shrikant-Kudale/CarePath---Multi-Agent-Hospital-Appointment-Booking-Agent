/* CarePath client core: helpers, API, state, router, shell, login. Pages live in agent-ui.js, pages.js, desk.js */
"use strict";
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

/* ---- safe templating: interpolated values are escaped unless produced by html`` ---- */
class Safe { constructor(s) { this.s = s; } toString() { return this.s; } }
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const toH = (v) => (v instanceof Safe ? v.s : Array.isArray(v) ? v.map(toH).join("") : v === false || v == null ? "" : esc(v));
const html = (st, ...vals) => new Safe(st.reduce((o, s, i) => o + s + (i < vals.length ? toH(vals[i]) : ""), ""));
const raw = (s) => new Safe(s);
const ico = (n, c = "") => raw(`<svg class="i ${c}" aria-hidden="true"><use href="#i-${n}"/></svg>`);

/* ---- storage that never throws ---- */
const LS = { get(k, d = null) { try { const v = localStorage.getItem(k); return v === null ? d : v; } catch { return d; } }, set(k, v) { try { localStorage.setItem(k, v); } catch { /* private mode */ } } };
const tok = { get() { try { return sessionStorage.getItem("cp_token") || window.__tok || ""; } catch { return window.__tok || ""; } },
  set(v) { window.__tok = v || ""; try { v ? sessionStorage.setItem("cp_token", v) : sessionStorage.removeItem("cp_token"); } catch { /* ignore */ } } };

/* ---- state ---- */
const S = { boot: null, user: null, page: "", pid: Number(LS.get("cp_pid")) || null, sim: LS.get("cp_sim") === "1", win: 60, anim: LS.get("cp_anim") !== "0",
  thread: [], prior: null, busy: false, renderToken: 0, seen: Number(LS.get("cp_seen")) || 0, filters: {} };
const isAdmin = () => S.user?.role === "admin";

/* ---- API: one stateless call, optional NDJSON streaming ---- */
async function api(path, opt = {}) {
  const [route, query] = path.split("?");
  const url = "/api/index?__r=" + encodeURIComponent(route) + (query ? "&" + query : "");
  const headers = {}; if (opt.body) headers["Content-Type"] = "application/json"; if (tok.get()) headers.Authorization = "Bearer " + tok.get();
  let r;
  try { r = await fetch(url, { method: opt.method || (opt.body ? "POST" : "GET"), headers, body: opt.body ? JSON.stringify(opt.body) : undefined }); }
  catch { const e = new Error("Cannot reach the server. Check your connection."); e.status = 0; throw e; }
  if (opt.stream) return r;
  const t = await r.text(); let d = {}; try { d = JSON.parse(t); } catch { d = { detail: t.slice(0, 160) }; }
  if (!r.ok) { if (r.status === 401 && S.user) { tok.set(""); S.user = null; render(); }
    const e = new Error(typeof d.detail === "string" ? d.detail : "Request failed"); e.status = r.status; throw e; }
  return d;
}
/* stream a request and call onEvent for every JSON line */
async function apiStream(path, body, onEvent) {
  const r = await api(path, { body, stream: true });
  if (!r.ok) { let d = {}; try { d = await r.json(); } catch { /* ignore */ } if (r.status === 401) { tok.set(""); S.user = null; render(); } throw new Error(d.detail || "Request failed"); }
  if (!r.body || !r.body.getReader) { const t = await r.text(); t.split("\n").filter(Boolean).forEach((l) => onEvent(JSON.parse(l))); return; }
  const rd = r.body.getReader(), dec = new TextDecoder(); let buf = "";
  for (;;) { const { value, done } = await rd.read(); if (done) break; buf += dec.decode(value, { stream: true });
    let i; while ((i = buf.indexOf("\n")) >= 0) { const line = buf.slice(0, i).trim(); buf = buf.slice(i + 1); if (line) onEvent(JSON.parse(line)); } }
  if (buf.trim()) onEvent(JSON.parse(buf));
}

/* ---- formatting ---- */
const pad = (n) => String(n).padStart(2, "0");
const fmtTime = (t) => { if (!t) return ""; const [h, m] = t.split(":").map(Number); return `${((h + 11) % 12) + 1}:${pad(m)} ${h >= 12 ? "PM" : "AM"}`; };
const dObj = (d) => new Date(d + "T00:00:00");
const fmtDay = (d, rel = true) => { if (!d) return ""; const t = S.boot?.today; const diff = t ? Math.round((dObj(d) - dObj(t)) / 864e5) : 99;
  if (rel && diff === 0) return "Today"; if (rel && diff === 1) return "Tomorrow";
  return dObj(d).toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" }); };
const fmtLong = (d) => dObj(d).toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long", year: "numeric" });
const initials = (n) => String(n || "?").replace(/^Dr\.?\s+/i, "").split(/\s+/).slice(0, 2).map((w) => w[0]).join("").toUpperCase();
const hue = (s) => { let h = 0; for (const c of String(s)) h = (h * 31 + c.charCodeAt(0)) % 360; return h; };
const tint = (s) => { const h = hue(s); return `background:hsl(${h} 70% 92%);color:hsl(${h} 55% 28%)`; };
const specLabel = (k) => S.boot?.specialties.find((s) => s.key === k)?.label || k;
const avatar = (name, c = "") => html`<div class="avatar ${c}" style="${raw(tint(name))}">${initials(name)}</div>`;
const money = (n) => "₹" + Number(n).toLocaleString("en-IN");
const STATUS = { confirmed: ["Scheduled", "pri"], checked_in: ["Waiting", "warn"], in_consult: ["In consultation", "info"], completed: ["Completed", "ok"], no_show: ["No-show", "bad"], cancelled: ["Cancelled", ""] };
const statusChip = (s) => html`<span class="chip dot ${STATUS[s]?.[1] || ""}">${STATUS[s]?.[0] || s}</span>`;
const hospitalNow = () => new Date().toLocaleTimeString("en-GB", { timeZone: S.boot?.tz || "Asia/Kolkata", hour: "2-digit", minute: "2-digit" });
const hospitalDate = () => new Date().toLocaleDateString("en-GB", { timeZone: S.boot?.tz || "Asia/Kolkata", weekday: "long", day: "numeric", month: "long" });
const greeting = () => { const h = +hospitalNow().slice(0, 2); return h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening"; };
const skeleton = (n = 3) => html`<div class="col">${Array.from({ length: n }, () => html`<div class="skel" style="height:86px"></div>`)}</div>`;
const empty = (icon, title, sub = "") => html`<div class="empty">${ico(icon)}<b>${title}</b><div>${sub}</div></div>`;
const alertBox = (cls, title, text, icon = "alert") => html`<div class="alert ${cls}">${ico(icon)}<div><b>${title}</b>${text}</div></div>`;

/* ---- toast + modal ---- */
function toast(msg, bad = false) {
  const el = document.createElement("div"); el.className = "toast" + (bad ? " bad" : ""); el.innerHTML = String(html`${ico(bad ? "alert" : "check-circle")}<span>${msg}</span>`);
  $("#toast").appendChild(el); setTimeout(() => el.remove(), 3600);
}
function modal(content, wide = false) {
  $("#modal").innerHTML = content ? String(html`<div class="modal-bg" data-act="modal-bg"><div class="modal ${wide ? "wide" : ""}" role="dialog" aria-modal="true">${content}</div></div>`) : "";
  const f = $("#modal input:not([type=checkbox]), #modal textarea"); if (f && content) f.focus();
}
document.addEventListener("keydown", (e) => { if (e.key === "Escape") { modal(""); closePop(); } });

/* ---- actions: click delegation via data-act ---- */
const ACT = {};
document.addEventListener("click", (e) => {
  const el = e.target.closest("[data-act]"); if (!el) { if (!e.target.closest(".popover,[data-act=bell]")) closePop(); return; }
  const name = el.dataset.act;
  if (name === "modal-bg") { if (e.target === el) modal(""); return; }
  if (ACT[name]) { e.preventDefault(); Promise.resolve(ACT[name](el, e)).catch((err) => toast(err.message || "Something went wrong", true)); }
});
document.addEventListener("submit", (e) => { const f = e.target.closest("[data-form]"); if (f && ACT[f.dataset.form]) { e.preventDefault(); Promise.resolve(ACT[f.dataset.form](f, e)).catch((err) => toast(err.message, true)); } });
document.addEventListener("input", (e) => { const el = e.target.closest("[data-in]"); if (el && ACT[el.dataset.in]) ACT[el.dataset.in](el, e); });
document.addEventListener("change", (e) => { const el = e.target.closest("[data-ch]"); if (el && ACT[el.dataset.ch]) ACT[el.dataset.ch](el, e); });

/* ---- navigation ---- */
const NAV = {
  patient: [["home", "Home", "home"], ["book", "Book appointment", "calendar-plus"], ["doctors", "Find a doctor", "steth"], ["symptoms", "Symptom guide", "activity"],
    ["appts", "My appointments", "calendar"], ["profile", "My profile", "user"], ["how", "How it works", "sparkle"]],
  admin: [["desk", "Front desk", "clipboard"], ["book", "Book for patient", "calendar-plus"], ["schedule", "Schedule board", "grid"], ["appts", "Appointments", "calendar"],
    ["patients", "Patients", "users"], ["waitlist", "Waitlist", "hourglass"], ["doctors", "Doctors", "steth"], ["analytics", "Analytics", "chart"],
    ["agents", "Agent activity", "sparkle"], ["settings", "Settings", "sliders"]],
};
const GROUPS = { admin: { desk: "Operations", doctors: "Directory", analytics: "System" }, patient: { home: "Menu", how: "Help" } };
const PAGES = {};   // id -> async (el) => void ; registered by page files
ACT.go = (el) => { location.hash = "#/" + el.dataset.p; $("#side")?.classList.remove("open"); };
window.addEventListener("hashchange", () => render());
const go = (p) => { location.hash = "#/" + p; };

function shell() {
  const u = S.user, nav = NAV[u.role], grp = GROUPS[u.role];
  return html`<div class="app"><aside class="side" id="side"><div class="brand">${ico("logo")}CarePath</div>
    <nav class="nav" aria-label="Main">${nav.map(([id, label, ic]) => html`${grp[id] ? html`<div class="grp">${grp[id]}</div>` : ""}<a data-act="go" data-p="${id}" id="nav-${id}" tabindex="0" role="link">${ico(ic)}<span>${label}</span></a>`)}</nav>
    <div class="me"><div class="me-card">${avatar(u.name, "sm")}<div class="grow"><div class="b sm" style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${u.name}</div><div class="xs muted">${isAdmin() ? "Administrator" : "Patient"}</div></div></div>
      <button class="btn ghost" style="width:100%;justify-content:flex-start" data-act="logout">${ico("logout")}Sign out</button></div></aside>
    <div class="main"><header class="topbar"><button class="btn icon ghost menu-btn" data-act="menu" aria-label="Menu">${ico("menu")}</button><h2 id="title"></h2>
      <div class="right row" style="position:relative"><div class="clock"><b id="clock">${hospitalNow()}</b><span class="xs muted">${hospitalDate()}</span></div>
      <button class="btn icon ghost" data-act="bell" aria-label="Notifications" style="position:relative">${ico("bell")}<span class="dotbadge hide" id="bell-dot"></span></button><div id="pop"></div></div></header>
      <main class="content" id="page"></main></div></div>`;
}
ACT.menu = () => $("#side").classList.toggle("open");
ACT.logout = () => { tok.set(""); S.user = null; S.thread = []; S.prior = null; S.boot = null; location.hash = ""; render(); };
function closePop() { const p = $("#pop"); if (p) p.innerHTML = ""; }
ACT.bell = async () => {
  const p = $("#pop"); if (p.innerHTML) return closePop();
  p.innerHTML = String(html`<div class="popover"><div class="it muted">Loading…</div></div>`);
  const rows = await api("/notifications");
  p.innerHTML = String(html`<div class="popover"><div class="it b">Messages sent ${isAdmin() ? "to patients" : "to you"}</div>${rows.length ? rows.slice(0, 8).map((n) => html`<div class="it"><div class="row between"><span class="chip ${n.kind === "confirmation" ? "ok" : n.kind === "waitlist" ? "warn" : "info"}">${n.channel}${isAdmin() ? html` · ${n.to}` : ""}</span><span class="xs muted">${n.at.slice(11, 16)}</span></div><div class="sm mt-s">${n.message}</div></div>`) : html`<div class="it muted">No messages yet.</div>`}</div>`);
  if (rows[0]) { S.seen = rows[0].id; LS.set("cp_seen", S.seen); $("#bell-dot")?.classList.add("hide"); }
};
async function refreshBell() { try { const rows = await api("/notifications"); $("#bell-dot")?.classList.toggle("hide", !(rows[0] && rows[0].id > S.seen)); } catch { /* ignore */ } }

/* ---- render ---- */
async function render() {
  const root = $("#root");
  if (!S.user) { root.innerHTML = String(loginView()); return; }
  if (!$("#page")) root.innerHTML = String(shell());
  const def = NAV[S.user.role][0][0]; let id = (location.hash.match(/^#\/([a-z]+)/) || [])[1];
  if (!id || !NAV[S.user.role].some((n) => n[0] === id)) id = def;
  S.page = id; const label = NAV[S.user.role].find((n) => n[0] === id)[1];
  $$(".nav a").forEach((a) => a.classList.toggle("on", a.id === "nav-" + id)); $("#title").textContent = label; document.title = label + " · CarePath";
  const tokn = ++S.renderToken, el = $("#page"); el.innerHTML = String(skeleton(3));
  try { await PAGES[id](el, tokn); } catch (e) { if (tokn === S.renderToken) el.innerHTML = String(alertBox("bad", "Could not load this page", e.message)); }
  window.scrollTo(0, 0);
}
const stale = (t) => t !== S.renderToken;       // pages call this after every await
setInterval(() => { const c = $("#clock"); if (c) c.textContent = hospitalNow(); }, 20000);

/* ---- login ---- */
function loginView() {
  const tile = (attrs, name, role, sub) => html`<button class="profile-tile" ${raw(attrs)}>${avatar(name)}<div><div class="b">${name}</div><div class="sm muted">${role} · ${sub}</div></div>${ico("arrow-right")}</button>`;
  return html`<div class="login"><section class="login-art"><div><div class="brand">${ico("logo")}CarePath</div><h1>See the right doctor, without the wait.</h1>
    <p>Describe what you need in your own words. A team of AI agents finds the specialist, checks every calendar and books the best slot.</p></div>
    <div class="facts"><span class="chip">30 specialists</span><span class="chip">15 specialties</span><span class="chip">Live availability</span><span class="chip">Symptom-aware routing</span></div></section>
    <section class="login-pane"><div class="login-card"><h2>Welcome to CarePath</h2><p class="muted mb">Choose a profile to continue. No password needed for this demo.</p>
    <div id="autherr"></div>
    ${tile('data-act="signin" data-role="patient" data-pid="1"', "Anita Sharma", "Patient", "returning, prefers Dr. Mehta")}
    ${tile('data-act="signin" data-role="patient" data-pid="2"', "Ravi Kumar", "Patient", "new to the hospital app")}
    ${tile('data-act="signin" data-role="admin"', "Front desk", "Administrator", "queue, schedule, patients")}
    <div class="divider">or register as a new patient</div>
    <form data-form="newuser"><div class="row"><div class="field grow" style="margin:0"><label class="f" for="rn">Full name</label><input id="rn" placeholder="e.g. Priya Sharma" required minlength="2" autocomplete="name"></div>
    <div class="field grow" style="margin:0"><label class="f" for="rp">Phone (optional)</label><input id="rp" inputmode="numeric" placeholder="10 digits" autocomplete="tel"></div></div>
    <button class="btn primary lg mt" style="width:100%">Continue ${ico("arrow-right")}</button></form></div></section></div>`;
}
async function signIn(payload) {
  $$(".login button").forEach((b) => (b.disabled = true));
  try { const r = await api("/auth/login", { body: payload }); tok.set(r.token); await boot(); }
  catch (e) { $$(".login button").forEach((b) => (b.disabled = false)); $("#autherr").innerHTML = String(alertBox("bad", "Could not sign in", e.message)); }
}
ACT.signin = (el) => signIn({ role: el.dataset.role, patient_id: el.dataset.pid ? +el.dataset.pid : null });
ACT.newuser = (f) => signIn({ role: "patient", name: $("#rn").value, phone: $("#rp").value });

async function boot() {
  if (!tok.get()) { S.user = null; return render(); }
  try { S.boot = await api("/bootstrap"); S.user = S.boot.user;
    if (isAdmin() && !S.boot.patients.some((p) => p.id === S.pid)) S.pid = S.boot.patients[0]?.id; }
  catch (e) { S.user = null; tok.set(""); }
  await render(); if (S.user) refreshBell();
}
