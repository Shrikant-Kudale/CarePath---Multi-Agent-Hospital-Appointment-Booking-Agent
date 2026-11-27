/* Front desk / administrator pages */
"use strict";
const NEXT = { confirmed: [["checked_in", "Check in", "primary"]], checked_in: [["in_consult", "Start", "primary"]], in_consult: [["completed", "Complete", "ok"]], no_show: [["confirmed", "Reopen", ""]] };
function rowActions(a) {
  const n = NEXT[a.status] || [];
  return html`<div class="row gap-s" style="justify-content:flex-end">${n.map(([s, l, c]) => html`<button class="btn sm ${c}" data-act="setstatus" data-id="${a.id}" data-s="${s}">${l}</button>`)}
    ${a.status === "confirmed" ? html`<button class="btn sm" data-act="setstatus" data-id="${a.id}" data-s="no_show">No-show</button><button class="btn sm ghost" data-act="resched" data-id="${a.id}">Reschedule</button><button class="btn sm ghost danger" data-act="cancel" data-id="${a.id}">Cancel</button>` : ""}</div>`;
}
ACT.setstatus = async (el) => { await api(`/appointments/${el.dataset.id}/status`, { body: { status: el.dataset.s } }); toast("Updated"); render(); };
const apptRow = (a, withDay) => html`<tr><td class="nowrap b">${withDay ? fmtDay(a.day) + " · " : ""}${fmtTime(a.time)}</td><td><div class="row gap-s">${avatar(a.patient_name, "sm")}<div><div class="b">${a.patient_name}</div><div class="xs muted">${a.ref} · ${a.patient_phone}</div></div></div></td>
  <td>${a.doctor}<div class="xs muted">${a.specialty_label} · Room ${a.room}</div></td><td class="sm">${a.reason || ""}</td><td>${statusChip(a.status)}</td><td>${rowActions(a)}</td></tr>`;
const apptTable = (rows, withDay) => html`<div class="table-wrap"><table><thead><tr><th>Time</th><th>Patient</th><th>Doctor</th><th>Reason</th><th>Status</th><th></th></tr></thead><tbody>${rows.map((a) => apptRow(a, withDay))}</tbody></table></div>`;
const kpi = (l, v, s, hot) => html`<div class="card kpi ${hot ? "hot" : ""}"><div class="l">${l}</div><div class="v">${v}</div><div class="s">${s}</div></div>`;

