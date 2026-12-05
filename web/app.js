"use strict";

const FANS = ["quiet", "balanced", "turbo", "max", "max_plus"];
const ROUTES = ["fast", "standard", "deep_plus"];
const fanName = (f) => T(`fan.${f}`);
const routeName = (r) => T(`route.${r}`);
const WATER_STEPS = [3, 7, 12, 17, 22, 27, 30];  // slider position -> named amount (water.1 .. water.7)
const waterName = (lvl) => T(`water.${(WATER_STEPS.findIndex((max) => lvl <= max) + 1) || 7}`);
const waterLevelOf = (s) => (s.water_code > 220 ? s.water_code - 220 : 15);

/** e.g. "Vacuuming at Turbo and mopping, water: A lot (26), Standard route" */
function howText(s) {
  const fan = T(`fan.${s.fan}`) === `fan.${s.fan}` ? s.fan : fanName(s.fan);
  const lvl = waterLevelOf(s);
  const water = s.water_code > 220 ? `${waterName(lvl)} (${lvl})` : T(`waterMode.${s.water}`).replace(/^waterMode\./, "");
  const route = ROUTES.includes(s.route) ? T("how.route", { route: routeName(s.route) }) : "";
  if (s.mode === "vacuum") return T("how.vacuum", { fan, route });
  if (s.mode === "mop") return T("how.mop", { water, route });
  if (s.mode === "vac_and_mop") return T("how.both", { fan, water, route });
  return s.mode ? T(`mode.${s.mode}`).replace(/^mode\..*/, "") : "";
}
const RING_LEN = 2 * Math.PI * 94;

let state = null;
let mapMeta = null;
let floorPlan = null;
const selected = new Set();
const defaultTab = "rooms";
let currentTab = defaultTab;
let connectionLost = true;

const $ = (id) => document.getElementById(id);
/** Replace an element's content only when it changed: polling every few seconds must not rebuild
 *  buttons under a finger (the tap is lost) or redo layout for nothing. */
function setHTML(el, html) {
  if (el._html === html) return;
  el._html = html;
  el.innerHTML = html;
}
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

function toast(msg, ms = 2600) {
  const t = $("toast");
  t.textContent = msg;
  t.classList.remove("hidden");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => t.classList.add("hidden"), ms);
}

async function api(path, opts = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json", "X-Rubi-Lang": LANG },
    ...opts,
    body: opts.body ? JSON.stringify(opts.body) : undefined,
  });
  if (!res.ok) {
    let detail = res.statusText;
    try { detail = (await res.json()).detail || detail; } catch {}
    throw new Error(detail);
  }
  return res.json();
}

// ---------------------------------------------------------------- wording (grammar helpers live in i18n.js)
function agoShort(ts) {
  if (!ts) return null;
  const d = (Date.now() / 1000 - ts) / 86400;
  if (d < 1 / 24) return T("ago.now");
  if (d < 1) return T("ago.hours", { n: Math.max(1, Math.round(d * 24)) });
  if (d < 1.5) return T("ago.yesterday");
  if (d > 30) return T("ago.month");
  return T("ago.days", { n: Math.round(d) });
}
function whenText(days) {
  if (days === null || days === undefined) return "";
  if (days <= 0) return T("in.now");
  if (days === 1) return T("in.tomorrow");
  if (days < 14) return T("in.days", { n: days });
  if (days < 60) return T("in.weeks", { n: Math.round(days / 7) });
  return T("in.months", { n: Math.round(days / 30) });
}

/** Decide which picture + headline describes the robot right now. */
function describe(st) {
  const s = st.status;
  const roomsById = Object.fromEntries(st.rooms.map((r) => [r.id, r.name]));
  const current = (st.current_rooms || []).map((id) => roomsById[id]).filter(Boolean);

  if (s.problem) {
    return { mode: "error", head: T("head.help"), sub: s.problem };
  }
  switch (s.state) {
    case "returning_home": case "docking":
      return { mode: "returning", head: T("head.returning"), sub: T("sub.returning") };
    case "paused":
      return { mode: "paused", head: T("head.paused"), sub: T("sub.paused", { how: howText(s) }) };
    case "emptying_the_bin":
      return { mode: "dockbusy", head: T("head.emptying"), sub: T("sub.emptying") };
    case "washing_the_mop": case "washing_the_mop_2": case "back_to_dock_washing_duster": case "going_to_wash_the_mop":
      return { mode: "dockbusy", head: T("head.washing"), sub: T("sub.washing") };
    case "error":
      return { mode: "error", head: T("head.help"), sub: T("sub.error") };
    case "device_offline":
      return { mode: "error", head: T("head.offline"), sub: T("sub.offline") };
  }
  if (s.job_phase === 1 && !s.in_cleaning) {
    return { mode: "dockbusy", head: T("head.phase2"), sub: T("sub.phase2") };
  }
  if (s.in_cleaning && s.job_phase) {
    const where = current.length ? T("where", { rooms: joinRooms(current) }) : "";
    const verb = T(s.job_phase === 1 ? "verb.vacuum" : "verb.mop");
    return { mode: "cleaning", head: T("head.phase", { n: s.job_phase, verb, where }), sub: howText(s) };
  }
  if (s.in_cleaning) {
    const head = current.length ? T("head.cleaningRooms", { rooms: joinRooms(current) })
      : s.state === "cleaning" ? T("head.cleaningHome") : T("head.cleaning");
    return { mode: "cleaning", head, sub: howText(s) };
  }
  if (s.charging || s.state === "charging" || s.state === "charging_complete") {
    const full = s.battery >= 100;
    const last = st.last_clean ? agoShort(st.last_clean.end || st.last_clean.begin) : null;
    return {
      mode: "docked", full,
      head: full ? T("head.ready") : T("head.charging", { pct: s.battery }),
      sub: last ? T("sub.last", { when: last }) : "",
    };
  }
  return { mode: "idle", full: false, head: T("head.idle"), sub: T("sub.idle") };
}

