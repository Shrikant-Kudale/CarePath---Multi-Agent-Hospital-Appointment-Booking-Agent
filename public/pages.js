/* Shared + patient pages */
"use strict";
const slotInfo = (d, s) => ({ id: s.id, doctor: d.name, specialty_label: d.specialty_label, day: s.day, time: s.time });

function apptCard(a, adminView = false) {
  const up = ["confirmed", "checked_in", "in_consult"].includes(a.status) && a.day >= S.boot.today;
  return html`<div class="card tight"><div class="row">${avatar(a.doctor || "Visit")}<div class="grow"><div class="b">${a.doctor} <span class="muted b" style="font-weight:500">· ${a.specialty_label}</span></div>
    <div class="sm muted">${fmtDay(a.day)}, ${fmtTime(a.time)}${a.room ? ` · Room ${a.room}` : ""}${a.reason ? ` · ${a.reason}` : ""}</div>${a.cancellation_reason ? html`<div class="xs muted">Reason: ${a.cancellation_reason}</div>` : ""}</div>
    <div class="col" style="align-items:flex-end;gap:8px">${statusChip(a.status)}<span class="mono muted">${a.ref}</span></div></div>
    ${up && a.status === "confirmed" ? html`<div class="row wrap mt-s"><button class="btn sm" data-act="ics" data-id="${a.id}">${ico("download", "sm")}Calendar</button><button class="btn sm" data-act="resched" data-id="${a.id}">Reschedule</button><button class="btn sm danger" data-act="cancel" data-id="${a.id}">Cancel</button></div>` : ""}</div>`;
}

/* ---------------- Home */
PAGES.home = async (el, t) => {
  const [appts, wl] = await Promise.all([api("/appointments"), api("/waitlist")]); if (stale(t)) return;
  const up = appts.filter((a) => ["confirmed", "checked_in", "in_consult"].includes(a.status) && a.day >= S.boot.today), past = appts.filter((a) => a.status === "completed").reverse();
  const next = up[0];
  el.innerHTML = String(html`<div class="page-h"><div><h1>${greeting()}, ${S.user.name.split(" ")[0]}</h1><p>How can we help you today?</p></div></div>
    <form class="card row wrap" data-form="homeask" style="padding:14px"><div class="search grow" style="min-width:220px"><span>${ico("sparkle")}</span><input id="ask" placeholder="Describe what you need, e.g. “headache and dizziness, tomorrow morning”" style="height:48px;font-size:15px"></div><button class="btn primary lg">Find a doctor ${ico("arrow-right")}</button></form>
    <div class="grid g3 mt"><div class="card tight"><div class="xs b muted">NEXT APPOINTMENT</div>${next ? html`<div class="b mt-s" style="font-size:18px">${fmtDay(next.day)}, ${fmtTime(next.time)}</div><div class="sm">${next.doctor} · ${next.specialty_label}</div><div class="sm muted">Room ${next.room} · ${next.ref}</div>` : html`<div class="mt-s muted">Nothing scheduled.</div><button class="btn sm mt-s" data-act="gopage" data-p="book">Book now</button>`}</div>
      <div class="card tight"><div class="xs b muted">UPCOMING</div><div class="b mt-s" style="font-size:26px">${up.length}</div><div class="sm muted">${wl.filter((w) => w.status === "waiting").length} on waitlist</div></div>
      <div class="card tight"><div class="xs b muted">COMPLETED VISITS</div><div class="b mt-s" style="font-size:26px">${past.length}</div><div class="sm muted">${past[0] ? "Last: " + fmtDay(past[0].day, false) : "No visits yet"}</div></div></div>
    <div class="split mt"><div><div class="card-h"><h3>Upcoming appointments</h3><button class="btn sm ghost" data-act="gopage" data-p="appts">View all ${ico("chev-right", "sm")}</button></div><div class="col">${up.length ? up.slice(0, 3).map((a) => apptCard(a)) : html`<div class="card">${empty("calendar", "No upcoming appointments", "Book one in a few seconds.")}</div>`}</div></div>
    <div><div class="card-h"><h3>Book again</h3></div><div class="col">${past.length ? [...new Map(past.map((a) => [a.doctor, a])).values()].slice(0, 3).map((a) => html`<div class="card tight row">${avatar(a.doctor, "sm")}<div class="grow"><div class="b sm">${a.doctor}</div><div class="xs muted">${a.specialty_label}</div></div><button class="btn sm" data-act="rebook" data-v="${a.doctor}">Book</button></div>`) : html`<div class="muted sm">Past doctors appear here.</div>`}</div></div></div>`);
};
ACT.gopage = (el) => go(el.dataset.p);
ACT.homeask = () => { const v = $("#ask").value.trim(); if (!v) return; S.pending = v; S.thread = []; go("book"); };
ACT.rebook = (el) => { S.pending = `Book ${el.dataset.v} as soon as possible`; S.thread = []; go("book"); };

