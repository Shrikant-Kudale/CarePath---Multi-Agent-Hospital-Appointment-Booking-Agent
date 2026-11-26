/* Hospital AI – vanilla JS client (same layout/theme as the Streamlit app). */
const $ = (s) => document.querySelector(s);
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const S = { me: null, patients: [], nav: null, pid: null, chat: null, sim: false, win: 60, busy: false, banner: null, tab: 0, apptFilter: "All Statuses", patFilter: "All Statuses", cache: {} };

async function api(path, method = "GET", body) {
  let r;
  try { r = await fetch("/api" + path, { method, headers: body ? { "Content-Type": "application/json" } : {}, body: body ? JSON.stringify(body) : undefined, credentials: "same-origin" }); }
  catch (e) { const err = new Error("Cannot reach the server. Check your connection and try again."); err.status = 0; throw err; }
  const t = await r.text(); let d = {}, json = true; try { d = JSON.parse(t); } catch { d = { detail: t }; json = false; }
  if (!r.ok) {
    if (r.status === 401 && S.me) { S.me = null; render(); }
    let msg = typeof d.detail === "string" ? d.detail : (Array.isArray(d.detail) ? d.detail.map((x) => x.msg).join("; ") : "Request failed");
    if (!json) msg = `Server error (${r.status}). ${String(t).replace(/<[^>]*>/g, " ").replace(/\s+/g, " ").trim().slice(0, 200)} - open /api/health to diagnose.`;
    const err = new Error(msg); err.status = r.status; throw err;
  }
  return d;
}
const fmtDate = (d) => { try { return new Date(d + "T00:00:00").toLocaleDateString("en-GB", { weekday: "short", day: "2-digit", month: "short", year: "numeric" }); } catch { return d || ""; } };
const fmtTime = (t) => { try { const [h, m] = t.split(":").map(Number); return `${((h + 11) % 12) + 1}:${String(m).padStart(2, "0")} ${h >= 12 ? "PM" : "AM"}`; } catch { return t || ""; } };
const isAdmin = () => S.me?.user.role === "admin";
const pill = (txt, cls) => `<span class="pastel-badge ${cls}">${esc(txt)}</span>`;
const card = (inner) => `<div class="taskwise-card">${inner}</div>`;
const spinner = (t) => `<span class="spin"></span>${esc(t)}`;

const PAGES = { patient: [["📅", "Book Appointment"], ["📊", "Dashboard"], ["🩺", "My Appointments"], ["👤", "My Profile"]],
  admin: [["📊", "System Overview"], ["👥", "Patient Directory"], ["📅", "All Appointments"], ["🤖", "Agent Activity"], ["⚙️", "Settings"], ["📅", "Book for Patient"]] };

async function boot() {
  S.bootErr = null;
  try { S.me = await api("/me"); S.patients = S.me.patients || []; S.pid = S.me.user.patient_id || S.patients[0]?.id || 1; S.nav = PAGES[S.me.user.role][0][1]; }
  catch (e) { S.me = null; if (e.status !== 401) S.bootErr = e.message; }  // 401 just means "not signed in yet"
  render();
  if (!S.me && S.bootErr && $("#autherr")) authErr(S.bootErr);
  return !!S.me;
}
// Called right after a successful login/registration: if /me still fails, tell the user why instead of silently showing the login page again.
async function afterAuth() {
  const ok = await boot();
  if (!ok && !S.bootErr) authErr("Signed in, but your browser did not keep the session cookie. Allow cookies for this site (or disable strict tracking protection) and try again.");
}
function modal(html) { $("#modal").innerHTML = html ? `<div class="modal-bg" onclick="if(event.target===this)modal('')"><div class="modal">${html}</div></div>` : ""; }
window.modal = modal;