// ---------------------------------------------------------------- render
function render() {
  if (!state) return;
  document.body.classList.remove("loading");
  const offline = Boolean(state.error || state.status.state === "device_offline");
  connectionLost = offline;
  $("conn").className = offline ? "conn bad" : "conn ok";
  $("connectionText").textContent = T(offline ? "conn.offline" : state.demo ? "conn.demo" : "conn.online");
  $("notifyBlock").hidden = state.demo;
  const s = state.status;
  $("robotName").textContent = state.name;

  const d = describe(state);
  const stage = $("stage");
  stage.dataset.mode = d.mode;
  stage.classList.toggle("full", !!d.full);
  $("ring").style.strokeDasharray = `${(RING_LEN * (s.battery || 0)) / 100} ${RING_LEN}`;
  $("headline").textContent = d.head;
  $("subline").textContent = d.sub;

  const facts = [];
  if (d.mode === "cleaning" || d.mode === "paused") {
    facts.push([Math.round(s.clean_time / 60), T("fact.min")], [s.clean_area, T("fact.area")], [`${s.battery}%`, T("fact.battery")]);
  } else {
    const last = state.last_clean ? agoShort(state.last_clean.end || state.last_clean.begin) : "–";
    facts.push([`${s.battery}%`, T("fact.battery")], [last, T("fact.last")]);
    const urgent = state.maintenance.filter((m) => m.level === "overdue" || m.level === "soon").length;
    facts.push([urgent || T("fact.allGood"), T(urgent ? "fact.todo" : "fact.care")]);
  }
  setHTML($("facts"), facts.map(([v, l]) => `<div><dt>${l}</dt><dd>${esc(v)}</dd></div>`).join(""));

  // banner: only for things the family must act on
  const problems = [];
  if (s.water_shortage) problems.push(T("banner.water"));
  if (s.dirty_water_box === "full_not_installed") problems.push(T("banner.dirty"));
  if (s.dirty_water_box === "drain_error") problems.push(T("banner.drain"));
  if (offline) problems.push(T("banner.offline"));
  $("banner").textContent = problems.join(" ");
  $("banner").classList.toggle("hidden", problems.length === 0);

  renderControls(d);
  renderRun();
  renderAlerts();
  if (currentTab === "rooms") renderRooms();
  if (currentTab === "maint") renderMaint();
  if (currentTab === "routines") renderRoutines();
}

const TOOL = {
  whole: `<button class="tool" data-open="whole"><svg><use href="#i-whole"/></svg><span>${T("tool.whole")}</span></button>`,
  home: `<button class="tool" data-cmd="home"><svg><use href="#i-dock"/></svg><span>${T("tool.home")}</span></button>`,
  locate: `<button class="tool" data-cmd="locate"><svg><use href="#i-ping"/></svg><span>${T("tool.locate")}</span></button>`,
  cancel: `<button class="tool danger" data-cmd="cancel" data-confirm="${T("confirm.cancel")}"><svg><use href="#i-stop"/></svg><span>${T("tool.cancel")}</span></button>`,
};