/* ---------------- Doctors */
PAGES.doctors = async (el, t) => {
  const f = S.filters.doc || (S.filters.doc = { spec: "", q: "", gender: "" });
  const qs = new URLSearchParams({ specialty: f.spec, q: f.q, gender: f.gender }).toString();
  const docs = await api("/doctors?" + qs); if (stale(t)) return;
  el.innerHTML = String(html`<div class="page-h"><div><h1>Find a doctor</h1><p>${docs.length} doctors, sorted by who can see you soonest.</p></div></div>
    <div class="card tight row wrap"><div class="search grow" style="min-width:220px"><span>${ico("search")}</span><input id="dq" value="${f.q}" placeholder="Search by name or specialty" data-ch="docq"></div>
    <select style="width:200px" data-ch="docspec"><option value="">All specialties</option>${S.boot.specialties.map((s) => html`<option value="${s.key}" ${s.key === f.spec ? "selected" : ""}>${s.label}</option>`)}</select>
    <select style="width:140px" data-ch="docgender"><option value="">Any gender</option><option value="F" ${f.gender === "F" ? "selected" : ""}>Female</option><option value="M" ${f.gender === "M" ? "selected" : ""}>Male</option></select></div>
    <div class="grid g3 mt">${docs.length ? docs.map((d) => html`<div class="card dcard"><div class="row">${avatar(d.name, "lg")}<div class="grow"><h3>${d.name}</h3><div class="sm muted">${d.specialty_label}</div><div class="xs muted">${d.qualification}</div></div></div>
      <div class="meta"><span>${ico("star", "sm")}${d.rating}</span><span>${d.experience} yrs</span><span>${ico("door", "sm")}${d.room}</span><span>${money(d.fee)}</span></div><div class="meta"><span>${ico("globe", "sm")}${d.languages}</span></div><div class="meta"><span>${ico("clock", "sm")}${d.hours}</span></div>
      <div class="xs b muted">NEXT AVAILABLE</div><div class="slots">${d.next.length ? d.next.map((s) => html`<button class="slot" data-act="docslot" data-d="${d.id}" data-s="${s.id}" data-day="${s.day}" data-t="${s.time}">${fmtDay(s.day)} ${fmtTime(s.time)}</button>`) : html`<span class="muted sm">No openings soon</span>`}</div>
      <button class="btn sm" data-act="alltimes" data-d="${d.id}">All times</button></div>`) : html`<div class="card" style="grid-column:1/-1">${empty("search", "No doctors match", "Try clearing a filter.")}</div>`}</div>`);
};
ACT.docq = (el) => { S.filters.doc.q = el.value; render(); };
ACT.docspec = (el) => { S.filters.doc.spec = el.value; render(); };
ACT.docgender = (el) => { S.filters.doc.gender = el.value; render(); };
const docCache = {};
ACT.docslot = async (el) => { const d = S.boot.doctors.find((x) => x.id === +el.dataset.d); bookModal(slotInfo(d, { id: el.dataset.s, day: el.dataset.day, time: el.dataset.t })); };
ACT.alltimes = async (el) => openTimes(+el.dataset.d, null);
async function openTimes(did, day) {
  const r = await api(`/doctors/${did}/slots?day=${day || S.boot.today}`), d = r.doctor;
  modal(html`<h3>${d.name}</h3><div class="sm muted">${d.specialty_label} · ${d.hours}</div><div class="daystrip mt">${r.days.map((x) => html`<div class="day ${x.day === r.day ? "on" : ""} ${x.open ? "" : "none"}" data-act="timesday" data-d="${d.id}" data-day="${x.day}">${fmtDay(x.day, false).split(" ")[0]}<b style="display:block">${x.day.slice(8)}</b><small>${x.open} open</small></div>`)}</div>
    <div class="slots mt">${r.slots.length ? r.slots.map((s) => html`<button class="slot" data-act="docslot" data-d="${d.id}" data-s="${s.id}" data-day="${s.day}" data-t="${s.time}">${fmtTime(s.time)}</button>`) : html`<span class="muted">No open times on this day.</span>`}</div>
    <div class="acts"><button class="btn ghost" data-act="modal-bg-x">Close</button></div>`, true);
}
ACT.timesday = (el) => openTimes(+el.dataset.d, el.dataset.day);