/* ---------------- Front desk */
PAGES.desk = async (el, t) => {
  const [st, rows, wl, notes] = await Promise.all([api("/stats"), api(`/appointments?day=${S.boot.today}`), api("/waitlist"), api("/notifications")]); if (stale(t)) return;
  const f = S.filters.queue || (S.filters.queue = { tab: "up", q: "", n: 15 });
  const sets = { now: rows.filter((a) => ["checked_in", "in_consult"].includes(a.status)), up: rows.filter((a) => a.status === "confirmed"), done: rows.filter((a) => ["completed", "no_show"].includes(a.status)), all: rows.filter((a) => a.status !== "cancelled") };
  const ql = f.q.toLowerCase(), list = sets[f.tab].filter((a) => !ql || `${a.patient_name} ${a.doctor} ${a.ref}`.toLowerCase().includes(ql));
  const mx = Math.max(1, ...st.hourly.map((h) => h.count)), nowH = +hospitalNow().slice(0, 2);
  el.innerHTML = String(html`<div class="page-h"><div><h1>${greeting()}, Front desk</h1><p>${fmtLong(S.boot.today)}</p></div><div class="row"><button class="btn" data-act="walkin3">${ico("user-plus")}Register walk-in</button><button class="btn primary" data-act="gopage" data-p="book">${ico("calendar-plus")}Book appointment</button></div></div>
    <div class="grid g6 mb">${kpi("Today's appointments", st.total_today, "excluding cancelled")}${kpi("Waiting now", st.waiting, "checked in", true)}${kpi("In consultation", st.in_consult, "with a doctor")}${kpi("Completed", st.completed, `${st.no_show_rate}% no-show rate`)}${kpi("Open slots today", st.open_slots_today, "still bookable")}${kpi("Waitlist", st.waitlist, "patients waiting")}</div>
    <div><div class="card-h"><h3>Today's queue</h3><div class="search" style="width:240px"><span>${ico("search")}</span><input data-in="qsearch" value="${f.q}" placeholder="Patient, doctor or ref"></div></div>
    <div class="tabs">${[["up", "Scheduled"], ["now", "Waiting & in consultation"], ["done", "Finished"], ["all", "All"]].map(([k, l]) => html`<button class="tab ${f.tab === k ? "on" : ""}" data-act="qtab" data-k="${k}">${l}<span class="n">${sets[k].length}</span></button>`)}</div>
    <div id="qtable">${list.length ? html`${apptTable(list.slice(0, f.n))}${list.length > f.n ? html`<div class="center mt"><button class="btn" data-act="qmore">Show more (${list.length - f.n})</button></div>` : ""}` : html`<div class="card">${empty("clipboard", "Nothing in this view")}</div>`}</div></div>
    <div class="grid g3 mt"><div class="card"><div class="card-h"><h3>Patients per hour</h3></div><div class="bars">${st.hourly.map((h) => html`<div class="bcol ${h.hour === nowH ? "now" : ""}"><b>${h.count || ""}</b><i style="height:${Math.round((h.count / mx) * 100)}%"></i><span>${h.hour > 12 ? h.hour - 12 : h.hour}${h.hour >= 12 ? "p" : "a"}</span></div>`)}</div></div>
    <div class="card"><div class="card-h"><h3>Waitlist</h3><button class="btn sm ghost" data-act="gopage" data-p="waitlist">All</button></div>${wl.filter((w) => w.status === "waiting").slice(0, 4).map((w) => html`<div class="stat-line"><span>${w.patient_name}</span><span class="muted">${w.specialty_label}</span></div>`) || ""}${wl.some((w) => w.status === "waiting") ? "" : html`<div class="muted sm">Nobody waiting.</div>`}</div>
    <div class="card"><div class="card-h"><h3>Recent messages</h3></div>${notes.slice(0, 4).map((n) => html`<div class="stat-line" style="display:block"><span class="xs muted">${n.channel} · ${n.to}</span><div class="sm">${n.message.slice(0, 90)}${n.message.length > 90 ? "…" : ""}</div></div>`)}${notes.length ? "" : html`<div class="muted sm">No messages yet.</div>`}</div></div>`);
};
ACT.qtab = (el) => { S.filters.queue.tab = el.dataset.k; S.filters.queue.n = 15; render(); };
ACT.qmore = () => { S.filters.queue.n += 20; render(); };
let qTimer; ACT.qsearch = (el) => { S.filters.queue.q = el.value; clearTimeout(qTimer); qTimer = setTimeout(async () => { const pos = el.selectionStart; await render(); const i = $("[data-in=qsearch]"); i?.focus(); i?.setSelectionRange(pos, pos); }, 350); };
ACT.walkin3 = () => walkInModal((id) => { S.pid = id; LS.set("cp_pid", id); go("book"); });