function renderControls(d) {
  const cta = $("cta");
  cta.classList.remove("secondary");
  let tools = [TOOL.whole, TOOL.home, TOOL.locate];
  if (d.mode === "error") {
    cta.textContent = T("cta.resolve");
    cta.dataset.action = "resolve";
    tools = [TOOL.cancel, TOOL.home, TOOL.locate];
  } else if (d.mode === "cleaning") {
    cta.textContent = T("cta.pause");
    cta.dataset.action = "pause";
    cta.classList.add("secondary");
    tools = [TOOL.cancel, TOOL.locate];
  } else if (d.mode === "paused") {
    cta.textContent = T("cta.resume");
    cta.dataset.action = "start";
    tools = [TOOL.cancel, TOOL.home, TOOL.locate];
  } else if (d.mode === "returning") {
    cta.textContent = T("cta.stop");
    cta.dataset.action = "stop";
    cta.classList.add("secondary");
    tools = [TOOL.locate];
  } else {
    cta.textContent = T("cta.rooms");
    cta.dataset.action = "rooms";
  }
  setHTML($("tools"), tools.join(""));
  $("tools").style.gridTemplateColumns = `repeat(${tools.length}, 1fr)`;
  const homeBtn = document.querySelector('#tools [data-cmd="home"]');
  if (homeBtn) homeBtn.disabled = d.mode === "docked" || d.mode === "dockbusy";
}

// ---------------------------------------------------------------- live run: skip / later
function renderRun() {
  const run = state.run;
  $("runBlock").classList.toggle("hidden", !run || !run.rooms.length);
  if (!run || !run.rooms.length) return;
  const names = new Map(state.rooms.map(r => [r.id, r.name]));
  const cleaned = new Set(run.cleaned), later = new Set(run.later), deferred = new Set(run.deferred);
  const cleaning = state.status.in_cleaning;
  const now = cleaning ? run.current : null;
  setHTML($("runNow"), now != null
    ? `<h4>${esc(T("run.now", { room: inRoom(names.get(now) || T("run.room")) }))}</h4>
       <div class="row"><button class="btn2" data-run="skip">${T("run.skip")}</button>
       <button class="btn2 primary" data-run="later">${T("run.later")}</button></div>`
    : cleaning ? `<h4>${T("run.next")}</h4>` : `<h4>${esc(T("run.after", { rooms: joinRooms(run.deferred.map(id => names.get(id) || String(id))) }))}</h4>
       <p class="hint start">${T("run.afterHint")}</p>`);
  const order = run.rooms.filter(id => !deferred.has(id)).concat(run.deferred);
  setHTML($("runList"), cleaning ? order.map((id, i) => {
    let cls = "", tag = "", action = "";
    if (cleaned.has(id) && !deferred.has(id)) { cls = "done"; tag = T("run.done"); }
    else if (id === now) { cls = "now"; tag = T("run.nowTag"); }
    else if (deferred.has(id) || later.has(id)) {
      cls = "later"; tag = T("run.lastTag");
      if (later.has(id)) action = `<button class="btn2" data-later="${id}" data-on="0">${T("run.undo")}</button>`;
    } else action = `<button class="btn2" data-later="${id}" data-on="1">${T("run.toEnd")}</button>`;
    return `<li class="${cls}"><span class="num">${cls === "done" ? "✓" : i + 1}</span>
      <span class="name">${esc(names.get(id) || id)}</span><span class="tag">${tag}</span>${action}</li>`;
  }).join("") : "");
}

$("runBlock").onclick = e => {
  const b = e.target.closest("[data-run], [data-later]");
  if (!b) return;
  if (b.dataset.run) {
    const later = b.dataset.run === "later";
    return run(T(later ? "toast.skippedLater" : "toast.skipped"),
               () => api("/api/run/skip", { method: "POST", body: { later } }));
  }
  const on = b.dataset.on === "1";
  run(T(on ? "toast.movedEnd" : "toast.movedBack"),
      () => api("/api/run/later", { method: "POST", body: { room: Number(b.dataset.later), on } }));
};

// ---------------------------------------------------------------- "how to clean" sheet
const sheet = { rooms: null, mode: "vac_and_mop", fan: "max", water: 15, route: "standard", repeat: 1,
                ordered: false, order: [] };

/** Rooms the order applies to: the selected rooms, the routine's ticked rooms, or the whole home. */
function orderSource() {
  if (sheet.routine) return [...$("routineRooms").querySelectorAll("input:checked")].map(i => Number(i.value));
  return sheet.rooms || state.rooms.map(r => r.id);
}
/** Numbered rooms first (in the order tapped), then the rest. */
function orderedRooms(ids) {
  const first = sheet.order.filter(id => ids.includes(id));
  return first.concat(ids.filter(id => !first.includes(id)));
}
function renderOrder() {
  const ids = orderSource();
  sheet.order = sheet.order.filter(id => ids.includes(id));
  $("sheetOrder").classList.toggle("hidden", ids.length < 2);
  $("orderOn").checked = sheet.ordered;
  $("orderBox").hidden = !sheet.ordered;
  const names = new Map(state.rooms.map(r => [r.id, r.name]));
  $("orderList").innerHTML = ids.map(id => {
    const n = sheet.order.indexOf(id) + 1;
    return `<button type="button" class="order-chip ${n ? "on" : ""}" data-order="${id}"><b>${n || ""}</b>${esc(names.get(id) || id)}</button>`;
  }).join("");
}
$("orderOn").onchange = e => { sheet.ordered = e.target.checked; renderOrder(); };
$("orderReset").onclick = () => { sheet.order = []; renderOrder(); };
$("orderList").onclick = e => {
  const chip = e.target.closest("[data-order]");
  if (!chip) return;
  const id = Number(chip.dataset.order), i = sheet.order.indexOf(id);
  i >= 0 ? sheet.order.splice(i, 1) : sheet.order.push(id);
  renderOrder();
};
$("routineRooms").addEventListener("change", renderOrder);