/* ---------------- Symptom guide */
PAGES.symptoms = async (el) => {
  el.innerHTML = String(html`<div class="page-h"><div><h1>Symptom guide</h1><p>Describe how you feel and we will point you to the right type of doctor.</p></div></div>
    <div class="split"><div><form class="card" data-form="triage"><label class="f" for="sy">What are you experiencing?</label><textarea id="sy" rows="3" placeholder="e.g. burning pain while urinating for two days, with mild fever"></textarea>
    <div class="row wrap mt-s">${["knee pain after running", "blurred vision and eye strain", "feeling anxious and cannot sleep", "child with cough and fever", "heartburn after meals"].map((s) => html`<button type="button" class="chipbtn" data-act="symex" data-v="${s}">${s}</button>`)}</div>
    <button class="btn primary mt">${ico("search")}Find the right doctor</button></form><div id="tri" class="mt"></div></div>
    <aside>${alertBox("info", "This is a guide, not a diagnosis", "It only suggests which kind of doctor to see. For an emergency call 112 or go to the nearest emergency department.", "info")}</aside></div>`);
};
ACT.symex = (el) => { $("#sy").value = el.dataset.v; };
ACT.triage = async () => {
  const text = $("#sy").value.trim(), out = $("#tri"); out.innerHTML = String(skeleton(2));
  const r = await api("/triage", { body: { text } });
  if (r.refused) return (out.innerHTML = String(alertBox("warn", "I can't diagnose", r.message)));
  if (!r.results.length) return (out.innerHTML = String(alertBox("info", "No clear match", "Try adding where it hurts, how long it has lasted, or name a type of doctor.")));
  out.innerHTML = String(html`${r.urgency ? html`<div class="mb">${alertBox(r.urgency.level === "emergency" ? "bad" : "warn", r.urgency.headline, r.urgency.advice)}</div>` : ""}
    ${r.results.map((c, i) => html`<div class="card mb"><div class="card-h"><div><span class="chip ${i ? "" : "pri"}">${i ? "Also consider" : "Best match"}</span><h3 style="margin-top:6px">${c.label}</h3>${c.matched?.length ? html`<div class="sm muted">Matched: ${c.matched.join(", ")}</div>` : ""}</div>
      <button class="btn sm" data-act="symbook" data-v="I need a ${c.label} appointment">Ask the agents to book</button></div>
      ${c.doctors.map((d) => html`<div class="row" style="padding:8px 0;border-top:1px solid var(--line)">${avatar(d.name, "sm")}<div class="grow"><b>${d.name}</b><div class="xs muted">${d.qualification} · ${d.experience} yrs · ${money(d.fee)}</div></div>${d.next ? html`<button class="slot" data-act="docslot" data-d="${d.id}" data-s="${d.next.id}" data-day="${d.next.day}" data-t="${d.next.time}">${fmtDay(d.next.day)} ${fmtTime(d.next.time)}</button>` : html`<span class="muted sm">Fully booked</span>`}</div>`)}</div>`)}`);
};
ACT.symbook = (el) => { S.pending = el.dataset.v; S.thread = []; go("book"); };

/* ---------------- Appointments (patient) ; the front desk version is in desk.js */
PAGES.appts = async (el, t) => {
  if (isAdmin()) return adminAppts(el, t);
  const [rows, wl] = await Promise.all([api("/appointments"), api("/waitlist")]); if (stale(t)) return;
  const tab = S.filters.atab || "up", live = ["confirmed", "checked_in", "in_consult"];
  const sets = { up: rows.filter((a) => live.includes(a.status) && a.day >= S.boot.today), past: rows.filter((a) => ["completed", "no_show"].includes(a.status) || (live.includes(a.status) && a.day < S.boot.today)).reverse(), can: rows.filter((a) => a.status === "cancelled").reverse() };
  const list = sets[tab];
  el.innerHTML = String(html`<div class="page-h"><div><h1>My appointments</h1></div><button class="btn primary" data-act="gopage" data-p="book">${ico("plus")}New appointment</button></div>
    <div class="tabs">${[["up", "Upcoming"], ["past", "Past"], ["can", "Cancelled"]].map(([k, l]) => html`<button class="tab ${tab === k ? "on" : ""}" data-act="atab" data-k="${k}">${l}<span class="n">${sets[k].length}</span></button>`)}</div>
    <div class="col">${list.length ? list.map((a) => apptCard(a)) : html`<div class="card">${empty("calendar", "Nothing here yet")}</div>`}</div>
    ${wl.filter((w) => w.status === "waiting").length ? html`<h3 class="mt">Waitlist</h3><div class="col mt-s">${wl.filter((w) => w.status === "waiting").map((w) => html`<div class="card tight row">${ico("hourglass")}<div class="grow"><b>${w.specialty_label}</b><div class="xs muted">From ${fmtDay(w.day)} · you will be booked automatically if a slot opens</div></div><button class="btn sm" data-act="wlremove" data-id="${w.id}">Leave</button></div>`)}</div>` : ""}`);
};
ACT.atab = (el) => { S.filters.atab = el.dataset.k; render(); };
ACT.wlremove = async (el) => { await api(`/waitlist/${el.dataset.id}/remove`, { body: {} }); toast("Removed from waitlist"); render(); };

