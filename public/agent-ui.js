/* Booking assistant: live agent pipeline, proposal, ticket + shared booking dialogs */
"use strict";
const AGENTS = [
  ["IntentAgent", "Understands your request", "Reads your message, applies the medical-advice safety guardrail and extracts the day, time and preferences.", "Always first"],
  ["DoctorSearchAgent", "Finds the right specialist", "Turns symptoms such as “chest pain” into a specialty using a symptom dictionary, similarity search and, if needed, a free AI model.", "When a specialty is not named"],
  ["AvailabilityAgent", "Scans the calendars", "Looks across every matching doctor's calendar and picks the day to negotiate on, widening the search a little when needed.", "After the specialty is known"],
  ["DoctorAgents", "One agent per doctor", "Each doctor has an autonomous agent that owns their calendar and answers a call for proposals with its earliest slot, or refuses.", "During the auction"],
  ["ManagerAgent", "Runs the auction", "Ranks the offers on time, your visit history and past feedback, awards the best one and tells the others they were not chosen.", "After the offers arrive"],
  ["BookingAgent", "Reserves the slot", "Reserves the slot in one atomic step and reads it back to verify, so a slot can never be double-booked.", "After you confirm"],
  ["RetryAgent", "Recovers from conflicts", "If a slot is taken or you decline, it offers the next best option, and falls back to the waitlist when nothing is left.", "On conflict or decline"],
  ["NotificationAgent", "Tells you the outcome", "Writes the confirmation or waitlist message and sends it to your phone, which is masked for privacy.", "Last step"],
];