function openSheet(roomIds, routine = null) {
  if (connectionLost) return toast(T("toast.waiting"));
  if (!state || (roomIds && !roomIds.length)) return;
  const s = state.status;
  sheet.routine = routine;
  $("routineFields").hidden = !routine;
  $("advanced").open = Boolean(roomIds && !routine);
  sheet.rooms = roomIds;
  sheet.mode = ["vacuum", "vac_and_mop", "mop"].includes(s.mode) ? s.mode : "vac_and_mop";
  sheet.fan = FANS.includes(s.fan) ? s.fan : "max";
  sheet.water = waterLevelOf(s);
  sheet.route = ROUTES.includes(s.route) ? s.route : "standard";
  sheet.repeat = 1;
  sheet.ordered = false;
  sheet.order = [];
  const names = sheet.rooms ? state.rooms.filter((r) => sheet.rooms.includes(r.id)).map((r) => r.name) : [];
  $("sheetTitle").textContent = sheet.rooms ? T("sheet.cleanRooms", { rooms: joinRooms(names) }) : T("sheet.cleanHome");
  $("sheetSub").textContent = sheet.rooms ? (names.length > 1 ? T("sheet.nRooms", { n: names.length }) : T("sheet.oneRoom")) : T("sheet.allRooms");
  if (routine) {
    $("sheetTitle").textContent = T(routine.id ? "sheet.editRoutine" : "sheet.newRoutine");
    $("sheetSub").textContent = "";
    $("routineName").value = routine.name || "";
    $("routineRooms").innerHTML = state.rooms.map(room =>
      `<label><input type="checkbox" value="${room.id}" ${routine.rooms?.includes(room.id) ? "checked" : ""}>${esc(room.name)}</label>`
    ).join("");
    if (routine.id) Object.assign(sheet, { mode: routine.mode, fan: routine.fan, water: routine.water_level,
                                           route: routine.route, repeat: routine.repeat,
                                           ordered: Boolean(routine.ordered), order: routine.ordered ? [...routine.rooms] : [] });
  }
  renderSheet();
  sheet.opener = document.activeElement;
  $("sheet").classList.remove("hidden");
  for (const el of document.querySelectorAll("main, .tabs, .top")) el.inert = true;
  $(routine ? "routineName" : roomIds ? "sheetTitle" : "sheetGo").focus({ preventScroll: true });
  $("sheet").scrollTop = 0;
  $("sheetBackdrop").classList.remove("hidden");
}
function closeSheet() {
  if ($("sheet").classList.contains("hidden")) return;
  for (const el of document.querySelectorAll("main, .tabs, .top")) el.inert = false;
  $("sheet").classList.add("hidden");
  $("sheetBackdrop").classList.add("hidden");
  sheet.opener?.focus();
}
function renderSheet() {
  const m = sheet.mode;
  const fanOpts = ["quiet", "balanced", "turbo", "max"].concat(m === "vacuum" ? ["max_plus"] : []);
  if (!fanOpts.includes(sheet.fan)) sheet.fan = "max";
  if (m === "vac_then_mop") sheet.repeat = 1;
  const seg = (key, opts, labels) => {
    document.querySelector(`[data-sheet="${key}"]`).innerHTML =
      opts.map((o) => `<button data-val="${o}" class="${String(o) === String(sheet[key]) ? "on" : ""}">${labels[o]}</button>`).join("");
  };
  document.querySelectorAll('[data-sheet="mode"] button').forEach((b) => b.classList.toggle("on", b.dataset.val === m));
  $("modeDesc").textContent = T(`desc.${m}`);
  seg("fan", fanOpts, Object.fromEntries(FANS.map(f => [f, fanName(f)])));
  seg("repeat", [1, 2], { 1: T("sheet.once"), 2: T("sheet.twice") });
  seg("route", ROUTES, Object.fromEntries(ROUTES.map(r => [r, routeName(r)])));
  $("fanName").textContent = fanName(sheet.fan);
  $("routeName").textContent = routeName(sheet.route);
  $("waterRange").value = sheet.water;
  $("waterName").textContent = `${waterName(sheet.water)} (${sheet.water})`;
  $("waterWarn").classList.toggle("hidden", sheet.water < 25);
  $("sheetFan").classList.toggle("hidden", m === "mop");
  $("sheetWater").classList.toggle("hidden", m === "vacuum");
  $("sheetRepeat").classList.toggle("hidden", m === "vac_then_mop");
  renderOrder();
  $("sheetGo").textContent = T(sheet.routine ? "sheet.saveRoutine" : `go.${m}`);
}
$("waterRange").addEventListener("input", (e) => {
  sheet.water = Number(e.target.value);
  $("waterName").textContent = `${waterName(sheet.water)} (${sheet.water})`;
  $("waterWarn").classList.toggle("hidden", sheet.water < 25);
});