// ---------------------------------------------------------------- login
function loginView() {
  return `<div class="login"><div class="left" style="background-image:url(/assets/hospital_building.jpg)">
    <div style="position:absolute;bottom:16px;left:16px;right:16px;background:rgba(255,255,255,.94);border-radius:14px;padding:14px 16px">
      <div class="between"><div><div style="font-weight:700">Hospital AI Assistant</div><div class="secondary-text">Automated Scheduling • Multi-Agent Negotiation</div></div>
      <span style="background:#E8F5E9;color:#2E7D32;font-size:11px;font-weight:700;padding:4px 10px;border-radius:10px">● 24/7 ONLINE</span></div>
      <div class="row" style="margin-top:10px;gap:8px"><span class="pastel-badge badge-blue">🩺 9 Specialist Doctors</span><span class="pastel-badge badge-blue">⚡ Multi-Agent CNP Booking</span><span class="pastel-badge badge-blue">🔒 RBAC Secured</span></div></div></div>
    <div class="right"><div class="card"><div style="text-align:center"><div style="font-size:44px">🩺</div><h1 style="font-size:24px;margin:4px 0">Hospital AI Assistant</h1>
    <p class="secondary-text">Sign in to access your appointments and clinical assistant.</p></div>
    <div id="autherr"></div>
    <div class="tabs"><button class="on" id="t1" onclick="authTab(1)">🔑 Sign In</button><button id="t2" onclick="authTab(2)">📝 Create Patient Account</button></div>
    <form id="f1" onsubmit="doLogin(event)"><label>Email</label><input id="le" type="email" required><label>Password</label><input id="lp" type="password" required><div style="height:12px"></div><button class="btn primary">Sign In ➔</button></form>
    <form id="f2" style="display:none" onsubmit="doReg(event)"><label>Full name</label><input id="rn" required><label>Email</label><input id="re" type="email" required><label>Phone (optional)</label><input id="rph"><label>Password</label><input id="rp" type="password" required><div style="height:12px"></div><button class="btn primary">Register &amp; Sign In ➔</button></form>
    <div class="taskwise-card" style="margin-top:14px;padding:12px"><div style="font-size:11px;font-weight:700;color:#1976D2;text-transform:uppercase;margin-bottom:8px">⚡ Quick Demo Access (1-Click Sign In)</div>
    <div class="row" style="gap:8px"><button class="btn" onclick="demo('anita@hospital.org','Patient123!')">Anita (#1)<br><small>Patient</small></button><button class="btn" onclick="demo('ravi@hospital.org','Patient123!')">Ravi (#2)<br><small>Patient</small></button><button class="btn" onclick="demo('admin@hospital.org','Admin123!')">Administrator<br><small>Full Access</small></button></div></div></div></div></div>`;
}
window.authTab = (n) => { $("#f1").style.display = n === 1 ? "" : "none"; $("#f2").style.display = n === 2 ? "" : "none"; $("#t1").className = n === 1 ? "on" : ""; $("#t2").className = n === 2 ? "on" : ""; };
const authErr = (m) => ($("#autherr").innerHTML = `<div class="alert err">${esc(m)}</div>`);
window.doLogin = async (e) => { e.preventDefault(); try { await api("/auth/login", "POST", { email: $("#le").value, password: $("#lp").value }); await afterAuth(); } catch (x) { authErr(x.message); } };
window.demo = async (email, password) => { try { await api("/auth/login", "POST", { email, password }); await afterAuth(); } catch (x) { authErr(x.message); } };
window.doReg = async (e) => { e.preventDefault(); try { await api("/auth/register", "POST", { name: $("#rn").value, email: $("#re").value, phone: $("#rph").value, password: $("#rp").value }); await afterAuth(); } catch (x) { authErr(x.message); } };