/* ---------------- Schedule board */
PAGES.schedule = async (el, t) => {
  const f = S.filters.sch || (S.filters.sch = { day: S.boot.today, spec: "" });
  const r = await api(`/schedule?day=${f.day}&specialty=${f.spec}`); if (stale(t)) return;
  const shift = (n) => { const d = dObj(f.day); d.setDate(d.getDate() + n); return d.toISOString().slice(0, 10); };
  const cls = { confirmed: "taken", checked_in: "chk", in_consult: "cons", completed: "done", no_show: "ns", cancelled: "taken" };
  el.innerHTML = String(html`<div class="page-h"><div><h1>Schedule board</h1><p>Click a free time to book, or a booked time to manage it.</p></div>
    <div class="row wrap"><button class="btn icon" data-act="sday" data-v="${shift(-1)}" ${f.day <= S.boot.today ? "disabled" : ""} aria-label="Previous day">${ico("chev-left")}</button><input type="date" style="width:160px" value="${f.day}" min="${S.boot.today}" data-ch="sdate"><button class="btn icon" data-act="sday" data-v="${shift(1)}" aria-label="Next day">${ico("chev-right")}</button><button class="btn" data-act="sday" data-v="${S.boot.today}">Today</button>
    <select style="width:190px" data-ch="sspec"><option value="">All specialties</option>${S.boot.specialties.map((s) => html`<option value="${s.key}" ${s.key === f.spec ? "selected" : ""}>${s.label}</option>`)}</select></div></div>
    <div class="row wrap mb xs muted"><span class="chip">Free</span><span class="chip warn">Waiting</span><span class="chip info">In consultation</span><span class="chip ok">Completed</span><span class="chip bad">No-show</span><span>${fmtLong(f.day)}</span></div>
    <div class="col">${r.rows.map((x) => { const d = x.doctor, tot = x.slots.length, bk = x.slots.filter((s) => s.booked).length, pc = tot ? Math.round((bk / tot) * 100) : 0;
      return html`<div class="card tight"><div class="row">${avatar(d.name)}<div class="grow"><b>${d.name}</b> <span class="muted">· ${d.specialty_label} · Room ${d.room}</span><div class="xs muted">${tot ? d.hours : "Off today"}</div></div>
      ${tot ? html`<div style="width:130px"><div class="xs muted" style="text-align:right">${bk}/${tot} booked</div><div class="meter ${pc > 85 ? "full" : pc > 65 ? "hot" : ""}"><i style="width:${pc}%"></i></div></div>` : ""}</div>
      ${tot ? html`<div class="slots mt-s">${x.slots.map((s) => s.booked ? html`<button class="slot ${cls[s.status] || "taken"}" title="${s.patient}" data-act="slotappt" data-id="${s.appt_id}">${fmtTime(s.time)} · ${s.patient.split(" ")[0]}</button>` : html`<button class="slot ${s.past ? "past" : ""}" ${s.past ? "disabled" : ""} data-act="slotbook" data-id="${s.id}" data-d="${d.id}" data-day="${f.day}" data-t="${s.time}">${fmtTime(s.time)}</button>`)}</div>` : ""}</div>`; })}</div>`);
};
ACT.sday = (el) => { S.filters.sch.day = el.dataset.v; render(); };
ACT.sdate = (el) => { if (el.value) { S.filters.sch.day = el.value; render(); } };
ACT.sspec = (el) => { S.filters.sch.spec = el.value; render(); };
ACT.slotbook = (el) => { const d = S.boot.doctors.find((x) => x.id === +el.dataset.d); bookModal(slotInfo(d, { id: el.dataset.id, day: el.dataset.day, time: el.dataset.t })); };
ACT.slotappt = async (el) => {
  const rows = await api(`/appointments?day=${S.filters.sch.day}`), a = rows.find((x) => x.id === +el.dataset.id); if (!a) return;
  modal(html`<h3>${a.patient_name}</h3><div class="sm muted">${a.ref} · ${a.patient_phone}</div><dl class="kv mt"><dt>Doctor</dt><dd>${a.doctor}</dd><dt>When</dt><dd>${fmtDay(a.day)}, ${fmtTime(a.time)}</dd><dt>Reason</dt><dd>${a.reason || "Not given"}</dd><dt>Status</dt><dd>${statusChip(a.status)}</dd></dl><div class="acts" style="justify-content:space-between"><div>${rowActions(a)}</div><button class="btn ghost" data-act="modal-bg-x">Close</button></div>`, true);
};