function renderRoutines() {
  const rooms = new Map(state.rooms.map(room => [room.id, room.name]));
  const routines = state.routines || [];
  setHTML($("routineList"), routines.length ? routines.map(routine => {
    const names = routine.rooms.map(id => rooms.get(id) || T("routines.missingRoom"));
    const mode = T(`mode.${routine.mode}`);
    const missing = routine.rooms.some(id => !rooms.has(id));
    return `<article class="routine-card"><h4>${esc(routine.name)}</h4>
      <p>${esc(names.join(" · "))} · ${mode}</p>
      <div><button class="btn2 primary" data-routine="run" data-id="${routine.id}" ${missing ? "disabled" : ""}>${T("routines.run")}</button>
      <button class="btn2" data-routine="edit" data-id="${routine.id}">${T("routines.edit")}</button>
      <button class="link" data-routine="delete" data-id="${routine.id}">${T("routines.delete")}</button></div></article>`;
  }).join("") : `<p class="routine-empty">${T("routines.empty")}</p>`);
}

$("newRoutine").onclick = () => openSheet(null, {});
$("routineList").onclick = event => {
  const button = event.target.closest("[data-routine]");
  if (!button) return;
  const routine = state.routines.find(item => item.id === Number(button.dataset.id));
  if (!routine) return;
  const url = `/api/routines/${routine.id}`;
  const version = `?revision=${routine.revision}`;
  if (button.dataset.routine === "edit") return openSheet(null, routine);
  if (button.dataset.routine === "delete") {
    if (confirm(T("routines.confirmDelete", { name: routine.name })))
      run(T("routines.deleted"), () => api(url + version, { method: "DELETE" }));
    return;
  }
  run(T("routines.started", { name: routine.name }), async () => {
    await api(url + "/run" + version, { method: "POST" });
    showStarted();
  });
};

function renderAlerts() {
  const alerts = state.maintenance.filter((m) => m.level === "overdue" || m.level === "soon");
  $("alertsBlock").classList.toggle("hidden", alerts.length === 0);
  setHTML($("alerts"), alerts.map((m) => `
    <a class="alert" href="#maint">
      <span class="mark ${m.level}">!</span>
      <div><b>${esc(m.action)}</b><span>${m.level === "overdue" ? T("care.overdue") : whenText(m.days_left)}</span></div>
    </a>`).join(""));
  const badge = $("maintBadge");
  badge.textContent = alerts.length;
  badge.classList.toggle("hidden", alerts.length === 0);
}

function renderRooms() {
  for (const id of selected) if (!state.rooms.some(r => r.id === id)) selected.delete(id);
  const rooms = [...state.rooms].sort((a, b) => a.name.localeCompare(b.name, LANG) || a.id - b.id);
  setHTML($("roomList"), rooms.map((r) => {
    const last = agoShort(r.last_cleaned);
    return `
    <li class="room ${selected.has(r.id) ? "sel" : ""}">
      <button class="room-choice" data-room="${r.id}" aria-pressed="${selected.has(r.id)}">
        <span class="tick" aria-hidden="true"><svg><use href="#i-check"/></svg></span>
        <span class="room-main"><span class="room-name">${esc(r.name)}</span>
          <span class="room-meta">${last ? T("rooms.last", { when: last }) : T("rooms.never")}</span></span>
      </button>
      <button class="icon-btn" data-rename="${r.id}" aria-label="${esc(T("rooms.rename", { room: r.name }))}"><svg><use href="#i-edit"/></svg></button>
    </li>`;
  }).join(""));
  renderMapLayer();
  const n = selected.size;
  $("btnClearSel").hidden = n === 0;
  $("selCta").classList.toggle("hidden", n === 0);
  $("btnCleanSel").textContent = n === 1
    ? T("rooms.cleanOne", { room: theRoom(state.rooms.find((r) => selected.has(r.id)).name) })
    : T("rooms.cleanN", { n });
}