// ---------------------------------------------------------------- shell
function shell(body) {
  const u = S.me.user, pages = PAGES[u.role];
  const sel = isAdmin() ? `<p style="font-size:11px;font-weight:700;text-transform:uppercase;color:#6B7280;margin:0 0 6px">Selected Patient</p>
    <select onchange="S.pid=+this.value;S.chat=null;render()">${S.patients.map((p) => `<option value="${p.id}" ${p.id === S.pid ? "selected" : ""}>${esc(p.name)} (#${p.id})${p.status === "deactivated" ? " [Deactivated]" : ""}</option>`).join("")}</select>
    <button class="btn sm" style="margin-top:8px;width:100%" onclick="addPatientDialog()">➕ Add New Patient</button>
    <hr><p style="font-size:11px;font-weight:700;text-transform:uppercase;color:#6B7280;margin:0 0 6px">Simulation</p>
    <label style="display:flex;gap:8px;align-items:center;margin:0"><input type="checkbox" style="width:auto" ${S.sim ? "checked" : ""} onchange="S.sim=this.checked"> Simulate slot conflict</label>
    <label>Memory window (min): <b id="wv">${S.win}</b></label><input type="range" min="0" max="180" step="15" value="${S.win}" oninput="S.win=+this.value;$('#wv').textContent=this.value">` : "";
  return `<div class="app"><aside class="side"><div class="brand-box"><div class="brand-icon">🩺</div><div><div class="brand-title">Hospital AI</div><div class="brand-sub">Intelligent Appointment Assistant</div></div></div>
    <div style="background:#FAF7F0;border:1px solid #E5DDD3;border-radius:10px;padding:10px 12px;margin:14px 0"><div class="between"><b style="font-size:13px">${esc(u.name)}</b>${pill(isAdmin() ? "Administrator" : "Verified Patient", isAdmin() ? "badge-beige" : "badge-blue")}</div><div class="secondary-text" style="font-size:11px">${esc(u.email)}</div></div>
    <nav class="nav">${pages.map(([i, n]) => `<a class="${S.nav === n ? "on" : ""}" onclick="go('${n}')">${i} ${n}</a>`).join("")}</nav><hr>${sel}${isAdmin() ? "<hr>" : ""}
    <button class="btn" onclick="logout()">🚪 Sign Out</button></aside>
    <main class="main"><div class="hero-clean"><h1 class="hero-clean-title">Your healthcare, made simpler.</h1><p class="hero-clean-sub">An intelligent assistant for effortless appointment scheduling.</p></div>
    ${S.banner ? `<div class="alert ${S.banner.err ? "err" : "ok"}">${esc(S.banner.msg)}</div>` : ""}${body}</main></div>`;
}
window.go = (n) => { S.nav = n; S.banner = null; S.tab = 0; render(); };
window.logout = async () => { await api("/auth/logout", "POST").catch(() => {}); S.me = null; S.chat = null; render(); };
const setBanner = (msg, err) => { S.banner = { msg, err }; };

async function render() {
  const root = $("#root");
  if (!S.me) { root.innerHTML = loginView(); return; }
  const p = S.nav; let body = "";
  try {
    if (p === "Book Appointment" || p === "Book for Patient") body = await bookPage();
    else if (p === "Dashboard" || p === "System Overview") body = await overviewPage();
    else if (p === "My Appointments") body = await apptsPage(false);
    else if (p === "All Appointments") body = await apptsPage(true);
    else if (p === "My Profile") body = await profilePage();
    else if (p === "Patient Directory") body = await directoryPage();
    else if (p === "Agent Activity") body = await activityPage();
    else if (p === "Settings") body = await settingsPage();
  } catch (e) { body = `<div class="alert err">${esc(e.message)}</div>`; }
  root.innerHTML = shell(body);
  const cb = $(".chatbox"); if (cb) cb.scrollTop = cb.scrollHeight;
  S.banner = null;
}

// ---------------------------------------------------------------- book
async function bookPage() {
  const ctx = await api(`/patients/${S.pid}/context`);
  if (!S.chat) S.chat = await api(`/chat?patient_id=${S.pid}`);
  const deact = ctx.status === "deactivated", c = S.chat;
  const bubbles = c.chat.map(([r, t]) => `<div class="chat-row-${r === "user" ? "user" : "agent"}"><div class="chat-bubble-${r === "user" ? "user" : "agent"}">${esc(t).replace(/\n/g, "<br>")}</div></div>`).join("");
  const q = (t, l) => `<button class="btn" onclick="send(${JSON.stringify(t).replace(/"/g, "&quot;")})">${l}</button>`;
  let prop = "";
  if (c.proposal) { const b = c.proposal; prop = `<div class="proposal-box"><div class="between">${pill("Recommended Proposal", "badge-blue")}${pill("Slot #" + b.slot_id, "badge-beige")}</div>
    <div class="proposal-doctor" style="margin-top:6px">${esc(b.doctor || b.doctor_name)}</div><div style="margin:6px 0">📅 <b>Date:</b> ${esc(b.day)} &nbsp;•&nbsp; ⏰ <b>Time:</b> ${esc(b.time)}${b.specialty ? ` &nbsp;•&nbsp; 🩺 <b>Specialty:</b> ${esc(b.specialty[0].toUpperCase() + b.specialty.slice(1))}` : ""}</div>
    <div style="font-size:12.5px;color:#6B7280;background:#FAF7F0;border:1px solid #E5DDD3;border-radius:8px;padding:8px 12px;margin-bottom:10px">💡 <b>Reason:</b> ${esc(b.why)}</div>
    <div class="secondary-text" style="margin-bottom:10px">Human-in-the-loop: Review and approve to finalize your booking with DoctorAgent.</div>
    <div class="row"><button class="btn primary" ${S.busy ? "disabled" : ""} onclick="decide('approve')">✅ Approve &amp; Book Slot</button><button class="btn" ${S.busy ? "disabled" : ""} onclick="decide('reject')">❌ Explore Alternatives (Reject)</button></div></div>`; }
  return `<div class="patient-card"><div style="display:flex;gap:12px;align-items:center"><div class="patient-avatar-box">${esc((ctx.name || "P")[0])}</div><div><div style="font-weight:700">${esc(ctx.name)} <span class="secondary-text">(Patient ID #${ctx.id})</span></div>
    <div class="secondary-text">Phone: <b>${esc(ctx.phone)}</b> &nbsp;•&nbsp; Preferred Specialist: <b>${esc(ctx.preferred_doctor)}</b></div></div></div>${deact ? pill("Profile Deactivated", "badge-yellow") : pill("Long-Term Memory Active", "badge-beige")}</div>
    ${deact ? `<div class="alert warn">⚠️ <b>Patient Profile Deactivated</b>: scheduling is disabled until an administrator reactivates this profile from Patient Directory.</div>` : `
    <p class="secondary-text" style="font-weight:600">Suggested quick requests:</p><div class="row">${q("Book the earliest cardiologist appointment tomorrow after 3 PM", "🫀 Earliest cardiologist tomorrow after 3 PM")}${q("I have chest pain, book a doctor tomorrow after 3 PM", "🩺 Chest pain symptoms (specialty routing)")}${q("Book a pediatrician tomorrow after 3 PM", "👶 Pediatrician tomorrow after 3 PM")}</div>
    <div style="height:12px"></div>${card(`<div class="chatbox">${bubbles || `<div class="secondary-text">Tell me what you need, e.g. “Book the earliest cardiologist appointment tomorrow after 3 PM”.</div>`}${S.busy ? `<div class="chat-row-agent"><div class="chat-bubble-agent">${spinner("Clinical agents analyzing appointment request...")}</div></div>` : ""}</div>`)}${prop}
    <form class="row" style="gap:8px;margin-top:12px" onsubmit="sendForm(event)"><input id="msg" placeholder="${c.asking === "phone" ? "Enter your 10-digit phone number" : "Type your appointment request..."}" autocomplete="off" style="flex:5"><button class="btn primary" style="flex:1;min-width:110px" ${S.busy ? "disabled" : ""}>Send ➔</button></form>`}`;
}
window.sendForm = (e) => { e.preventDefault(); const v = $("#msg").value.trim(); if (v) send(v); };
window.send = async (text) => {
  if (S.busy) return; S.busy = true; S.chat.chat.push(["user", text]); render();
  try { S.chat = await api("/chat/turn", "POST", { patient_id: S.pid, text, sim_conflict: S.sim, window: S.win }); } catch (e) { S.chat.chat.push(["assistant", "⚠️ " + e.message]); }
  S.busy = false; render();
};
window.decide = async (a) => { S.busy = true; render(); try { S.chat = await api(`/chat/${a}`, "POST", { patient_id: S.pid }); } catch (e) { setBanner(e.message, true); } S.busy = false; render(); };