/* ------------------------------------------------------------ thread rendering */
function stepRow(st, i) {
  const running = st.state === "running";
  return html`<div class="step ${st.state}"><div class="st-ic">${running ? raw('<div class="spin"></div>') : ico(st.state === "warn" ? "alert" : "check")}</div>
    <div><div class="st-a">${st.agent}</div><div class="st-t">${st.title}</div>${st.detail ? html`<div class="st-d">${st.detail}</div>` : ""}
    ${st.items?.length ? html`<div class="bidrows">${st.items.map((b, k) => html`<div class="bidrow" style="animation-delay:${k * 110}ms">${b.status === "propose" ? html`<span class="chip ok">Offer</span><b>${b.doctor}</b> ${fmtTime(b.time)}` : html`<span class="chip">Pass</span>${b.doctor} <span class="muted">${b.reason || ""}</span>`}</div>`)}</div>` : ""}</div>
    <div class="st-ms">${st.ms != null ? (st.ms < 1 ? "<1" : Math.round(st.ms)) + " ms" : ""}</div></div>`;
}
function pipeView(r, idx) {
  const pct = r.done ? 100 : Math.min(92, Math.round((r.steps.filter((s) => s.state !== "running").length / r.expected) * 100));
  const n = new Set(r.steps.map((s) => s.agent)).size;
  if (r.done && !r.open) return html`<div class="pipe mini"><div class="pipe-h" data-act="pipe" data-i="${idx}">${ico("check-circle")}Handled by ${n} agents${r.ms ? ` in ${(r.ms / 1000).toFixed(1)} s` : ""}<span class="sp">View steps ${ico("chev-down", "sm")}</span></div></div>`;
  return html`<div class="pipe"><div class="pipe-h" ${r.done ? raw(`data-act="pipe" data-i="${idx}" style="cursor:pointer"`) : ""}>${r.done ? ico("check-circle") : raw('<div class="spin"></div>')}${r.done ? "Agent team finished" : "Agent team at work"}<span class="sp">${r.done ? "Hide steps" : pct + "%"}</span></div>
    <div class="bar ${r.done ? "" : "run"}"><i style="width:${pct}%"></i></div><div class="steps">${r.steps.map(stepRow)}</div></div>`;
}
function propView(p, idx) {
  const b = p.bids[0], sel = p.sel || b.slot_id, selSlot = b.slots.find((s) => s.id === sel) || b.slots[0];
  const locked = p.locked;
  return html`${p.alert ? html`<div class="alert ${p.alert.level === "emergency" ? "bad" : "warn"}" style="max-width:640px">${ico("alert")}<div><b>${p.alert.headline}</b>${p.alert.advice}</div></div>` : ""}
  <div class="card prop" style="${locked ? "opacity:.55;pointer-events:none" : ""}"><div class="top">${avatar(b.doctor, "lg")}<div class="grow"><h3>${b.doctor}</h3><div class="sm muted">${b.specialty_label} · ${b.qualification}</div>
    <div class="facts-r" style="margin-top:6px"><span>${ico("star", "sm")}${b.rating}</span><span>${b.experience} yrs</span><span>${ico("globe", "sm")}${b.languages}</span></div></div><span class="chip pri">Best match</span></div>
    <div class="when"><div class="tile"><div class="l">Date</div><div class="v">${fmtDay(b.day)}</div></div><div class="tile"><div class="l">Time</div><div class="v">${fmtTime(selSlot.time)}</div></div>
    <div class="tile"><div class="l">Fee</div><div class="v">${money(b.fee)}</div></div></div>
    <div class="note">${b.why}</div>
    <div class="mt"><div class="xs b muted" style="margin-bottom:6px">OTHER TIMES WITH ${b.doctor.toUpperCase()}</div><div class="slots">${b.slots.map((s) => html`<button class="slot ${s.id === selSlot.id ? "on" : ""}" data-act="pickslot" data-i="${idx}" data-id="${s.id}">${fmtTime(s.time)}</button>`)}</div></div>
    <div class="row mt wrap"><button class="btn primary lg" data-act="approve" data-i="${idx}">${ico("check")}Confirm ${fmtTime(selSlot.time)}</button><button class="btn lg" data-act="reject" data-i="${idx}">Show another doctor</button>
      <span class="xs muted right">Room ${b.room}</span></div>
    ${p.bids.length > 1 ? html`<div class="others"><div class="xs b muted">OTHER DOCTORS CONSIDERED</div>${p.bids.slice(1, 4).map((o, k) => html`<div class="other">${avatar(o.doctor, "sm")}<div class="grow"><b>${o.doctor}</b> <span class="muted">${fmtTime(o.time)} · ${money(o.fee)}</span></div><button class="btn sm" data-act="pickbid" data-i="${idx}" data-k="${k + 1}">Choose</button></div>`)}</div>` : ""}</div>`;
}
function ticketView(t) {
  const a = t.appt;
  return html`<div class="card ticket"><div class="ok-h"><div class="okc">${ico("check")}</div><div class="grow"><h3>Appointment confirmed</h3><div class="sm muted">${t.message ? "A confirmation message has been sent." : ""}</div></div><span class="ref">${a.ref}</span></div>
    <dl class="kv"><dt>Doctor</dt><dd>${a.doctor} · ${a.specialty_label}</dd><dt>When</dt><dd>${fmtLong(a.day)} at ${fmtTime(a.time)}</dd><dt>Where</dt><dd>Room ${a.room}, CarePath Hospital</dd><dt>Patient</dt><dd>${a.patient_name}</dd><dt>Fee</dt><dd>${money(a.fee)} (pay at the front desk)</dd></dl>
    <div class="note mt">Please arrive 10 minutes early and bring a photo ID. Show the reference ${a.ref} at the front desk to check in.</div>
    <div class="row mt wrap"><button class="btn" data-act="ics" data-id="${a.id}">${ico("download")}Add to calendar</button><button class="btn" data-act="print" data-id="${a.id}">${ico("printer")}Print slip</button><button class="btn ghost" data-act="again">Book another</button></div></div>`;
}
function itemView(it, i) {
  switch (it.t) {
    case "user": return html`<div class="bubble user">${it.text}</div>`;
    case "bot": return html`<div class="bubble bot">${it.text}${it.suggestions ? html`<div class="hints">${it.suggestions.map((s) => html`<button class="chipbtn" data-act="say" data-v="${s}">${s}</button>`)}</div>` : ""}</div>`;
    case "run": return pipeView(it, i);
    case "prop": return propView(it, i);
    case "ticket": return ticketView(it);
    case "alert": return html`<div class="alert ${it.alert.level === "emergency" ? "bad" : "warn"}" style="max-width:640px">${ico("alert")}<div><b>${it.alert.headline}</b>${it.alert.advice}</div></div>`;
    default: return "";
  }
}
function hello() {
  const specs = S.boot.specialties;
  return html`<div class="hello"><h1>${isAdmin() ? "Book for a patient" : `${greeting()}, ${S.user.name.split(" ")[0]}`}</h1>
    <p>${isAdmin() ? "Type the patient's request the way they said it. The agent team does the rest." : "Tell us what you need in your own words. We will find the right doctor and the best time."}</p>
    <div class="xs b muted" style="margin-bottom:8px">TRY ASKING</div><div class="hints" style="margin:0 0 22px">${S.boot.suggestions.map((s) => html`<button class="chipbtn" data-act="say" data-v="${s}">${ico("sparkle", "sm")}${s}</button>`)}</div>
    <div class="xs b muted" style="margin-bottom:8px">OR CHOOSE A SPECIALTY</div><div class="spec-grid">${specs.map((s) => html`<button class="chipbtn" data-act="say" data-v="I need a ${s.label} appointment">${s.label}</button>`)}</div></div>`;
}
function renderThread(scroll = true) {
  const t = $("#thread"); if (!t) return;
  t.innerHTML = String(html`${S.thread.length ? S.thread.map(itemView) : hello()}`);
  if (scroll && S.thread.length) requestAnimationFrame(() => $(".composer")?.scrollIntoView({ block: "end", behavior: "smooth" }));
}