function renderMapLayer() {
  const layer = $("mapLayer");
  floorPlan?.draw(mapMeta?.stale ? new Set() : selected);
  if (!mapMeta || mapMeta.stale || !state) { setHTML(layer, ""); return; }
  const byId = Object.fromEntries(state.rooms.map((r) => [r.id, r]));
  const pos = p => `left:${100 * p.x / mapMeta.width}%;top:${100 * p.y / mapMeta.height}%`;
  const inBounds = p => p && p.x >= 0 && p.y >= 0 && p.x < mapMeta.width && p.y < mapMeta.height;
  const spots = (mapMeta.rooms || []).map(room => ({ ...room, ...floorPlan?.anchors.get(room.id) }))
    .filter(p => byId[p.id] && inBounds(p));
  let html = spots.map(p => {
    const r = byId[p.id];
    return `<button class="pin ${selected.has(r.id) ? "sel" : ""}" aria-pressed="${selected.has(r.id)}" title="${esc(r.name)}" style="${pos(p)}" data-room="${r.id}">${esc(r.name)}</button>`;
  }).join("");
  const bot = mapMeta.robot, dock = mapMeta.charger;
  const docked = inBounds(bot) && inBounds(dock) && Math.hypot(bot.x - dock.x, bot.y - dock.y) < mapMeta.width * 0.035;
  if (inBounds(dock) && !docked) html += `<span class="dock-pin" role="img" aria-label="${T("map.dock")}" style="${pos(dock)}">⌂</span>`;
  if (inBounds(bot)) html += `<span class="robot-pin" role="img" aria-label="${T(docked ? "map.robotDocked" : "map.robot")}" style="${pos(bot)}"></span>`;
  setHTML(layer, html);
}

function gauge(pct, level) {
  const r = 22, len = 2 * Math.PI * r;
  const color = { overdue: "var(--red)", soon: "var(--amber)", plan: "var(--amber)", ok: "var(--accent)" }[level];
  return `<div class="gauge"><svg viewBox="0 0 52 52"><circle class="track" cx="26" cy="26" r="${r}"/>
    <circle class="val" cx="26" cy="26" r="${r}" stroke="${color}" stroke-dasharray="${(len * Math.max(pct, 3)) / 100} ${len}"/></svg>
    <span>${pct}%</span></div>`;
}