// ---------------------------------------------------------------- overview
async function overviewPage() {
  const o = await api("/overview"), a = isAdmin(), cnt = o.db?.counts || {};
  const m = (t, v, s) => card(`<div style="font-size:11px;font-weight:700;color:#6B7280;text-transform:uppercase">${t}</div><div style="font-size:26px;font-weight:700;margin:4px 0">${v}</div><div class="secondary-text">${s}</div>`);
  return `<div class="grid4">${m(a ? "Confirmed Bookings" : "Confirmed Appointments", o.confirmed, `${o.confirmed} ${a ? "confirmed" : "active"} • ${o.cancelled} cancelled`)}${a ? m("Doctors", cnt.doctors ?? "-", "Specialists on roster") + m("Patients", cnt.patients ?? "-", "Registered profiles") + m("Open Slots", cnt.slots ?? "-", "Calendar slots in MongoDB") : m("LLM Backend", "AI", esc(o.backend)) }</div>
    ${a ? card(`<h4 style="margin:0 0 8px">System Health</h4><div class="secondary-text">Database: <b>${esc(o.db?.status)}</b> ${o.db?.version ? "(MongoDB " + esc(o.db.version) + ")" : ""} • LLM routing: <code>${esc(o.backend)}</code> • Cache hit rate: <b>${o.cache?.hit_rate_pct ?? 0}%</b></div>`) : ""}`;
}