/* ------------------------------------------------------------ running the agents */
async function playRun(run, starter) {
  run.t0 = Date.now();
  const q = []; let finished = false, wake = null, result = null;
  const push = (ev) => { q.push(ev); wake && wake(); };
  starter(push).catch((e) => push({ type: "result", outcome: "error", reply: e.message, steps: [] })).finally(() => { finished = true; wake && wake(); });
  for (;;) {
    if (!q.length) { if (finished) break; await new Promise((r) => (wake = r)); wake = null; continue; }
    const ev = q.shift();
    if (ev.type === "step") {
      const i = run.steps.findIndex((s) => s.id === ev.id); if (i >= 0) run.steps[i] = ev; else run.steps.push(ev);
      renderThread();
      if (S.anim) await sleep(ev.state === "running" ? 330 : 150 + (ev.items?.length || 0) * 110);
    } else if (ev.type === "result") result = ev;
  }
  run.done = true; run.ms = Date.now() - run.t0; run.open = false; return result;
}
function handleResult(r) {
  if (!r) return;
  if (r.outcome !== "need_info") S.prior = null;
  if (r.outcome === "awaiting_approval") {
    S.thread.push({ t: "bot", text: r.reply });
    S.thread.push({ t: "prop", bids: r.bids, intent: r.intent, alert: r.alert, sel: null });
  } else if (r.outcome === "booked") S.thread.push({ t: "ticket", appt: r.appointment, message: r.message });
  else if (r.outcome === "need_info") S.thread.push({ t: "bot", text: r.reply, suggestions: r.suggestions });
  else { if (r.alert) S.thread.push({ t: "alert", alert: r.alert }); S.thread.push({ t: "bot", text: r.reply }); }
  renderThread();
}
async function say(text) {
  text = text.trim(); if (!text || S.busy) return;
  if (isAdmin() && !S.pid) return toast("Choose a patient first", true);
  S.busy = true; S.thread.push({ t: "user", text });
  const run = { t: "run", steps: [], done: false, expected: 5 }; S.thread.push(run); renderThread(); setBtn();
  const prior = S.prior; if (prior) S.prior = prior + " " + text; else S.prior = text;
  const res = await playRun(run, (push) => apiStream("/agent/request", { text, prior_text: prior, patient_id: S.pid, simulate_conflict: S.sim, window: S.win }, push));
  if (res?.outcome === "need_info") S.prior = S.prior; handleResult(res); S.busy = false; setBtn();
}
async function decide(action, idx) {
  if (S.busy) return; const p = S.thread[idx]; if (!p || p.locked) return;
  S.busy = true; p.locked = true; if (p.sel) { /* keep */ }
  const run = { t: "run", steps: [], done: false, expected: action === "approve" ? 2 : 1 }; S.thread.push(run); renderThread(); setBtn();
  const res = await playRun(run, (push) => apiStream("/agent/decide", { action, bids: p.bids, intent: p.intent, slot_id: p.sel, patient_id: S.pid, simulate_conflict: S.sim, window: S.win }, push));
  handleResult(res); S.busy = false; setBtn();
  if (res?.outcome === "booked") { refreshBell(); try { S.boot = { ...S.boot, ...(await api("/bootstrap")) }; } catch { /* ignore */ } }
}
const setBtn = () => { const b = $("#sendbtn"); if (b) b.disabled = S.busy; };
ACT.say = (el) => say(el.dataset.v);
ACT.send = () => { const i = $("#msg"); const v = i.value; i.value = ""; say(v); };
ACT.pipe = (el) => { const r = S.thread[+el.dataset.i]; r.open = !r.open; renderThread(false); };
ACT.pickslot = (el) => { S.thread[+el.dataset.i].sel = el.dataset.id; renderThread(false); };
ACT.pickbid = (el) => { const p = S.thread[+el.dataset.i], k = +el.dataset.k; const [b] = p.bids.splice(k, 1); p.bids.unshift(b); p.sel = null; renderThread(false); };
ACT.approve = (el) => decide("approve", +el.dataset.i);
ACT.reject = (el) => decide("reject", +el.dataset.i);
ACT.again = () => { S.thread = []; S.prior = null; renderThread(false); window.scrollTo(0, 0); };
ACT.clearchat = () => { S.thread = []; S.prior = null; renderThread(false); };
ACT.toggle = (el) => { const k = el.dataset.k; S[k] = el.checked; LS.set("cp_" + k, el.checked ? "1" : "0"); };
ACT.win = (el) => { S.win = +el.value; $("#wv").textContent = el.value; };