function renderMaint() {
  setHTML($("maintList"), state.maintenance.map((m) => {
    const unit = T(`unit.${m.unit}`);
    const when = m.level === "overdue" ? T("care.overdue") : (m.days_left != null ? whenText(m.days_left) : "");
    const sub = m.left <= 0 ? T("care.over", { n: Math.abs(m.left), unit }) : T("care.left", { left: m.left, total: m.total, unit });
    return `
    <li class="mi">
      ${gauge(m.percent, m.level)}
      <div class="mi-main">
        <div class="mi-title">${esc(m.label)}</div>
        <div class="mi-when ${m.level}">${when}</div>
        <div class="mi-sub">${sub}</div>
      </div>
      ${m.resettable ? `<button class="done-btn" data-reset="${m.key}">${T("care.done")}</button>` : ""}
    </li>`;
  }).join(""));

  const dock = state.dock || {};
  const bagText = ["okay", "full", "not_installed"].includes(dock.dust_bag) ? T(`bag.${dock.dust_bag}`) : T("bag.unknown");
  let count = T("bag.noCount");
  if (dock.empties_since_change != null) count = T("bag.since", { n: dock.empties_since_change });
  else if (dock.empties != null) count = T("bag.counter", { n: dock.empties });
  setHTML($("dockRow"), `<div class="mi-main"><div class="mi-title">${T("bag.title")}</div>
    <div class="mi-when">${bagText}</div><div class="mi-sub">${count}</div></div>
    <button class="done-btn" data-bag-change>${T("bag.changed")}</button>`);
  const events = state.maintenance_history || [];
  const labels = Object.fromEntries(state.maintenance.map(item => [item.key, item.label]));
  const dateFormat = new Intl.DateTimeFormat(LOCALE, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
  setHTML($("journal"), events.length ? events.map(event =>
    `<li><b>${event.part === "dust_bag" ? T("journal.bag") : esc(labels[event.part] || T("journal.part"))}</b>
    <time>${dateFormat.format(event.ts * 1000)}</time></li>`).join("")
    : `<li>${T("journal.empty")}</li>`);

  const u = state.usage;
  $("rateHint").textContent = u.cleans
    ? T("rate.based", { n: u.cleans, days: Math.round(u.days), min: Math.round(u.hours * 60) })
    : T("rate.none");
  setHTML($("stats"), `
    <div class="stat"><b>${u.total_cleans ?? "–"}</b><span>${T("stats.cleans")}</span></div>
    <div class="stat"><b>${u.total_hours ?? "–"}</b><span>${T("stats.hours")}</span></div>
    <div class="stat"><b>${u.total_area ? Math.round(u.total_area).toLocaleString(LOCALE) : "–"}</b><span>${T("stats.area")}</span></div>
    <div class="stat"><b>${u.cleans ? (u.cleans / Math.max(u.days, 1) * 7).toFixed(1) : "–"}</b><span>${T("stats.week")}</span></div>`);
}

// ---------------------------------------------------------------- data
let readSequence = 0;
let pendingReads = 0;
async function loadState(force = false) {
  if (pendingReads && !force) return;
  const sequence = ++readSequence;
  pendingReads++;
  try {
    const snapshot = await api("/api/state");
    if (sequence !== readSequence) return;
    state = snapshot;
    loadState.fails = 0;
    // A phone that never picked a language starts in the household's language.
    if (!LANG_CHOSEN && snapshot.lang && snapshot.lang !== LANG) {
      try { localStorage.setItem("rubi.lang", snapshot.lang); } catch {}
      return location.reload();
    }
    render();
  } catch (e) {
    if (sequence !== readSequence) return;
    loadState.fails = (loadState.fails || 0) + 1;
    connectionLost = true;
    if (!state) {
      $("headline").textContent = T(loadState.fails > 6 ? "home.cantConnect" : "home.connecting");
      $("subline").textContent = loadState.fails > 6 ? e.message : T("home.mayTake");
    } else {
      $("conn").className = "conn bad";
      $("connectionText").textContent = T("conn.offline");
      $("banner").textContent = T("banner.server");
      $("banner").classList.remove("hidden");
    }
  } finally {
    pendingReads--;
  }
}
let loadingMap = false;
async function loadMap() {
  if (loadingMap) return;
  loadingMap = true;
  try {
    const next = await api("/api/map.json");
    if (mapMeta?.version !== next.version) {
      const img = new Image();
      img.src = `/api/map.png?v=${next.version}`;
      await img.decode();
      if (img.naturalWidth !== next.width || img.naturalHeight !== next.height) throw Error("map dimensions");
      floorPlan = new FloorPlan($("mapCanvas"), img, next.rooms || []);
      $("mapScene").style.setProperty("--map-ratio", String(next.width / next.height));
    }
    mapMeta = next;
    $("mapViewport").hidden = false;
    $("mapZoom").disabled = false;
    $("mapMessage").textContent = next.stale ? T("map.saved") : "";
    $("mapMessage").hidden = !next.stale;
    renderMapLayer();
  } catch {
    if (mapMeta) mapMeta.stale = true;
    renderMapLayer();
    $("mapMessage").textContent = T(floorPlan ? "map.saved" : "map.unavailable");
    $("mapMessage").hidden = false;
  }
  finally { loadingMap = false; }
}

$("mapZoom").onclick = () => {
  const viewport = $("mapViewport");
  const zoomed = viewport.classList.toggle("zoomed");
  $("mapZoom").textContent = T(zoomed ? "rooms.fit" : "rooms.zoom");
  $("mapZoom").setAttribute("aria-pressed", String(zoomed));
  viewport.scrollTo(zoomed ? (viewport.scrollWidth - viewport.clientWidth) / 2 : 0,
                    zoomed ? (viewport.scrollHeight - viewport.clientHeight) / 2 : 0);
};

function toggleRoom(id) {
  if (!state?.rooms.some(room => room.id === id)) return;
  selected.has(id) ? selected.delete(id) : selected.add(id);
  renderRooms();
}

$("mapCanvas").onclick = event => {
  if (mapMeta && !mapMeta.stale) toggleRoom(floorPlan?.hit(event));
};

// ---------------------------------------------------------------- actions
let actionPending = false;
async function run(label, fn) {
  if (connectionLost) return toast(T("toast.waiting"));
  if (actionPending) return;
  actionPending = true;
  try {
    await fn();
    toast(label);
    await loadState(true);
  } catch (e) {
    toast(T("toast.failed", { msg: e.message }), 4000);
  } finally {
    actionPending = false;
  }
}
/** After starting a job, show the home screen with what Rubi is doing now. */
function showStarted() {
  if (location.hash !== "#home") location.hash = "home";
}
const cmd = (c) => run(T(`cmd.${c}`), () => api(`/api/cmd/${c}`, { method: "POST" }));

$("cta").onclick = () => {
  const a = $("cta").dataset.action;
  if (a === "rooms") { location.hash = "rooms"; return; }
  if (a === "resolve") return run(T("cmd.resolved"), () => api("/api/resolve", { method: "POST" }));
  cmd(a);
};

document.addEventListener("click", (ev) => {
  const sheetBtn = ev.target.closest("[data-sheet] button");
  if (sheetBtn) {
    const key = sheetBtn.parentElement.dataset.sheet;
    sheet[key] = key === "repeat" ? Number(sheetBtn.dataset.val) : sheetBtn.dataset.val;
    return renderSheet();
  }
  const opener = ev.target.closest("[data-open]");
  if (opener) return openSheet(null);
  const tool = ev.target.closest("[data-cmd]");
  if (tool) {
    if (tool.dataset.confirm && !confirm(tool.dataset.confirm)) return;
    return cmd(tool.dataset.cmd);
  }
  if (ev.target.closest("[data-bag-change]")) {
    if (confirm(T("bag.confirm"))) {
      return run(T("bag.saved"), () => api("/api/maintenance/dust-bag/replacement", { method: "POST" }));
    }
    return;
  }
  const reset = ev.target.closest("[data-reset]");
  if (reset) {
    const m = state.maintenance.find((x) => x.key === reset.dataset.reset);
    if (!m || !confirm(T("reset.confirm", { part: m.label }))) return;
    return run(T("toast.markedDone"), () => api(`/api/maintenance/${m.key}/reset`, { method: "POST" }));
  }
  const ren = ev.target.closest("[data-rename]");
  if (ren) {
    const r = state.rooms.find((x) => x.id === Number(ren.dataset.rename));
    if (!r) return;
    const name = prompt(T("rooms.renamePrompt"), r.name);
    if (name && name.trim()) run(T("rooms.renamed"), () => api(`/api/rooms/${r.id}`, { method: "PUT", body: { name } }));
    return;
  }
  const room = ev.target.closest("[data-room]");
  if (room) {
    toggleRoom(Number(room.dataset.room));
  }
});

$("btnCleanSel").onclick = () => openSheet([...selected]);
$("sheetCancel").onclick = closeSheet;
$("sheetBackdrop").onclick = closeSheet;
document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeSheet(); });
$("sheetGo").onclick = () => {
  const body = { rooms: sheet.rooms, mode: sheet.mode, fan: sheet.fan, water_level: sheet.water,
                 route: sheet.route, repeat: sheet.repeat, ordered: false };
  if (sheet.ordered && sheet.order.length) {
    body.rooms = orderedRooms(orderSource());
    body.ordered = true;
  }
  if (sheet.routine) {
    const routine = sheet.routine;
    body.rooms = body.ordered ? body.rooms : orderSource();
    body.name = $("routineName").value.trim();
    if (!body.name) { $("routineName").focus(); return toast(T("toast.nameRoutine")); }
    if (!body.rooms.length) return toast(T("toast.pickRoom"));
    const url = routine.id ? `/api/routines/${routine.id}?revision=${routine.revision}` : "/api/routines";
    return run(T("toast.routineSaved"), async () => {
      await api(url, { method: routine.id ? "PUT" : "POST", body });
      closeSheet();
    });
  }
  const label = T(sheet.mode === "mop" ? "toast.mopping" : "toast.cleaning");
  closeSheet();
  run(label, async () => {
    await api("/api/clean", { method: "POST", body });
    if (body.rooms) selected.clear();
    showStarted();
  });
};
$("btnClearSel").onclick = () => { selected.clear(); renderRooms(); };