// ---------------------------------------------------------------- appointments
async function apptsPage(all) {
  const rows = await api(all ? "/appointments?all=true" : `/appointments?patient_id=${S.pid}`);
  const f = S.apptFilter, list = rows.filter((a) => f === "All Statuses" || (f === "Confirmed Only" ? a.status === "confirmed" : a.status === "cancelled"));
  const filt = all ? `<select style="max-width:220px" onchange="S.apptFilter=this.value;render()">${["All Statuses", "Confirmed Only", "Cancelled Only"].map((o) => `<option ${o === f ? "selected" : ""}>${o}</option>`).join("")}</select>` : "";
  const items = list.map((a) => { const ok = a.status === "confirmed"; return card(`<div class="between"><div style="display:flex;gap:12px;align-items:center"><div class="patient-avatar-box" style="background:${ok ? "#DCEEFF" : "#F7E7A8"}">${ok ? "🩺" : "❌"}</div>
    <div><div style="font-weight:700">${esc(a.doctor)} <span class="secondary-text">• ${esc((a.specialty || "").replace(/^./, (c) => c.toUpperCase()))}</span></div><div class="secondary-text">${all ? "👤 " + esc(a.patient_name) + " • " : ""}📅 ${fmtDate(a.day)} • ⏰ ${fmtTime(a.time)}</div>${a.cancellation_reason ? `<div class="secondary-text">Reason: ${esc(a.cancellation_reason)}</div>` : ""}</div></div>
    <div style="text-align:right">${pill((ok ? "Confirmed #" : "Cancelled #") + a.id, ok ? "badge-blue" : "badge-yellow")}${ok ? `<div style="margin-top:8px"><button class="btn sm" onclick="cancelDialog(${a.id})">Cancel Appointment</button></div>` : ""}</div></div>`); }).join("");
  return `<div class="between" style="margin-bottom:12px"><div><h3 style="margin:0">${all ? "All Appointments" : "My Appointments"}</h3><div class="secondary-text">Persisted in MongoDB with atomic double-booking protection</div></div>${filt}</div>${items || `<div class="alert ok" style="background:#DCEEFF;color:#3E4A59">No appointments currently booked in the system.</div>`}`;
}
window.cancelDialog = (id) => modal(`<h3 style="margin-top:0">Cancel appointment #${id}?</h3><label>Reason (optional)</label><textarea id="cr" rows="3"></textarea><div class="row" style="margin-top:14px"><button class="btn primary" onclick="doCancel(${id})">Confirm Cancellation</button><button class="btn" onclick="modal('')">Keep Appointment</button></div>`);
window.doCancel = async (id) => { try { await api(`/appointments/${id}/cancel`, "POST", { reason: $("#cr").value.trim() || null }); setBanner(`Appointment #${id} successfully cancelled and slot released!`); } catch (e) { setBanner("Cancellation failed: " + e.message, true); } modal(""); S.chat = null; render(); };