/* ---------------- Profile */
PAGES.profile = async (el, t) => {
  const d = await api(`/patients/${S.user.patient_id}`); if (stale(t)) return; const p = d.patient;
  el.innerHTML = String(html`<div class="page-h"><div><h1>My profile</h1></div></div><div class="split"><div class="col">
    <form class="card" data-form="saveprofile"><div class="row mb">${avatar(p.name, "lg")}<div><h3>${p.name}</h3><div class="sm muted">Patient #${p.id} · ${p.visits} completed visits</div></div></div>
    <div class="row"><div class="field grow"><label class="f" for="pp">Phone</label><input id="pp" value="${p.phone || ""}" inputmode="numeric" placeholder="10 digits"></div><div class="field" style="width:100px"><label class="f" for="pa">Age</label><input id="pa" type="number" value="${p.age ?? ""}"></div>
    <div class="field" style="width:150px"><label class="f" for="pg">Gender</label><select id="pg">${["", "Female", "Male", "Other"].map((g) => html`<option ${g === (p.gender || "") ? "selected" : ""} value="${g}">${g || "Not stated"}</option>`)}</select></div></div><button class="btn primary">Save changes</button></form>
    <div class="card"><div class="card-h"><h3>What we have learned about your preferences</h3></div>${d.memory.preferred_doctor ? html`<div class="stat-line"><span>Preferred doctor</span><b>${d.memory.preferred_doctor}</b></div>` : html`<div class="muted sm">No preferred doctor yet. After two bookings with the same doctor, they become your preferred choice.</div>`}
    ${d.feedback.map((f) => html`<div class="stat-line"><span>${f.doctor}</span><span>${f.event} × ${f.count}</span></div>`)}</div></div>
    <aside class="card"><div class="card-h"><h3>Recent messages</h3></div>${d.notifications.length ? d.notifications.map((n) => html`<div class="stat-line" style="display:block"><span class="chip info">${n.channel}</span><div class="sm mt-s">${n.message}</div></div>`) : html`<div class="muted sm">Nothing sent yet.</div>`}</aside></div>`);
};
ACT.saveprofile = async () => { await api(`/patients/${S.user.patient_id}/update`, { body: { phone: $("#pp").value, age: $("#pa").value, gender: $("#pg").value } }); toast("Profile saved"); };

/* ---------------- How it works */
function agentTimeline() {
  return html`<div class="timeline">${AGENTS.map((a, i) => html`<div class="tl"><div class="n">${i + 1}</div><div><div class="b">${a[0]} <span class="chip">${a[3]}</span></div><div class="sm b" style="color:var(--primary-d)">${a[1]}</div><div class="sm muted">${a[2]}</div></div></div>`)}</div>`;
}
PAGES.how = async (el) => {
  el.innerHTML = String(html`<div class="page-h"><div><h1>How CarePath works</h1><p>Eight cooperating agents act like a well-run front desk team.</p></div></div>
    <div class="split"><div class="card">${agentTimeline()}</div><aside class="col"><div class="card"><h3>The doctor auction</h3><p class="sm muted mt-s">Every matching doctor has their own agent. The manager asks each one for its earliest slot (a call for proposals), compares the offers, and awards the best one. The others are told they were not chosen.</p></div>
    <div class="card"><h3>You stay in control</h3><p class="sm muted mt-s">Nothing is booked until you confirm. You can choose another time with the same doctor, or ask for a different doctor.</p></div>
    <div class="card"><h3>Safe by design</h3><p class="sm muted mt-s">The agents never diagnose or prescribe. Emergency wording triggers a clear warning to seek urgent care.</p></div></aside></div>`);
};