/* ---------------- Appointments (front desk) */
async function adminAppts(el, t) {
  const f = S.filters.aa || (S.filters.aa = { day: "", status: "all", spec: "", q: "" });
  const rows = await api(`/appointments?scope=all&${new URLSearchParams({ day: f.day, status: f.status, specialty: f.spec, q: f.q, upcoming: f.day ? "" : "1" })}`); if (stale(t)) return;
  el.innerHTML = String(html`<div class="page-h"><div><h1>Appointments</h1><p>${rows.length} appointments${f.day ? " on " + fmtDay(f.day) : " from today onwards"}</p></div><button class="btn primary" data-act="gopage" data-p="book">${ico("plus")}Book</button></div>
    <div class="card tight row wrap"><div class="search grow" style="min-width:200px"><span>${ico("search")}</span><input value="${f.q}" placeholder="Patient, doctor or reference" data-ch="aaq"></div><input type="date" style="width:160px" value="${f.day}" data-ch="aaday" aria-label="Date">
    <select style="width:170px" data-ch="aast">${[["all", "All statuses"], ["confirmed", "Scheduled"], ["checked_in", "Waiting"], ["in_consult", "In consultation"], ["completed", "Completed"], ["no_show", "No-show"], ["cancelled", "Cancelled"]].map(([k, l]) => html`<option value="${k}" ${f.status === k ? "selected" : ""}>${l}</option>`)}</select>
    <select style="width:180px" data-ch="aasp"><option value="">All specialties</option>${S.boot.specialties.map((s) => html`<option value="${s.key}" ${s.key === f.spec ? "selected" : ""}>${s.label}</option>`)}</select></div>
    <div class="mt">${rows.length ? apptTable(rows.slice(0, 80), true) : html`<div class="card">${empty("calendar", "No appointments match")}</div>`}${rows.length > 80 ? html`<p class="sm muted mt-s">Showing the first 80. Narrow the filters to see more.</p>` : ""}</div>`);
}
ACT.aaq = (el) => { S.filters.aa.q = el.value; render(); }; ACT.aaday = (el) => { S.filters.aa.day = el.value; render(); };
ACT.aast = (el) => { S.filters.aa.status = el.value; render(); }; ACT.aasp = (el) => { S.filters.aa.spec = el.value; render(); };