// ---------------------------------------------------------------- profile / directory
async function profilePage() {
  const c = await api(`/patients/${S.pid}/context`), d = await api(`/patients/${S.pid}/details`), p = d.patient || {};
  const fb = c.feedback || [];
  return card(`<h3 style="margin-top:0">${esc(c.name)} ${pill(c.status === "deactivated" ? "Deactivated" : "Active", c.status === "deactivated" ? "badge-yellow" : "badge-blue")}</h3><div class="secondary-text">Patient ID #${c.id} • Phone ${esc(c.phone)} • Age ${esc(p.age ?? "—")} • ${esc(p.gender ?? "—")}</div>`)
    + card(`<h4 style="margin-top:0">Long-Term Memory</h4>${Object.keys(c.memory || {}).length ? Object.entries(c.memory).map(([k, v]) => `<div class="code">${esc(k)}: ${esc(v)}</div>`).join("") : `<div class="secondary-text">No stored preferences yet.</div>`}`)
    + card(`<h4 style="margin-top:0">Reinforcement Feedback</h4>${fb.length ? `<table><tr><th>Doctor</th><th>Event</th><th>Count</th></tr>${fb.map((r) => `<tr><td>${esc(r.doctor)}</td><td>${esc(r.event)}</td><td>${r.count}</td></tr>`).join("")}</table>` : `<div class="secondary-text">No feedback recorded yet.</div>`}`);
}
async function directoryPage() {
  S.patients = await api("/patients"); const f = S.patFilter;
  const list = S.patients.filter((p) => f === "All Statuses" || (f === "Active Only" ? p.status !== "deactivated" : p.status === "deactivated"));
  return `<div class="between" style="margin-bottom:12px"><div><h3 style="margin:0">Patient Directory</h3><div class="secondary-text">${S.patients.length} registered profiles</div></div><div class="row" style="flex:none;gap:8px"><select onchange="S.patFilter=this.value;render()">${["All Statuses", "Active Only", "Deactivated Only"].map((o) => `<option ${o === f ? "selected" : ""}>${o}</option>`).join("")}</select><button class="btn" onclick="addPatientDialog()">➕ Register Patient</button></div></div>
  ${list.map((p) => { const d = p.status === "deactivated"; return card(`<div class="between"><div style="display:flex;gap:12px;align-items:center"><div class="patient-avatar-box">${esc((p.name || "P")[0])}</div><div><b>${esc(p.name)}</b> <span class="secondary-text">#${p.id}</span><div class="secondary-text">📞 ${esc(p.phone ? "******" + p.phone.slice(-4) : "unknown")} • ${esc(p.age ? p.age + " yrs" : "age —")}</div></div></div>
    <div class="row" style="flex:none;gap:8px">${pill(d ? "Deactivated" : "Active", d ? "badge-yellow" : "badge-blue")}<button class="btn sm" onclick="detailsDialog(${p.id})">👁️ View Details</button>${d ? `<button class="btn sm" onclick="statusDialog(${p.id},'reactivate')">✅ Reactivate</button>` : `<button class="btn sm" onclick="statusDialog(${p.id},'deactivate')">🛑 Deactivate</button>`}</div></div>`); }).join("")}`;
}
window.addPatientDialog = () => modal(`<h3 style="margin-top:0">Register New Patient</h3><div id="ae"></div><label>Full Name*</label><input id="pn"><label>Phone Number*</label><input id="pp" placeholder="10 digits e.g. 9876543210"><div class="row"><div><label>Age</label><input id="pa" type="number"></div><div><label>Gender</label><select id="pg"><option>Prefer not to say</option><option>Female</option><option>Male</option><option>Other</option></select></div></div><label>Medical Notes</label><textarea id="pt" rows="2"></textarea><div class="row" style="margin-top:14px"><button class="btn primary" onclick="savePatient()">Save Patient</button><button class="btn" onclick="modal('')">Cancel</button></div>`);
window.savePatient = async () => { try { const r = await api("/patients", "POST", { name: $("#pn").value, phone: $("#pp").value, age: $("#pa").value ? +$("#pa").value : null, gender: $("#pg").value, notes: $("#pt").value }); S.patients = await api("/patients"); S.pid = r.id; S.chat = null; setBanner(`Patient ${$("#pn").value} (#${r.id}) registered successfully.`); modal(""); render(); } catch (e) { $("#ae").innerHTML = `<div class="alert err">${esc(e.message)}</div>`; } };
window.statusDialog = (id, act) => modal(`<h3 style="margin-top:0">${act === "deactivate" ? "Deactivate" : "Reactivate"} patient #${id}?</h3><p class="secondary-text">${act === "deactivate" ? "Bookings are disabled, linked sign-in is revoked and future appointments are cancelled." : "Scheduling and sign-in are restored."}</p><div id="ae"></div><label>Reason (optional)</label><textarea id="sr" rows="2"></textarea><div class="row" style="margin-top:14px"><button class="btn primary" onclick="doStatus(${id},'${act}')">Confirm ${act === "deactivate" ? "Deactivation" : "Reactivation"}</button><button class="btn" onclick="modal('')">Cancel</button></div>`);
window.doStatus = async (id, act) => { try { await api(`/patients/${id}/${act}`, "POST", { reason: $("#sr").value.trim() || null }); setBanner(`Patient #${id} ${act}d successfully.`); modal(""); S.chat = null; render(); } catch (e) { $("#ae").innerHTML = `<div class="alert err">${esc(e.message)}</div>`; } };
window.detailsDialog = async (id) => { const d = await api(`/patients/${id}/details`), p = d.patient || {}; modal(`<h3 style="margin-top:0">${esc(p.name)} <span class="secondary-text">#${id}</span></h3><div class="secondary-text">Phone ${esc(p.phone || "—")} • Age ${esc(p.age ?? "—")} • ${esc(p.gender ?? "—")} • ${esc(p.status || "active")}</div><hr><div>Linked account: <b>${esc(d.linked_user?.email || "none")}</b></div><div>Appointments: <b>${d.total_appointments}</b> (${d.confirmed_appointments.length} confirmed, ${d.cancelled_appointments.length} cancelled)</div><div>Feedback events: <b>${d.feedback_count}</b></div>${p.notes ? `<div class="code" style="margin-top:8px">${esc(p.notes)}</div>` : ""}<button class="btn" style="margin-top:14px" onclick="modal('')">Close Details</button>`); };