PAGES.book = async (el) => {
  if (isAdmin() && (!S.pid || !S.boot.patients.some((p) => p.id === S.pid))) S.pid = S.boot.patients[0]?.id;
  const patient = isAdmin() ? S.boot.patients.find((p) => p.id === S.pid) : null;
  const prof = S.boot.profile, next = prof?.next;
  el.innerHTML = String(html`<div class="book"><div class="thread-wrap"><div class="thread" id="thread"></div>
    <div class="composer"><form data-form="send"><input id="msg" autocomplete="off" placeholder="e.g. “knee pain, Saturday morning” or “Dr. Rao tomorrow”" aria-label="Describe what you need"><button class="btn primary" id="sendbtn" ${S.busy ? "disabled" : ""}>${ico("send")}Send</button></form></div></div>
    <aside class="rail col">${isAdmin() ? html`<div class="card tight"><div class="xs b muted">BOOKING FOR</div><div class="row mt-s">${avatar(patient?.name || "?")}<div class="grow"><div class="b">${patient?.name}</div><div class="xs muted">#${patient?.id} · ${patient?.phone}</div></div></div>
      <div class="row mt-s"><button class="btn sm grow" data-act="changepat">Change</button><button class="btn sm grow" data-act="walkin">${ico("user-plus", "sm")}Walk-in</button></div></div>` :
      html`<div class="card tight"><div class="xs b muted">YOUR PREFERENCE</div><div class="sm mt-s">${prof?.memory?.preferred_doctor ? html`Preferred doctor <b>${prof.memory.preferred_doctor}</b>. Offers inside a 60 minute window are ranked in their favour.` : "The more you book, the better we rank doctors for you."}</div></div>`}
      <div class="card tight"><div class="xs b muted">HOW IT WORKS</div><div class="sm mt-s">Say what you need. Eight agents find the specialist, ask each doctor for a slot and pick the best one. You always confirm before anything is booked.</div></div>
      <div class="card tight"><label class="switch sm"><input type="checkbox" ${S.anim ? "checked" : ""} data-ch="toggle" data-k="anim"><span>Show agent steps slowly</span></label>
      ${isAdmin() ? html`<div class="mt"><label class="switch sm"><input type="checkbox" ${S.sim ? "checked" : ""} data-ch="toggle" data-k="sim"><span>Simulate a slot conflict</span></label><div class="xs muted mt-s">Demo: another patient grabs the slot first, so you can watch the RetryAgent recover.</div>
      <label class="f mt">Memory window: <b id="wv">${S.win}</b> min</label><input type="range" min="0" max="180" step="15" value="${S.win}" data-in="win" style="height:20px;padding:0"></div>` : ""}
      <button class="btn ghost sm mt-s" data-act="clearchat">Clear conversation</button></div></aside></div>`);
  renderThread(false); $("#msg").focus();
  if (S.pending) { const t = S.pending; S.pending = null; say(t); }
};