/* ---------------- Patients */
PAGES.patients = async (el, t) => {
  const f = S.filters.pt || (S.filters.pt = { q: "", status: "all" });
  const rows = await api(`/patients?${new URLSearchParams(f)}`); if (stale(t)) return;
  el.innerHTML = String(html`<div class="page-h"><div><h1>Patients</h1><p>${rows.length} records</p></div><button class="btn primary" data-act="walkin4">${ico("user-plus")}Register patient</button></div>
    <div class="card tight row wrap"><div class="search grow"><span>${ico("search")}</span><input value="${f.q}" placeholder="Search by name, number or phone" data-ch="ptq"></div>
    <select style="width:170px" data-ch="ptst">${[["all", "All"], ["active", "Active"], ["deactivated", "Deactivated"]].map(([k, l]) => html`<option value="${k}" ${f.status === k ? "selected" : ""}>${l}</option>`)}</select></div>
    <div class="table-wrap mt"><table><thead><tr><th>Patient</th><th>Phone</th><th>Age</th><th>Visits</th><th>Upcoming</th><th>Last visit</th><th>Status</th><th></th></tr></thead><tbody>${rows.slice(0, 100).map((p) => html`<tr><td><div class="row gap-s">${avatar(p.name, "sm")}<div><div class="b">${p.name}</div><div class="xs muted">#${p.id}${p.gender ? " · " + p.gender : ""}</div></div></div></td><td>${p.phone_masked}</td><td>${p.age ?? "-"}</td><td>${p.visits}</td><td>${p.upcoming}</td><td>${p.last_visit ? fmtDay(p.last_visit, false) : "-"}</td>
      <td>${p.status === "deactivated" ? html`<span class="chip bad">Deactivated</span>` : html`<span class="chip ok">Active</span>`}</td><td><div class="row gap-s" style="justify-content:flex-end"><button class="btn sm" data-act="ptview" data-id="${p.id}">Details</button><button class="btn sm" data-act="ptbook" data-id="${p.id}" ${p.status === "deactivated" ? "disabled" : ""}>Book</button>
      <button class="btn sm ghost ${p.status === "deactivated" ? "" : "danger"}" data-act="ptstatus" data-id="${p.id}" data-s="${p.status === "deactivated" ? "active" : "deactivated"}">${p.status === "deactivated" ? "Reactivate" : "Deactivate"}</button></div></td></tr>`)}</tbody></table></div>`);
};
ACT.ptq = (el) => { S.filters.pt.q = el.value; render(); }; ACT.ptst = (el) => { S.filters.pt.status = el.value; render(); };
ACT.walkin4 = () => walkInModal(() => { api("/bootstrap").then((b) => { S.boot = b; render(); }); });
ACT.ptbook = (el) => { S.pid = +el.dataset.id; LS.set("cp_pid", S.pid); S.thread = []; go("book"); };
ACT.ptstatus = async (el) => { const r = await api(`/patients/${el.dataset.id}/status`, { body: { status: el.dataset.s } }); const p = S.boot.patients.find((x) => x.id === +el.dataset.id); if (p) p.status = el.dataset.s; toast(r.cancelled ? `Deactivated, ${r.cancelled} future appointment(s) cancelled` : "Status updated"); render(); };
ACT.ptview = async (el) => {
  const d = await api(`/patients/${el.dataset.id}`), p = d.patient;
  modal(html`<h3>${p.name} <span class="muted b" style="font-weight:500">#${p.id}</span></h3><div class="sm muted">${p.phone_masked} · ${p.age ? p.age + " yrs" : "age not recorded"} · ${p.gender || "gender not recorded"}</div>
    <div class="field mt"><label class="f" for="pnotes">Front-desk notes</label><textarea id="pnotes" rows="2">${p.notes || ""}</textarea></div><button class="btn sm" data-act="savenotes" data-id="${p.id}">Save notes</button>
    <h4 class="mt">Appointments</h4><div class="col mt-s">${d.appointments.length ? d.appointments.slice().reverse().slice(0, 6).map((a) => html`<div class="stat-line"><span>${fmtDay(a.day, false)} ${fmtTime(a.time)} · ${a.doctor}</span>${statusChip(a.status)}</div>`) : html`<div class="muted sm">None yet.</div>`}</div>
    ${d.memory.preferred_doctor ? html`<div class="note mt">Preferred doctor: <b>${d.memory.preferred_doctor}</b></div>` : ""}<div class="acts"><button class="btn primary" data-act="modal-bg-x">Close</button></div>`, true);
};
ACT.savenotes = async (el) => { await api(`/patients/${el.dataset.id}/update`, { body: { notes: $("#pnotes").value } }); toast("Notes saved"); };

/* ---------------- Waitlist */
PAGES.waitlist = async (el, t) => {
  const rows = await api("/waitlist"); if (stale(t)) return;
  el.innerHTML = String(html`<div class="page-h"><div><h1>Waitlist</h1><p>When a slot frees up, the first matching patient is booked automatically and messaged.</p></div></div>
    ${rows.length ? html`<div class="table-wrap"><table><thead><tr><th>Patient</th><th>Specialty</th><th>From day</th><th>Joined</th><th>Status</th><th></th></tr></thead><tbody>${rows.map((w) => html`<tr><td class="b">${w.patient_name}</td><td>${w.specialty_label}</td><td>${fmtDay(w.day)}</td><td class="muted">${w.created.slice(11, 16)}</td><td>${w.status === "filled" ? html`<span class="chip ok">Booked automatically</span>` : html`<span class="chip warn">Waiting</span>`}</td><td style="text-align:right">${w.status === "waiting" ? html`<button class="btn sm" data-act="wlremove" data-id="${w.id}">Remove</button>` : ""}</td></tr>`)}</tbody></table></div>` : html`<div class="card">${empty("hourglass", "The waitlist is empty", "Patients join automatically when no slot matches their request.")}</div>`}`);
};