// ---------------------------------------------------------------- notifications
async function loadNotify() {
  try {
    const n = await api("/api/notify");
    $("topic").textContent = n.topic;
  } catch {}
}
$("btnCopyTopic").onclick = async () => {
  try { await navigator.clipboard.writeText($("topic").textContent); toast(T("notify.copied")); }
  catch { toast(T("notify.copyManual")); }
};
$("btnTestNotify").onclick = () => run(T("notify.sent"), () => api("/api/notify/test", { method: "POST" }));

// ---------------------------------------------------------------- tabs
function showTab(name) {
  currentTab = ["home", "rooms", "routines", "maint"].includes(name) ? name : defaultTab;
  document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("hidden", t.id !== `tab-${currentTab}`));
  document.querySelectorAll(".tabs a").forEach((a) => a.classList.toggle("active", a.dataset.tab === currentTab));
  if (state && currentTab === "rooms") renderRooms();
  if (state && currentTab === "routines") renderRoutines();
  if (state && currentTab === "maint") renderMaint();
  if (currentTab === "rooms") loadMap();
  if (currentTab === "maint" && !state?.demo) loadNotify();
  window.scrollTo(0, 0);
}
window.addEventListener("hashchange", () => showTab(location.hash.slice(1)));
// ---------------------------------------------------------------- language
$("langBtn").lang = LANG === "he" ? "en" : "he";
$("langBtn").onclick = switchLanguage;

// ---------------------------------------------------------------- polling
loadState();
showTab(location.hash.slice(1));
setInterval(() => { if (!document.hidden) loadState(); }, 8000);
setInterval(() => { if (!document.hidden && currentTab === "rooms") loadMap(); }, 20000);
document.addEventListener("visibilitychange", () => { if (!document.hidden) loadState(); });