/* ------------------------------------------------------------ shared dialogs */
function patientRows(q) {
  const ql = (q || "").toLowerCase(); return S.boot.patients.filter((p) => !ql || `${p.name} ${p.id} ${p.phone}`.toLowerCase().includes(ql)).slice(0, 8);
}
function chooserBody(q) {
  return html`${patientRows(q).map((p) => html`<div class="pick" data-act="pickp" data-id="${p.id}">${avatar(p.name, "sm")}<div class="grow"><div class="b sm">${p.name}</div><div class="xs muted">#${p.id} · ${p.phone}</div></div>${p.status === "deactivated" ? html`<span class="chip bad">Deactivated</span>` : ""}</div>`)}`;
}
let chooserCb = null;
function choosePatient(cb) {
  chooserCb = cb;
  modal(html`<h3>Choose a patient</h3><div class="search mt-s"><span>${ico("search")}</span><input data-in="pickq" placeholder="Search by name, number or phone" autocomplete="off"></div><div class="pick-list" id="plist">${chooserBody("")}</div>
    <div class="acts"><button class="btn" data-act="walkin2">${ico("user-plus")}Register new walk-in</button><button class="btn ghost" data-act="modal-bg-x">Cancel</button></div>`);
}
ACT["modal-bg-x"] = () => modal("");
ACT.pickq = (el) => { $("#plist").innerHTML = String(chooserBody(el.value)); };
ACT.pickp = (el) => { const id = +el.dataset.id; modal(""); chooserCb && chooserCb(id); };
ACT.changepat = () => choosePatient((id) => { S.pid = id; LS.set("cp_pid", id); S.thread = []; S.prior = null; render(); });
function walkInModal(cb) {
  chooserCb = cb;
  modal(html`<h3>Register walk-in patient</h3><p class="sm muted mb">Creates the record instantly.</p><div id="werr"></div><form data-form="savewalkin">
    <div class="field"><label class="f" for="wn">Full name *</label><input id="wn" required minlength="2"></div>
    <div class="row"><div class="field grow"><label class="f" for="wp">Phone</label><input id="wp" inputmode="numeric" placeholder="10 digits"></div><div class="field" style="width:90px"><label class="f" for="wa">Age</label><input id="wa" type="number" min="0" max="120"></div>
    <div class="field" style="width:130px"><label class="f" for="wg">Gender</label><select id="wg"><option value="">Not stated</option><option>Female</option><option>Male</option><option>Other</option></select></div></div>
    <div class="field"><label class="f" for="wt">Notes</label><input id="wt" placeholder="Allergies, accessibility needs, etc."></div>
    <div class="acts"><button type="button" class="btn ghost" data-act="modal-bg-x">Cancel</button><button class="btn primary">Save patient</button></div></form>`);
}
ACT.walkin = () => walkInModal((id) => { S.pid = id; LS.set("cp_pid", id); S.thread = []; render(); });
ACT.walkin2 = () => walkInModal(chooserCb);
ACT.savewalkin = async () => {
  try {
    const r = await api("/patients/new", { body: { name: $("#wn").value, phone: $("#wp").value, age: $("#wa").value, gender: $("#wg").value, notes: $("#wt").value } });
    const p = r.patient; if (!S.boot.patients.some((x) => x.id === p.id)) S.boot.patients.push({ id: p.id, name: p.name, phone: p.phone_masked, status: p.status });
    modal(""); toast(`${p.name} registered`); chooserCb && chooserCb(p.id);
  } catch (e) { $("#werr").innerHTML = String(alertBox("bad", "Could not save", e.message)); }
};