/* ---------------- Analytics */
PAGES.analytics = async (el, t) => {
  const st = await api("/stats"); if (stale(t)) return;
  const mx = Math.max(1, ...st.per_day.map((d) => d.booked)), tone = (p) => (p > 85 ? "full" : p > 65 ? "hot" : "");
  el.innerHTML = String(html`<div class="page-h"><div><h1>Analytics</h1><p>Live from today's hospital data</p></div></div>
    <div class="grid g4 mb">${kpi("Fees collected today", money(st.revenue_today), "completed consultations")}${kpi("No-show rate", st.no_show_rate + "%", "of finished visits")}${kpi("Doctors", st.counts.doctors, st.counts.specialties + " specialties")}${kpi("Patients on record", st.counts.patients, st.counts.appointments + " appointments")}</div>
    <div class="grid g2"><div class="card"><div class="card-h"><h3>Appointments, next 7 days</h3></div><div class="bars">${st.per_day.map((d, i) => html`<div class="bcol ${i === 0 ? "now" : ""}"><b>${d.booked}</b><i style="height:${Math.round((d.booked / mx) * 100)}%"></i><span>${fmtDay(d.day, false).split(" ")[0]}</span></div>`)}</div></div>
    <div class="card"><div class="card-h"><h3>Today by status</h3></div>${Object.entries(st.by_status).map(([k, v]) => html`<div class="stat-line"><span>${statusChip(k)}</span><b>${v}</b></div>`)}</div>
    <div class="card"><div class="card-h"><h3>Specialty load, next 7 days</h3></div>${st.by_specialty.map((s) => html`<div class="hbar"><span>${s.label}</span><div class="meter ${tone(s.pct)}"><i style="width:${s.pct}%"></i></div><b>${s.pct}%</b></div>`)}</div>
    <div class="card"><div class="card-h"><h3>Busiest doctors</h3></div>${st.doctors.map((s) => html`<div class="hbar"><span>${s.doctor}</span><div class="meter ${tone(s.pct)}"><i style="width:${s.pct}%"></i></div><b>${s.pct}%</b></div>`)}</div></div>`);
};

/* ---------------- Agent activity */
PAGES.agents = async (el, t) => {
  const tab = S.filters.agtab || "runs", runs = tab === "runs" ? await api("/agents/runs") : []; if (stale(t)) return;
  const body = tab === "runs" ? (runs.length ? html`<div class="col">${runs.map((r, i) => html`<details class="card tight"><summary style="cursor:pointer;list-style:none"><div class="row"><span class="chip ${r.outcome === "booked" || r.outcome === "awaiting_approval" ? "ok" : r.outcome === "waitlisted" ? "warn" : ""}">${r.outcome.replace("_", " ")}</span><div class="grow"><b>${r.text}</b><div class="xs muted">${r.patient} · ${r.at.slice(11, 19)}</div></div><span class="mono">${r.total_ms} ms</span></div></summary>
      <div class="mt">${r.steps.map((s) => html`<div class="stat-line"><span><b>${s.agent}</b> <span class="muted">${s.detail}</span></span><span class="mono">${s.ms} ms</span></div>`)}</div>${r.acl.length ? html`<div class="xs b muted mt">FIPA-ACL MESSAGES</div><div class="codebox mt-s">${r.acl.join("\n")}</div>` : ""}</details>`)}</div>` : html`<div class="card">${empty("sparkle", "No requests yet", "Run a booking and its trace appears here.")}</div>`)
    : tab === "team" ? html`<div class="card">${agentTimeline()}</div>`
    : html`<div class="card"><div class="card-h"><div><h3>System check</h3><p class="sm muted">15 scenarios run on an isolated copy with a fixed clock. Live data is not touched.</p></div><button class="btn primary" data-act="runcheck">${ico("flask")}Run checks</button></div><div id="checkres"></div></div>`;
  el.innerHTML = String(html`<div class="page-h"><div><h1>Agent activity</h1><p>What the agent team did for recent requests</p></div></div>
    <div class="tabs">${[["runs", "Recent runs"], ["team", "The agent team"], ["check", "System check"]].map(([k, l]) => html`<button class="tab ${tab === k ? "on" : ""}" data-act="agtab" data-k="${k}">${l}</button>`)}</div>${body}`);
};
ACT.agtab = (el) => { S.filters.agtab = el.dataset.k; render(); };
ACT.runcheck = async (el) => {
  el.disabled = true; $("#checkres").innerHTML = String(skeleton(2)); const r = await api("/admin/check", { body: {} }); el.disabled = false;
  $("#checkres").innerHTML = String(html`${alertBox(r.passed === r.total ? "ok" : "warn", `${r.passed} of ${r.total} scenarios passed`, "", r.passed === r.total ? "check-circle" : "alert")}<div class="table-wrap mt"><table><thead><tr><th>Scenario</th><th>Expected</th><th>Actual</th><th></th></tr></thead><tbody>${r.rows.map((x) => html`<tr><td class="b">${x.scenario}</td><td class="sm">${x.expected}</td><td class="sm">${x.actual}</td><td>${x.pass ? html`<span class="chip ok">Pass</span>` : html`<span class="chip bad">Fail</span>`}</td></tr>`)}</tbody></table></div>`);
};

