/* Hospital AI – vanilla JS client (same layout/theme as the Streamlit app). */
const $ = (s) => document.querySelector(s);
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const TOKEN_KEY = "carepath_token";
const tok = { get() { try { return sessionStorage.getItem(TOKEN_KEY) || window.__tok || ""; } catch { return window.__tok || ""; } },
  set(v) { window.__tok = v || ""; try { v ? sessionStorage.setItem(TOKEN_KEY, v) : sessionStorage.removeItem(TOKEN_KEY); } catch {} } };
const S = { me: null, patients: [], nav: null, pid: null, chat: null, sim: false, win: 60, busy: false, banner: null, tab: 0, apptFilter: "All Statuses", patFilter: "All Statuses", cache: {} };

async function api(path, method = "GET", body) {
  let r;
  const headers = body ? { "Content-Type": "application/json" } : {};
  if (tok.get()) headers["Authorization"] = "Bearer " + tok.get();
  const [route, query] = path.split("?");
  const url = "/api/index?__r=" + encodeURIComponent(route) + (query ? "&" + query : "");  // direct function URL: no rewrite needed
  try { r = await fetch(url, { method, headers, body: body ? JSON.stringify(body) : undefined, credentials: "same-origin" }); }
  catch (e) { const err = new Error("Cannot reach the server. Check your connection and try again."); err.status = 0; throw err; }
  const t = await r.text(); let d = {}, json = true; try { d = JSON.parse(t); } catch { d = { detail: t }; json = false; }
  if (!r.ok) {
    if (r.status === 401) { tok.set(""); if (S.me) { S.me = null; render(); } }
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

const PAGES = { patient: [["📅", "Book Appointment"], ["📊", "Dashboard"], ["🩺", "My Appointments"], ["🤖", "Meet the Agents"], ["👤", "My Profile"]],
  admin: [["📊", "System Overview"], ["👥", "Patient Directory"], ["📅", "All Appointments"], ["🤖", "Agent Activity"], ["🧩", "Meet the Agents"], ["🗄️", "Database"], ["⚙️", "Settings"], ["📅", "Book for Patient"]] };

// ---------------------------------------------------------------- the 8 agents (from the README)
const AGENTS = [
  { n: "IntentAgent", i: "🧠", role: "Understanding & safety", does: "Reads your message, applies the medical-advice safety guardrail, and extracts specialty, day, time and symptoms. If something is missing (like your phone number) it asks for it.", when: "Always first, on every request.", uses: "Rules + LLM (only when the rules are unsure)", why: "to understand what you asked for and make sure it is safe to act on" },
  { n: "DoctorSearchAgent", i: "🔎", role: "Specialty routing", does: "Turns symptoms like “chest pain” into the right specialty using TF-IDF retrieval, then looks up the doctors for that specialty.", when: "When you describe symptoms instead of naming a specialty.", uses: "TF-IDF symptom index, doctor directory", why: "to pick the right kind of doctor for your symptoms" },
  { n: "AvailabilityAgent", i: "📅", role: "Calendar filtering", does: "Finds free slots for the requested day and time window. Results are cached so repeat searches are instant.", when: "After the specialty is known.", uses: "Slots collection + TTL cache", why: "to find free appointment times that fit your request" },
  { n: "DoctorAgent", i: "👨‍⚕️", role: "One per doctor (bidder)", does: "Each doctor has their own autonomous agent that owns their calendar. When asked, it answers with its earliest suitable slot, or refuses if it has none.", when: "Once per doctor, during the auction.", uses: "That doctor's calendar", why: "to offer its doctor's earliest free slot" },
  { n: "ManagerAgent", i: "⚖️", role: "Auctioneer (Contract Net)", does: "Sends a call for proposals to every doctor agent, scores each bid on time urgency, your history and past feedback, and picks the winner. It sends accept to the winner and reject to the others.", when: "After availability is known.", uses: "Bids, patient memory, feedback", why: "to compare all doctors' offers and choose the best one" },
  { n: "BookingAgent", i: "🔒", role: "Atomic reservation", does: "Reserves the slot with a single atomic database update, reads it back to verify, and rolls back if anything goes wrong, so a slot can never be double-booked.", when: "Only after you approve the proposal.", uses: "MongoDB atomic update", why: "to lock the slot safely so nobody else can take it" },
  { n: "RetryAgent", i: "🔁", role: "Conflict recovery", does: "If a slot is taken or you reject a proposal, it offers the next best bid (up to 3 retries), and falls back to the waitlist if nothing works.", when: "After a conflict or a rejection.", uses: "Remaining bids, waitlist", why: "to find the next best option when the first one did not work" },
  { n: "NotificationAgent", i: "💬", role: "Communication", does: "Writes the confirmation (or waitlist) message and sends it to your phone number, which is masked for privacy.", when: "Last step, after booking or waitlisting.", uses: "SMS (simulated)", why: "to tell you the outcome" },
];
const AGENT_META = Object.fromEntries(AGENTS.map((a) => [a.n, a]));
AGENT_META.HumanInTheLoop = { n: "HumanInTheLoop", i: "🧑", role: "You", why: "because you made a decision on the proposal" };
const agentIcon = (n) => (AGENT_META[n] || { i: "🤖" }).i;

// Live explanation of what each agent did for the latest request
function agentFlow(st) {
  const seq = (st && st.agent_sequence) || [];
  if (!seq.length) return "";
  const tel = st.telemetry || {}, used = new Set(seq.map((x) => x.agent));
  const chips = AGENTS.map((a) => `<span class="achip ${used.has(a.n) ? "on" : ""}" title="${esc(a.role)}">${a.i} ${a.n}</span>`).join("");
  const steps = seq.map((x, i) => { const m = AGENT_META[x.agent] || {};
    return `<div class="astep"><div class="anum">${i + 1}</div><div><div><b>${agentIcon(x.agent)} ${esc(x.agent)}</b> <span class="secondary-text">${esc(m.role || "")}</span></div><div>${esc(x.action)}</div>${m.why ? `<div class="secondary-text" style="font-size:12px">Why: ${esc(m.why)}.</div>` : ""}</div></div>`; }).join("");
  const bids = (st.bids || []).length ? `<h4 style="margin:14px 0 6px">⚖️ Doctor bids (Contract Net auction)</h4><table><tr><th>Doctor</th><th>Day</th><th>Time</th><th>Score</th><th>Why</th></tr>${st.bids.map((b, i) => `<tr><td>${i === 0 ? "🏆 " : ""}${esc(b.doctor || b.doctor_name)}</td><td>${esc(b.day)}</td><td>${esc(b.time)}</td><td>${esc(b.score)}</td><td>${esc(b.why)}</td></tr>`).join("")}</table>` : "";
  const ms = tel.total_request_ms ? ` • finished in ${Math.round(tel.total_request_ms)} ms` : "";
  return card(`<div class="between"><h4 style="margin:0">🤖 What the agents did for this request</h4><span class="secondary-text">${used.size} of ${AGENTS.length} agents took part${ms}</span></div><div class="achips">${chips}</div>${steps}${bids}`);
}
window.agentFlow = agentFlow;

async function boot() {
  S.bootErr = null;
  if (!tok.get()) { S.me = null; render(); return false; }  // not signed in: just show the sign-in screen
  try { S.me = await api("/me"); S.patients = S.me.patients || []; S.pid = S.me.user.patient_id || S.patients[0]?.id || 1; S.nav = PAGES[S.me.user.role][0][1]; }
  catch (e) { S.me = null; if (e.status !== 401) S.bootErr = e.message; }
  render();
  if (!S.me && S.bootErr && $("#autherr")) authErr(S.bootErr);
  return !!S.me;
}
// One-click demo sign-in. Nothing is stored on the server: the server returns a signed token that the browser keeps for this tab.
async function signIn(payload) {
  const btns = document.querySelectorAll("#login-actions button"); btns.forEach((b) => (b.disabled = true));
  const note = $("#autherr"); if (note) note.innerHTML = `<div class="alert ok">Signing in…</div>`;
  try {
    const r = await api("/auth/login", "POST", payload);
    tok.set(r.token);
    await boot();
  } catch (e) { btns.forEach((b) => (b.disabled = false)); authErr(e.message); }
}
function modal(html) { $("#modal").innerHTML = html ? `<div class="modal-bg" onclick="if(event.target===this)modal('')"><div class="modal">${html}</div></div>` : ""; }
window.modal = modal;

// ---------------------------------------------------------------- login
function loginView() {
  return `<div class="login"><div class="left" style="background-image:url(/assets/hospital_building.jpg)">
    <div style="position:absolute;bottom:16px;left:16px;right:16px;background:rgba(255,255,255,.94);border-radius:14px;padding:14px 16px">
      <div class="between"><div><div style="font-weight:700">Hospital AI Assistant</div><div class="secondary-text">Automated Scheduling • Multi-Agent Negotiation</div></div>
      <span style="background:#E8F5E9;color:#2E7D32;font-size:11px;font-weight:700;padding:4px 10px;border-radius:10px">● 24/7 ONLINE</span></div>
      <div class="row" style="margin-top:10px;gap:8px"><span class="pastel-badge badge-blue">🩺 9 Specialist Doctors</span><span class="pastel-badge badge-blue">⚡ Multi-Agent CNP Booking</span><span class="pastel-badge badge-blue">🤖 8 Cooperating Agents</span><span class="pastel-badge badge-blue">🧪 Demo build</span></div></div></div>
    <div class="right"><div class="card"><div style="text-align:center"><div style="font-size:44px">🩺</div><h1 style="font-size:24px;margin:4px 0">Hospital AI Assistant</h1>
    <p class="secondary-text">Demo app: pick a profile to continue. No password needed.</p></div>
    <div id="autherr"></div>
    <div class="taskwise-card" style="margin-top:14px;padding:12px"><div style="font-size:11px;font-weight:700;color:#1976D2;text-transform:uppercase;margin-bottom:8px">⚡ One-click sign in</div>
    <div class="row" id="login-actions" style="gap:8px"><button class="btn" onclick="signIn({role:'patient',patient_id:1})">Anita (#1)<br><small>Patient</small></button><button class="btn" onclick="signIn({role:'patient',patient_id:2})">Ravi (#2)<br><small>Patient</small></button><button class="btn" onclick="signIn({role:'admin'})">Administrator<br><small>Full Access</small></button></div></div>
    <div class="taskwise-card" style="margin-top:14px;padding:12px"><div style="font-size:11px;font-weight:700;color:#1976D2;text-transform:uppercase;margin-bottom:8px">➕ New patient</div>
    <form onsubmit="newUser(event)"><label>Your name</label><input id="rn" placeholder="e.g. Priya Sharma" required><label>Phone (optional)</label><input id="rph" placeholder="10-digit number"><div style="height:12px"></div><button class="btn primary">Continue ➔</button></form></div>
    </div></div></div>`;
}
const authErr = (m) => { const n = $("#autherr"); if (n) n.innerHTML = `<div class="alert err">${esc(m)}</div>`; };
window.signIn = signIn;
window.newUser = (e) => { e.preventDefault(); signIn({ role: "patient", name: $("#rn").value, phone: $("#rph").value }); };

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
    <nav class="nav">${pages.map(([i, n]) => `<a class="${S.nav === n ? "on" : ""}" onclick="go('${n}')">${i} ${n}</a>`).join("")}</nav><hr>${sel}${isAdmin() ? `<hr><a class="btn" href="${esc(S.me.atlas_url || "https://cloud.mongodb.com/")}" target="_blank" rel="noopener" style="text-decoration:none;display:block;text-align:center;margin-bottom:8px">🗄️ Open MongoDB Atlas ↗</a>` : ""}
    <button class="btn" onclick="logout()">🚪 Sign Out</button></aside>
    <main class="main"><div class="hero-clean"><h1 class="hero-clean-title">Your healthcare, made simpler.</h1><p class="hero-clean-sub">An intelligent assistant for effortless appointment scheduling.</p></div>
    ${S.banner ? `<div class="alert ${S.banner.err ? "err" : "ok"}">${esc(S.banner.msg)}</div>` : ""}${body}</main></div>`;
}
window.go = (n) => { S.nav = n; S.banner = null; S.tab = 0; render(); };
window.logout = async () => { tok.set(""); S.me = null; S.chat = null; S.patients = []; render(); };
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
    else if (p === "Meet the Agents") body = await agentsPage();
    else if (p === "Database") body = await databasePage();
    else if (p === "Settings") body = await settingsPage();
  } catch (e) { body = `<div class="alert err">${esc(e.message)}</div>`; }
  root.innerHTML = shell(body);
  const cb = $(".chatbox"); if (cb) cb.scrollTop = cb.scrollHeight;
  S.banner = null;
}

// ---------------------------------------------------------------- book
async function bookPage() {
  const [ctx, chat0] = await Promise.all([api(`/patients/${S.pid}/context`), S.chat ? Promise.resolve(S.chat) : api(`/chat?patient_id=${S.pid}`)]);
  S.chat = chat0;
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
    <div style="height:12px"></div>${card(`<div class="chatbox">${bubbles || `<div class="secondary-text">Tell me what you need, e.g. “Book the earliest cardiologist appointment tomorrow after 3 PM”.</div>`}${S.busy ? `<div class="chat-row-agent"><div class="chat-bubble-agent">${spinner("Agents at work: IntentAgent → DoctorSearchAgent → AvailabilityAgent → ManagerAgent …")}</div></div>` : ""}</div>`)}${prop}${S.busy ? "" : agentFlow(c.state)}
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
  const [chat0, ov] = await Promise.all([S.chat ? Promise.resolve(S.chat) : api(`/chat?patient_id=${S.pid}`), api("/overview")]);
  S.chat = chat0;
  const st = S.chat.state || {}, tel = st.telemetry || {};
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

// ---------------------------------------------------------------- meet the agents
async function agentsPage() {
  let st = null;
  try { st = (S.chat || await api(`/chat?patient_id=${S.pid}`)).state; S.chat = S.chat || null; } catch {}
  const order = ["You", "IntentAgent", "DoctorSearchAgent", "AvailabilityAgent", "ManagerAgent", "DoctorAgent", "BookingAgent", "NotificationAgent"];
  const pipe = order.map((n, i) => `<span class="achip on" style="font-size:13px">${n === "You" ? "🙋 You" : agentIcon(n) + " " + n}</span>${i < order.length - 1 ? '<span class="aarrow">➜</span>' : ""}`).join("") + `<span class="aarrow">↺</span><span class="achip" style="font-size:13px">${agentIcon("RetryAgent")} RetryAgent <small>(if a slot is taken or you reject)</small></span>`;
  const cards = AGENTS.map((a, i) => `<div class="agent-card"><div class="between"><div style="font-size:30px">${a.i}</div><span class="pastel-badge badge-blue">Agent ${i + 1}</span></div><h3 style="margin:6px 0 2px">${a.n}</h3><div class="secondary-text" style="font-weight:600;margin-bottom:8px">${a.role}</div><p style="margin:0 0 8px">${a.does}</p><div class="secondary-text"><b>Runs:</b> ${a.when}</div><div class="secondary-text"><b>Uses:</b> ${a.uses}</div></div>`).join("");
  return `<div style="margin-bottom:12px"><h3 style="margin:0">Meet the Agents</h3><div class="secondary-text">${AGENTS.length} specialised AI agents work together, like a hospital front desk team, every time you ask for an appointment.</div></div>
    ${card(`<h4 style="margin-top:0">How a request flows</h4><div class="aflow">${pipe}</div><div class="secondary-text" style="margin-top:8px">A planner decides between <code>contract_net</code>, <code>propose</code> and <code>give_up</code>. Every action is checked in code: the specialty never changes, the time never moves earlier than asked, and any change of day (at most two days later) is shown to you and needs your approval.</div>`)}
    ${card(`<h4 style="margin-top:0">The Contract Net auction, in 4 steps</h4><div class="astep"><div class="anum">1</div><div><b>Call for proposals.</b> The ManagerAgent asks every DoctorAgent of the right specialty for its earliest slot.</div></div><div class="astep"><div class="anum">2</div><div><b>Bids.</b> Each DoctorAgent proposes a slot or refuses.</div></div><div class="astep"><div class="anum">3</div><div><b>Scoring.</b> The ManagerAgent scores bids on time urgency, your past choices and feedback.</div></div><div class="astep"><div class="anum">4</div><div><b>Award.</b> The winner gets “accept”, the others get “reject”. You approve, then the BookingAgent locks the slot.</div></div>`)}
    <div class="agent-grid">${cards}</div>
    ${st && (st.agent_sequence || []).length ? `<h3 style="margin:18px 0 8px">Your latest request, step by step</h3>${agentFlow(st)}` : card(`<div class="secondary-text">Ask for an appointment on the booking page and the steps each agent took will appear here.</div>`)}`;
}

// ---------------------------------------------------------------- database (admin, read-only)
async function databasePage() {
  const info = await api("/db/collections");
  S.dbc = S.dbc || null; S.dbskip = S.dbskip || 0;
  let docsHtml = "";
  if (S.dbc) {
    try {
      const r = await api(`/db/browse?collection=${encodeURIComponent(S.dbc)}&skip=${S.dbskip}&limit=15`);
      docsHtml = card(`<div class="between"><h4 style="margin:0">${esc(r.collection)} <span class="secondary-text">(${r.total} documents)</span></h4><div class="row"><button class="btn sm" ${r.skip <= 0 ? "disabled" : ""} onclick="dbPage(-1)">◀ Prev</button><button class="btn sm" ${r.skip + r.limit >= r.total ? "disabled" : ""} onclick="dbPage(1)">Next ▶</button></div></div><div class="secondary-text" style="margin:4px 0 8px">Showing ${r.total ? r.skip + 1 : 0}–${Math.min(r.skip + r.limit, r.total)}. Read-only view.</div>${r.docs.map((d) => `<div class="code">${esc(JSON.stringify(d))}</div>`).join("") || '<div class="secondary-text">Empty collection.</div>'}`);
    } catch (e) { docsHtml = `<div class="alert err">${esc(e.message)}</div>`; }
  }
  return `<div class="between" style="margin-bottom:12px;flex-wrap:wrap;gap:8px"><div><h3 style="margin:0">Database</h3><div class="secondary-text">MongoDB database <b>${esc(info.database)}</b> on <code>${esc(info.host)}</code>, connected with the app's saved credentials.</div></div>
    <a class="btn primary" href="${esc(info.atlas_url)}" target="_blank" rel="noopener" style="text-decoration:none">🗄️ Open MongoDB Atlas ↗</a></div>
    ${card(`<div class="secondary-text">The browser below reads your database directly through the app, so no extra login is needed. The Atlas button opens the Atlas website in a new tab; Atlas uses your own Atlas account (not the database user), so if you are already signed in there you will land on your projects, otherwise it asks you to sign in once.</div>`)}
    ${card(`<h4 style="margin-top:0">Collections</h4><table><tr><th>Collection</th><th>Documents</th><th></th></tr>${info.collections.map((c) => `<tr><td>${esc(c.name)}</td><td>${c.count}</td><td><button class="btn sm" onclick="dbOpen('${esc(c.name)}')">${S.dbc === c.name ? "Viewing" : "Browse"}</button></td></tr>`).join("")}</table>`)}${docsHtml}`;
}
window.dbOpen = (n) => { S.dbc = n; S.dbskip = 0; render(); };
window.dbPage = (d) => { S.dbskip = Math.max(0, (S.dbskip || 0) + d * 15); render(); };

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