/* book a specific slot (doctor directory, schedule board, symptom guide) */
let BM = null;
function bookModal(slot, pid) {
  BM = { slot, pid: isAdmin() ? (pid || S.pid) : null };
  const p = isAdmin() ? S.boot.patients.find((x) => x.id === BM.pid) : null;
  modal(html`<h3>Confirm appointment</h3><div class="row mt" style="align-items:flex-start">${avatar(slot.doctor, "lg")}<div><div class="b">${slot.doctor}</div><div class="sm muted">${slot.specialty_label}</div><div class="b mt-s">${fmtDay(slot.day)}, ${fmtTime(slot.time)}</div></div></div>
    ${isAdmin() ? html`<div class="note mt row">${ico("user")}<div class="grow"><b>${p ? p.name : "No patient chosen"}</b></div><button class="btn sm" data-act="bm-pat">${p ? "Change" : "Choose patient"}</button></div>` : ""}
    <div class="field mt"><label class="f" for="bmr">Reason for visit (optional)</label><input id="bmr" placeholder="e.g. Follow-up, knee pain"></div>
    <div class="acts"><button class="btn ghost" data-act="modal-bg-x">Cancel</button><button class="btn primary" data-act="bm-ok" ${isAdmin() && !p ? "disabled" : ""}>Confirm booking</button></div>`);
}
ACT["bm-pat"] = () => choosePatient((id) => bookModal(BM.slot, id));
ACT["bm-ok"] = async () => {
  const reason = $("#bmr").value, b = $("[data-act=bm-ok]"); b.disabled = true;
  try { const r = await api("/appointments/new", { body: { slot_id: BM.slot.id, patient_id: BM.pid, reason } }); toast("Appointment booked"); showTicket(r.appointment); refreshBell(); render(); }
  catch (e) { b.disabled = false; toast(e.message, true); }
};
function showTicket(a) {
  modal(html`<div class="ticket-print"><div class="row"><div class="okc" style="width:40px;height:40px;border-radius:50%;background:var(--ok);color:#fff;display:grid;place-items:center">${ico("check")}</div><div class="grow"><h3>Appointment confirmed</h3><div class="sm muted">CarePath Hospital</div></div><span class="ref">${a.ref}</span></div>
    <dl class="kv mt"><dt>Patient</dt><dd>${a.patient_name}</dd><dt>Doctor</dt><dd>${a.doctor} · ${a.specialty_label}</dd><dt>When</dt><dd>${fmtLong(a.day)} at ${fmtTime(a.time)}</dd><dt>Room</dt><dd>${a.room}</dd><dt>Fee</dt><dd>${money(a.fee)}</dd></dl>
    <div class="note mt">Please arrive 10 minutes early with a photo ID.</div></div>
    <div class="acts no-print"><button class="btn" data-act="ics" data-id="${a.id}">${ico("download")}Add to calendar</button><button class="btn" onclick="window.print()">${ico("printer")}Print</button><button class="btn primary" data-act="modal-bg-x">Done</button></div>`);
}
ACT.print = async (el) => { const rows = await api(isAdmin() ? "/appointments?upcoming=1" : "/appointments"); const a = rows.find((x) => x.id === +el.dataset.id); if (a) { showTicket(a); setTimeout(() => window.print(), 250); } };
ACT.ics = async (el) => {
  const r = await api(`/appointments/${el.dataset.id}/ics`, { stream: true }); if (!r.ok) return toast("Could not create the calendar file", true);
  const u = URL.createObjectURL(await r.blob()), a = document.createElement("a"); a.href = u; a.download = `appointment-${el.dataset.id}.ics`; a.click(); URL.revokeObjectURL(u);
};

/* cancel + reschedule (shared by patient and front desk) */
ACT.cancel = (el) => modal(html`<h3>Cancel this appointment?</h3><p class="sm muted">The slot is released and offered to the waitlist.</p><div class="field mt"><label class="f" for="cr">Reason (optional)</label><input id="cr"></div>
  <div class="acts"><button class="btn ghost" data-act="modal-bg-x">Keep it</button><button class="btn danger" data-act="cancel-ok" data-id="${el.dataset.id}">Cancel appointment</button></div>`);
ACT["cancel-ok"] = async (el) => { const r = await api(`/appointments/${el.dataset.id}/cancel`, { body: { reason: $("#cr").value } }); modal(""); toast(r.waitlist_filled ? `Cancelled. Slot given to ${r.waitlist_filled.patient} from the waitlist` : "Appointment cancelled"); render(); };
ACT.resched = async (el) => {
  modal(html`<h3>Reschedule</h3><div class="muted mt">Finding open times…</div>`, true);
  const d = await api(`/appointments/${el.dataset.id}/alternatives`), a = d.appointment;
  const chips = (arr) => arr.map((s) => html`<button class="slot" data-act="resched-ok" data-aid="${a.id}" data-id="${s.id}">${fmtDay(s.day)} ${fmtTime(s.time)}</button>`);
  modal(html`<h3>Reschedule ${a.patient_name ? "for " + a.patient_name : ""}</h3><p class="sm muted">Currently ${fmtDay(a.day)} at ${fmtTime(a.time)} with ${a.doctor}. Pick a new time.</p>
    <div class="xs b muted mt">SAME DOCTOR · ${a.doctor.toUpperCase()}</div><div class="slots mt-s">${d.same_doctor.length ? chips(d.same_doctor) : html`<span class="muted sm">No open times</span>`}</div>
    ${d.other_doctors.map((o) => html`<div class="xs b muted mt">${o.name.toUpperCase()}</div><div class="slots mt-s">${chips(o.slots)}</div>`)}<div class="acts"><button class="btn ghost" data-act="modal-bg-x">Close</button></div>`, true);
};
ACT["resched-ok"] = async (el) => { const r = await api(`/appointments/${el.dataset.aid}/reschedule`, { body: { slot_id: el.dataset.id } }); modal(""); toast("Appointment rescheduled"); showTicket(r.appointment); render(); };