// ---------------------------------------------------------------- agent activity
async function activityPage() {
  if (!S.chat) S.chat = await api(`/chat?patient_id=${S.pid}`);
  const st = S.chat.state || {}, tel = st.telemetry || {}, ov = await api("/overview");
  const T = ["⏱️ Telemetry", "🧭 Trace", "🤝 Contract Net", "📨 FIPA-ACL", "🤖 Agents", "💾 Cache & DB"];
  const tabs = `<div class="tabs">${T.map((t, i) => `<button class="${S.tab === i ? "on" : ""}" onclick="S.tab=${i};render()">${t}</button>`).join("")}</div>`;
  const none = `<div class="alert ok" style="background:#DCEEFF;color:#3E4A59">No request executed yet in this session. Run an appointment request in “Book for Patient”.</div>`;
  const has = Object.keys(st).length > 0; let b = "";
  const code = (a) => (a || []).map((x) => `<div class="code">${esc(typeof x === "string" ? x : JSON.stringify(x))}</div>`).join("");
  if (S.tab === 0) b = !has ? none : `<div class="grid4">${[["Total Duration", (tel.total_request_ms || 0).toFixed(1) + " ms"], ["LLM Execution", (tel.llm_total_time_ms || 0).toFixed(1) + " ms (" + (tel.llm_calls_count || 0) + " calls)"], ["Active Model", ov.backend], ["Atomic Booking", (tel.booking_ms || 0).toFixed(1) + " ms"]].map(([k, v]) => card(`<div class="secondary-text">${k}</div><b>${esc(v)}</b>`)).join("")}</div>${card(`<table><tr><th>Stage</th><th>ms</th></tr>${Object.entries(tel).filter(([k]) => k.endsWith("_ms")).map(([k, v]) => `<tr><td>${esc(k.replace(/_ms$/, "").replace(/_/g, " "))}</td><td>${v}</td></tr>`).join("")}</table>`)}`;
  if (S.tab === 1) b = !has ? none : card(`<h4 style="margin-top:0">Agent Execution Sequence</h4>${(st.agent_sequence || []).map((s, i) => `<div class="code">${i + 1}. <b>${esc(s.agent)}</b> — ${esc(s.action)}</div>`).join("")}<h4>Detailed Trace Logs</h4>${code(st.trace)}`);
  if (S.tab === 2) b = !has ? none : card(`<table><tr><th>Doctor</th><th>Day</th><th>Time</th><th>Score</th><th>Why</th></tr>${(st.bids || []).map((x) => `<tr><td>${esc(x.doctor)}</td><td>${esc(x.day)}</td><td>${esc(x.time)}</td><td>${esc(x.score)}</td><td>${esc(x.why)}</td></tr>`).join("")}</table>`);
  if (S.tab === 3) b = !has ? none : card(`<h4 style="margin-top:0">Contract Net FIPA-ACL Messages</h4>${code(st.acl)}`);
  if (S.tab === 4) b = card(`<h4 style="margin-top:0">Separated 8-Agent Architecture</h4>${[["IntentAgent", "Intent recognition, guardrails, LLM parsing"], ["DoctorSearchAgent", "Specialty & symptom retrieval (TF-IDF RAG)"], ["AvailabilityAgent", "Slot availability queries"], ["DoctorAgent", "Autonomous per-doctor bidding"], ["ManagerAgent", "Contract Net auctions & scoring"], ["BookingAgent", "Atomic MongoDB reservation"], ["RetryAgent", "Alternatives & waitlist"], ["NotificationAgent", "Simulated SMS confirmations"]].map(([a, d]) => `<div class="code"><b>${a}</b> — ${d}</div>`).join("")}`);
  if (S.tab === 5) b = card(`<h4 style="margin-top:0">Query Cache (TTL)</h4><div class="secondary-text">Hit rate <b>${ov.cache?.hit_rate_pct ?? 0}%</b> • hits ${ov.cache?.total_hits ?? 0} • misses ${ov.cache?.total_misses ?? 0} • lookups ${ov.cache?.total_lookups ?? 0}</div><button class="btn sm" style="margin-top:8px" onclick="purge()">Purge All Caches</button>`) + card(`<h4 style="margin-top:0">MongoDB Collections</h4><table>${Object.entries(ov.db?.counts || {}).map(([k, v]) => `<tr><td>${esc(k)}</td><td>${v}</td></tr>`).join("")}</table>`);
  return `<div style="margin-bottom:12px"><h3 style="margin:0">Agent Activity</h3><div class="secondary-text">Telemetry, traces, bids and protocol messages for the selected patient's latest request</div></div>${tabs}${b}`;
}
window.purge = async () => { await api("/cache/purge", "POST"); setBanner("All caches purged."); render(); };