/* ---------------- Settings */
PAGES.settings = async (el, t) => {
  const s = await api("/settings"); if (stale(t)) return; const L = s.llm;
  const hints = { groq: "console.groq.com (free)", gemini: "aistudio.google.com/apikey (free)", openrouter: "openrouter.ai/keys (free models)", pollinations: "works without a key" };
  const envs = { groq: "GROQ_API_KEY", gemini: "GEMINI_API_KEY", openrouter: "OPENROUTER_API_KEY", pollinations: "POLLINATIONS_API_KEY (optional)" };
  el.innerHTML = String(html`<div class="page-h"><div><h1>Settings</h1><p>AI routing and demo controls</p></div></div><div class="grid g2" style="align-items:start">
    <div class="card"><div class="card-h"><h3>AI providers</h3><label class="switch sm"><input type="checkbox" ${L.enabled ? "checked" : ""} data-ch="aiswitch"><span>AI assist</span></label></div>
    <p class="sm muted mb">The rules engine handles almost every request on its own. AI is only used when symptoms are ambiguous, tried in the order below. A failing provider is skipped for 60 seconds.</p>
    ${L.providers.map((p) => html`<div class="stat-line" style="display:block"><div class="row"><b>${p.label}</b><span class="chip ${p.active ? "ok" : ""}">${p.active ? "Active" : p.needs_key ? "No key" : "Off"}</span><span class="xs muted grow">${p.model}</span><button class="btn sm" data-act="aitest" data-p="${p.id}" ${p.active ? "" : "disabled"}>Test</button></div>
      <div class="xs muted mt-s">Set <span class="mono">${envs[p.id]}</span> · ${hints[p.id]}${p.last_error ? html` · <span style="color:var(--bad)">${p.last_error}</span>` : ""}</div><div class="xs mt-s" id="t-${p.id}"></div></div>`)}</div>
    <div class="col"><div class="card"><h3>Demo controls</h3><div class="mt"><label class="switch sm"><input type="checkbox" ${S.sim ? "checked" : ""} data-ch="toggle" data-k="sim"><span>Simulate a slot conflict on the next booking</span></label></div>
      <div class="mt"><label class="switch sm"><input type="checkbox" ${S.anim ? "checked" : ""} data-ch="toggle" data-k="anim"><span>Show agent steps slowly</span></label></div></div>
    <div class="card"><h3>Data</h3><p class="sm muted mt-s">Hospital data lives in memory and is rebuilt from a deterministic seed. No database is used. Time zone: ${s.tz}.</p><button class="btn danger mt" data-act="resetdata">${ico("refresh")}Reset demo data</button></div></div></div>`);
};
ACT.aiswitch = async (el) => { await api("/settings", { body: { enabled: el.checked } }); toast(el.checked ? "AI assist on" : "AI assist off"); render(); };
ACT.aitest = async (el) => { const o = $("#t-" + el.dataset.p); o.textContent = "Testing…"; const r = await api("/settings/test", { body: { provider: el.dataset.p } }); o.innerHTML = String(r.ok ? html`<span style="color:var(--ok)">Working · ${r.ms} ms</span>` : html`<span style="color:var(--bad)">${r.error}</span>`); };
ACT.resetdata = async () => { await api("/admin/reset", { body: {} }); S.thread = []; S.boot = await api("/bootstrap"); toast("Demo data reset"); render(); };