// ---------------------------------------------------------------- settings + evaluation
async function settingsPage() {
  const s = await api("/settings"), ev = S.evalRes;
  return `<div style="margin-bottom:12px"><h3 style="margin:0">System Settings &amp; Evaluation Suite</h3><div class="secondary-text">Configure free LLM routing, retrieval, and run jury evaluation benchmarks</div></div>
  <div class="row">${card(`<h4 style="margin-top:0">LLM &amp; RAG Parameters</h4><label style="display:flex;gap:8px;align-items:center"><input type="checkbox" style="width:auto" ${s.use_llm ? "checked" : ""} onchange="saveSettings({use_llm:this.checked})"> Enable LLM (Pollinations → Groq → rules)</label>
    <label style="display:flex;gap:8px;align-items:center"><input type="checkbox" style="width:auto" ${s.llm_planner ? "checked" : ""} onchange="saveSettings({llm_planner:this.checked})"> LLM-driven planner (experimental)</label>
    <label>Groq model</label><select onchange="saveSettings({model:this.value})">${[...new Set([s.model, ...s.models])].map((m) => `<option ${m === s.model ? "selected" : ""}>${esc(m)}</option>`).join("")}</select>
    <label>Pollinations model</label><input value="${esc(s.pollinations_model)}" onchange="saveSettings({pollinations_model:this.value})">
    <label>Symptom RAG similarity cutoff: ${s.min_sim}</label><input type="range" min="0.2" max="0.8" step="0.05" value="${s.min_sim}" onchange="saveSettings({min_sim:+this.value})">
    <div class="secondary-text" style="margin-top:8px">Active routing: <code>${esc(s.backend)}</code><br>Keys detected: Groq ${s.keys.groq ? "✅" : "—"} • Pollinations ${s.keys.pollinations ? "✅" : "— (anonymous)"}</div>`)}
  ${card(`<h4 style="margin-top:0">Data</h4><label style="display:flex;gap:8px;align-items:center"><input id="cf" type="checkbox" style="width:auto"> I confirm I want to reset demo data</label><button class="btn" style="margin-top:10px" onclick="resetDb()">♻️ Reset Benchmark Demo Data in MongoDB</button>`)}</div>
  ${card(`<h4 style="margin-top:0">🎓 College Jury Evaluation Suite (8 Benchmark Scenarios)</h4><div class="secondary-text" style="margin-bottom:12px">Runs in an isolated test database. Live appointments and patient records are never touched.</div><button class="btn primary sm" ${S.busy ? "disabled" : ""} onclick="runEval()">${S.busy ? spinner("Running…") : "▶️ Execute Evaluation Suite"}</button>
  ${ev ? `<div style="height:12px"></div><table><tr><th>Scenario</th><th>Expected</th><th>Actual Outcome</th><th>Status</th></tr>${ev.rows.map((r) => `<tr><td>${esc(r.scenario)}</td><td>${esc(r.expected)}</td><td>${esc(r.actual)}</td><td>${r.pass ? "PASS ✅" : "FAIL ❌"}</td></tr>`).join("")}</table><div class="alert ${ev.passed === ev.total ? "ok" : "warn"}" style="margin-top:12px">${ev.passed === ev.total ? `All ${ev.total} evaluation scenarios passed.` : `${ev.passed} passed, ${ev.total - ev.passed} failed.`}</div>` : ""}`)}`;
}
window.saveSettings = async (b) => { await api("/settings", "POST", b); render(); };
window.resetDb = async () => { if (!$("#cf").checked) { setBanner("Please check the confirmation box before resetting.", true); return render(); } await api("/admin/reset", "POST"); S.chat = null; setBanner("Database and caches reset to benchmark state."); render(); };
window.runEval = async () => { S.busy = true; render(); try { S.evalRes = await api("/admin/evaluate", "POST"); } catch (e) { setBanner("Evaluation could not complete: " + e.message, true); } S.busy = false; render(); };

boot();
