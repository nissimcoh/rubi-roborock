"use strict";

const MODE_HE = { vacuum: "שאיבה", vac_and_mop: "שאיבה ושטיפה", mop: "שטיפה" };
const FAN_HE = { quiet: "שקט", balanced: "רגיל", turbo: "טורבו", max: "חזק", max_plus: "מקס+" };
const WATER_ALL_HE = { slight: "מעט מאוד", low: "מעט", gentle: "עדין", medium: "בינוני", moderate: "בינוני+", high: "הרבה", extreme: "מקסימום" };
const FAN_ALL_HE = { ...FAN_HE, off: "כבויה", smart_mode: "חכמה", custom: "מותאמת" };
const MODE_DESC = {
  vac_then_mop: "קודם שואב את הכל, חוזר לתחנה ואז יוצא לשטוף. הכי יסודי.",
  vac_and_mop: "שואב ושוטף באותו מעבר. מתאים לניקוי יומי.",
  mop: "רק שטיפה, בלי שאיבה. לפעם אחת.",
  vacuum: "רק שאיבה, המגבים לא יורדים. לפעם אחת.",
};
const ROUTE_HE = { fast: "מהיר", standard: "רגיל", deep_plus: "יסודי" };
const WATER_RANGES = [[3, "מעט מאוד"], [7, "מעט"], [12, "עדין"], [17, "בינוני"], [22, "בינוני+"], [27, "הרבה"], [30, "מקסימום"]];
const waterName = (lvl) => (WATER_RANGES.find(([max]) => lvl <= max) || [0, "מקסימום"])[1];
const waterLevelOf = (s) => (s.water_code > 220 ? s.water_code - 220 : 15);

/** e.g. "שואב בעוצמת טורבו ושוטף, מים: הרבה (26), מסלול רגיל" */
function howText(s) {
  const fan = FAN_ALL_HE[s.fan] || s.fan;
  const lvl = waterLevelOf(s);
  const water = s.water_code > 220 ? `${waterName(lvl)} (${lvl})` : (WATER_ALL_HE[s.water] || s.water);
  const route = ROUTE_HE[s.route] ? `, מסלול ${ROUTE_HE[s.route]}` : "";
  if (s.mode === "vacuum") return `שואב בעוצמת ${fan}${route}`;
  if (s.mode === "mop") return `שוטף, מים: ${water}${route}`;
  if (s.mode === "vac_and_mop") return `שואב בעוצמת ${fan} ושוטף, מים: ${water}${route}`;
  return MODE_HE[s.mode] || "";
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
    headers: { "Content-Type": "application/json" },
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

// ---------------------------------------------------------------- wording
/** Hebrew definite article: "מטבח" -> "המטבח", but "החדר הגדול" stays. */
const def = (name) => {
  if (!/^[א-ת]/.test(name) || name.startsWith("ה")) return name;
  const w = name.split(" ");
  // construct-state names: "חדר אורחים" -> "חדר האורחים", "פינת אוכל" -> "פינת האוכל"
  if (w.length === 2 && ["חדר", "פינת", "חדרון"].includes(w[0]) && !w[1].startsWith("ה")) return `${w[0]} ה${w[1]}`;
  return `ה${name}`;
};
function joinHe(list) {
  const d = list.map(def);
  if (d.length <= 1) return d.join("");
  return `${d.slice(0, -1).join(", ")} ו${d[d.length - 1]}`;
}
function agoShort(ts) {
  if (!ts) return null;
  const d = (Date.now() / 1000 - ts) / 86400;
  if (d < 1 / 24) return "עכשיו";
  if (d < 1) return `לפני ${Math.max(1, Math.round(d * 24))} שע׳`;
  if (d < 1.5) return "אתמול";
  if (d > 30) return "לפני יותר מחודש";
  return `לפני ${Math.round(d)} ימים`;
}
function whenText(days) {
  if (days === null || days === undefined) return "";
  if (days <= 0) return "עכשיו";
  if (days === 1) return "מחר";
  if (days < 14) return `בעוד ${days} ימים`;
  if (days < 60) return `בעוד ${Math.round(days / 7)} שבועות`;
  return `בעוד ${Math.round(days / 30)} חודשים`;
}

/** Decide which picture + headline describes the robot right now. */
function describe(st) {
  const s = st.status;
  const roomsById = Object.fromEntries(st.rooms.map((r) => [r.id, r.name]));
  const current = (st.current_rooms || []).map((id) => roomsById[id]).filter(Boolean);

  if (s.problem) {
    return { mode: "error", head: "Rubi צריך עזרה", sub: s.problem };
  }
  switch (s.state) {
    case "returning_home": case "docking":
      return { mode: "returning", head: "חוזר לתחנה", sub: "סיים לנקות, בדרך הביתה" };
    case "paused":
      return { mode: "paused", head: "מושהה", sub: `ימשיך מאותה נקודה: ${howText(s)}` };
    case "emptying_the_bin":
      return { mode: "dockbusy", head: "מרוקן אבק לתחנה", sub: "עוד כמה שניות וזה נגמר" };
    case "washing_the_mop": case "washing_the_mop_2": case "back_to_dock_washing_duster": case "going_to_wash_the_mop":
      return { mode: "dockbusy", head: "שוטף את המגבים", sub: "התחנה מנקה את המגבים במים נקיים" };
    case "error":
      return { mode: "error", head: "Rubi צריך עזרה", sub: "יש תקלה. כדאי לבדוק אותו." };
    case "device_offline":
      return { mode: "error", head: "Rubi לא מחובר", sub: "בדקו שהוא דלוק ומחובר ל-Wi-Fi" };
  }
  if (s.job_phase === 1 && !s.in_cleaning) {
    return { mode: "dockbusy", head: "סיים לשאוב, עכשיו שטיפה", sub: "שוטף את המגבים ויוצא לשלב השני" };
  }
  if (s.in_cleaning && s.job_phase) {
    const where = current.length ? ` את ${joinHe(current)}` : "";
    const verb = s.job_phase === 1 ? "שואב" : "שוטף";
    return { mode: "cleaning", head: `שלב ${s.job_phase} מתוך 2: ${verb}${where}`, sub: howText(s) };
  }
  if (s.in_cleaning) {
    const head = current.length ? `מנקה את ${joinHe(current)}` : s.state === "cleaning" ? "מנקה את כל הבית" : "מנקה";
    return { mode: "cleaning", head, sub: howText(s) };
  }
  if (s.charging || s.state === "charging" || s.state === "charging_complete") {
    const full = s.battery >= 100;
    const last = st.last_clean ? agoShort(st.last_clean.end || st.last_clean.begin) : null;
    return {
      mode: "docked", full,
      head: full ? "בבית ומוכן לעבודה" : `נטען, ${s.battery}%`,
      sub: last ? `ניקוי אחרון: ${last}` : "",
    };
  }
  return { mode: "idle", full: false, head: "ממתין", sub: "לא על התחנה" };
}

// ---------------------------------------------------------------- render
function render() {
  if (!state) return;
  document.body.classList.remove("loading");
  const offline = Boolean(state.error || state.status.state === "device_offline");
  connectionLost = offline;
  $("conn").className = offline ? "conn bad" : "conn ok";
  $("connectionText").textContent = offline ? "מנותק" : state.demo ? "מצב הדגמה" : "מחובר";
  $("notifyBlock").hidden = state.demo;
  const s = state.status;
  $("robotName").textContent = state.name;

  const d = describe(state);
  const stage = $("stage");
  stage.dataset.mode = d.mode;
  stage.classList.toggle("full", !!d.full);
  $("ring").style.strokeDasharray = `${(RING_LEN * s.battery) / 100} ${RING_LEN}`;
  $("headline").textContent = d.head;
  $("subline").textContent = d.sub;

  const facts = [];
  if (d.mode === "cleaning" || d.mode === "paused") {
    facts.push([Math.round(s.clean_time / 60), "דקות"], [s.clean_area, "מ״ר"], [`${s.battery}%`, "סוללה"]);
  } else {
    const last = state.last_clean ? agoShort(state.last_clean.end || state.last_clean.begin) : "–";
    facts.push([`${s.battery}%`, "סוללה"], [last, "ניקוי אחרון"]);
    const urgent = state.maintenance.filter((m) => m.level === "overdue" || m.level === "soon").length;
    facts.push([urgent || "הכל תקין", urgent ? "לטפל" : "תחזוקה"]);
  }
  $("facts").innerHTML = facts.map(([v, l]) => `<div><dt>${l}</dt><dd>${esc(v)}</dd></div>`).join("");

  // banner: only for things the family must act on
  const problems = [];
  if (s.water_shortage) problems.push("המיכל של המים הנקיים ריק. צריך למלא אותו.");
  if (s.dirty_water_box === "full_not_installed") problems.push("בדקו אם מיכל המים המלוכלכים מלא או חסר.");
  if (s.dirty_water_box === "drain_error") problems.push("התחנה מדווחת על בעיית ניקוז.");
  if (offline) problems.push("אין קשר עם הרובוט. מוצגים הנתונים האחרונים שהתקבלו.");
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
  whole: '<button class="tool" data-open="whole"><svg><use href="#i-whole"/></svg><span>כל הבית</span></button>',
  home: '<button class="tool" data-cmd="home"><svg><use href="#i-dock"/></svg><span>לתחנה</span></button>',
  locate: '<button class="tool" data-cmd="locate"><svg><use href="#i-ping"/></svg><span>איפה אתה?</span></button>',
  cancel: '<button class="tool danger" data-cmd="cancel" data-confirm="לבטל את הניקוי ולהחזיר את Rubi לתחנה?"><svg><use href="#i-stop"/></svg><span>בטל וחזור</span></button>',
};

function renderControls(d) {
  const cta = $("cta");
  cta.classList.remove("secondary");
  let tools = [TOOL.whole, TOOL.home, TOOL.locate];
  if (d.mode === "error") {
    cta.textContent = "טיפלתי, אפשר להמשיך";
    cta.dataset.action = "resolve";
    tools = [TOOL.cancel, TOOL.home, TOOL.locate];
  } else if (d.mode === "cleaning") {
    cta.textContent = "השהה";
    cta.dataset.action = "pause";
    cta.classList.add("secondary");
    tools = [TOOL.cancel, TOOL.locate];
  } else if (d.mode === "paused") {
    cta.textContent = "המשך לנקות";
    cta.dataset.action = "start";
    tools = [TOOL.cancel, TOOL.home, TOOL.locate];
  } else if (d.mode === "returning") {
    cta.textContent = "עצור כאן";
    cta.dataset.action = "stop";
    cta.classList.add("secondary");
    tools = [TOOL.locate];
  } else {
    cta.textContent = "בחירת חדרים לניקוי";
    cta.dataset.action = "rooms";
  }
  const html = tools.join("");
  if ($("tools").innerHTML !== html) $("tools").innerHTML = html;
  $("tools").style.gridTemplateColumns = `repeat(${tools.length}, 1fr)`;
  const homeBtn = document.querySelector('#tools [data-cmd="home"]');
  if (homeBtn) homeBtn.disabled = d.mode === "docked" || d.mode === "dockbusy";
}

// ---------------------------------------------------------------- live run: skip / later
/** "סלון" -> "בסלון", "החדר של הילדים" -> "בחדר של הילדים" */
const inRoom = (name) => (name.startsWith("ה") ? `ב${name.slice(1)}` : `ב${name}`);
function renderRun() {
  const run = state.run;
  $("runBlock").classList.toggle("hidden", !run || !run.rooms.length);
  if (!run || !run.rooms.length) return;
  const names = new Map(state.rooms.map(r => [r.id, r.name]));
  const cleaned = new Set(run.cleaned), later = new Set(run.later), deferred = new Set(run.deferred);
  const cleaning = state.status.in_cleaning;
  const now = cleaning ? run.current : null;
  $("runNow").innerHTML = now != null
    ? `<h4>עכשיו ${esc(inRoom(names.get(now) || "חדר"))}</h4>
       <div class="row"><button class="btn2" data-run="skip">דלג על החדר</button>
       <button class="btn2 primary" data-run="later">לנקות אותו בסוף</button></div>`
    : cleaning ? "<h4>בדרך לחדר הבא</h4>" : `<h4>אחר כך: ${esc(joinHe(run.deferred.map(id => names.get(id) || id)))}</h4>
       <p class="hint start">כש-Rubi יחזור לתחנה הוא ייצא לחדרים שהשארתם לסוף.</p>`;
  const order = run.rooms.filter(id => !deferred.has(id)).concat(run.deferred);
  $("runList").innerHTML = cleaning ? order.map((id, i) => {
    let cls = "", tag = "", action = "";
    if (cleaned.has(id) && !deferred.has(id)) { cls = "done"; tag = "נוקה"; }
    else if (id === now) { cls = "now"; tag = "עכשיו"; }
    else if (deferred.has(id) || later.has(id)) {
      cls = "later"; tag = "בסוף";
      if (later.has(id)) action = `<button class="btn2" data-later="${id}" data-on="0">ביטול</button>`;
    } else action = `<button class="btn2" data-later="${id}" data-on="1">לסוף</button>`;
    return `<li class="${cls}"><span class="num">${cls === "done" ? "✓" : i + 1}</span>
      <span class="name">${esc(names.get(id) || id)}</span><span class="tag">${tag}</span>${action}</li>`;
  }).join("") : "";
}

$("runBlock").onclick = e => {
  const b = e.target.closest("[data-run], [data-later]");
  if (!b) return;
  if (b.dataset.run) {
    const later = b.dataset.run === "later";
    return run(later ? "דילג. יחזור לחדר הזה בסוף" : "דילג על החדר",
               () => api("/api/run/skip", { method: "POST", body: { later } }));
  }
  const on = b.dataset.on === "1";
  run(on ? "החדר עבר לסוף" : "החדר חזר למקומו",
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
  if (connectionLost) return toast("ממתינים לחידוש הקשר עם הרובוט");
  if (!state || (roomIds && !roomIds.length)) return;
  const s = state.status;
  sheet.routine = routine;
  $("routineFields").hidden = !routine;
  $("advanced").open = Boolean(roomIds && !routine);
  sheet.rooms = roomIds;
  sheet.mode = ["vacuum", "vac_and_mop", "mop"].includes(s.mode) ? s.mode : "vac_and_mop";
  sheet.fan = FAN_HE[s.fan] ? s.fan : "max";
  sheet.water = waterLevelOf(s);
  sheet.route = ROUTE_HE[s.route] ? s.route : "standard";
  sheet.repeat = 1;
  sheet.ordered = false;
  sheet.order = [];
  const names = sheet.rooms ? state.rooms.filter((r) => sheet.rooms.includes(r.id)).map((r) => r.name) : [];
  $("sheetTitle").textContent = sheet.rooms ? `לנקות את ${joinHe(names)}` : "לנקות את כל הבית";
  $("sheetSub").textContent = sheet.rooms ? (names.length > 1 ? `${names.length} חדרים` : "חדר אחד") : "כל החדרים במפה";
  if (routine) {
    $("sheetTitle").textContent = routine.id ? "עריכת רוטינה" : "יצירת רוטינה";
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
  $("modeDesc").textContent = MODE_DESC[m];
  seg("fan", fanOpts, FAN_HE);
  seg("repeat", [1, 2], { 1: "פעם אחת", 2: "פעמיים" });
  seg("route", ["fast", "standard", "deep_plus"], ROUTE_HE);
  $("fanName").textContent = FAN_HE[sheet.fan];
  $("routeName").textContent = ROUTE_HE[sheet.route];
  $("waterRange").value = sheet.water;
  $("waterName").textContent = `${waterName(sheet.water)} (${sheet.water})`;
  $("waterWarn").classList.toggle("hidden", sheet.water < 25);
  $("sheetFan").classList.toggle("hidden", m === "mop");
  $("sheetWater").classList.toggle("hidden", m === "vacuum");
  $("sheetRepeat").classList.toggle("hidden", m === "vac_then_mop");
  renderOrder();
  $("sheetGo").textContent = sheet.routine ? "שמירת הרוטינה" : { vacuum: "להתחיל שאיבה", mop: "להתחיל שטיפה", vac_and_mop: "להתחיל שאיבה ושטיפה", vac_then_mop: "להתחיל בשאיבה" }[m];
}
$("waterRange").addEventListener("input", (e) => {
  sheet.water = Number(e.target.value);
  $("waterName").textContent = `${waterName(sheet.water)} (${sheet.water})`;
  $("waterWarn").classList.toggle("hidden", sheet.water < 25);
});

function renderRoutines() {
  const rooms = new Map(state.rooms.map(room => [room.id, room.name]));
  const routines = state.routines || [];
  $("routineList").innerHTML = routines.length ? routines.map(routine => {
    const names = routine.rooms.map(id => rooms.get(id) || "חדר חסר במפה");
    const mode = MODE_HE[routine.mode] || "שאיבה ואחר כך שטיפה";
    const missing = routine.rooms.some(id => !rooms.has(id));
    return `<article class="routine-card"><h4>${esc(routine.name)}</h4>
      <p>${esc(names.join(" · "))} · ${mode}</p>
      <div><button class="btn2 primary" data-routine="run" data-id="${routine.id}" ${missing ? "disabled" : ""}>הפעלה</button>
      <button class="btn2" data-routine="edit" data-id="${routine.id}">עריכה</button>
      <button class="link" data-routine="delete" data-id="${routine.id}">מחיקה</button></div></article>`;
  }).join("") : '<p class="routine-empty">כאן אפשר לשמור חדרים והגדרות ניקוי ולהפעיל אותם יחד מתי שתרצו.</p>';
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
    if (confirm(`למחוק את הרוטינה ״${routine.name}״ משני המכשירים?`))
      run("הרוטינה נמחקה", () => api(url + version, { method: "DELETE" }));
    return;
  }
  run(`הרוטינה ״${routine.name}״ הופעלה`, () => api(url + "/run" + version, { method: "POST" }));
};

function renderAlerts() {
  const alerts = state.maintenance.filter((m) => m.level === "overdue" || m.level === "soon");
  $("alertsBlock").classList.toggle("hidden", alerts.length === 0);
  $("alerts").innerHTML = alerts.map((m) => `
    <a class="alert" href="#maint">
      <span class="mark ${m.level}">!</span>
      <div><b>${esc(m.action)}</b><span>${m.level === "overdue" ? "עבר הזמן" : whenText(m.days_left)}</span></div>
    </a>`).join("");
  const badge = $("maintBadge");
  badge.textContent = alerts.length;
  badge.classList.toggle("hidden", alerts.length === 0);
}

function renderRooms() {
  for (const id of selected) if (!state.rooms.some(r => r.id === id)) selected.delete(id);
  const rooms = [...state.rooms].sort((a, b) => a.name.localeCompare(b.name, "he") || a.id - b.id);
  $("roomList").innerHTML = rooms.map((r) => {
    const last = agoShort(r.last_cleaned);
    return `
    <li class="room ${selected.has(r.id) ? "sel" : ""}">
      <button class="room-choice" data-room="${r.id}" aria-pressed="${selected.has(r.id)}">
        <span class="tick" aria-hidden="true"><svg><use href="#i-check"/></svg></span>
        <span class="room-main"><span class="room-name">${esc(r.name)}</span>
          <span class="room-meta">${last ? `ניקוי אחרון · ${last}` : "טרם תועד ניקוי"}</span></span>
      </button>
      <button class="icon-btn" data-rename="${r.id}" aria-label="שינוי שם החדר ${esc(r.name)}"><svg><use href="#i-edit"/></svg></button>
    </li>`;
  }).join("");
  renderMapLayer();
  const n = selected.size;
  $("btnClearSel").hidden = n === 0;
  $("selCta").classList.toggle("hidden", n === 0);
  $("btnCleanSel").textContent = n === 1
    ? `נקה את ${def(state.rooms.find((r) => selected.has(r.id)).name)}`
    : `נקה ${n} חדרים`;
}

function renderMapLayer() {
  const layer = $("mapLayer");
  floorPlan?.draw(mapMeta?.stale ? new Set() : selected);
  if (!mapMeta || mapMeta.stale || !state) { layer.innerHTML = ""; return; }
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
  if (inBounds(dock) && !docked) html += `<span class="dock-pin" role="img" aria-label="תחנת העגינה" style="${pos(dock)}">⌂</span>`;
  if (inBounds(bot)) html += `<span class="robot-pin" role="img" aria-label="${docked ? "הרובוט בתחנה" : "מיקום הרובוט"}" style="${pos(bot)}"></span>`;
  if (layer.innerHTML !== html) layer.innerHTML = html;
}

function gauge(pct, level) {
  const r = 22, len = 2 * Math.PI * r;
  const color = { overdue: "var(--red)", soon: "var(--amber)", plan: "var(--amber)", ok: "var(--accent)" }[level];
  return `<div class="gauge"><svg viewBox="0 0 52 52"><circle class="track" cx="26" cy="26" r="${r}"/>
    <circle class="val" cx="26" cy="26" r="${r}" stroke="${color}" stroke-dasharray="${(len * Math.max(pct, 3)) / 100} ${len}"/></svg>
    <span>${pct}%</span></div>`;
}

function renderMaint() {
  const unitHe = { hours: "שעות", washes: "שטיפות", times: "ריקונים" };
  $("maintList").innerHTML = state.maintenance.map((m) => {
    const when = m.level === "overdue" ? "עבר הזמן" : (m.days_left != null ? whenText(m.days_left) : "");
    const sub = m.left <= 0 ? `חרג ב-${Math.abs(m.left)} ${unitHe[m.unit]}` : `נשארו ${m.left} מתוך ${m.total} ${unitHe[m.unit]}`;
    return `
    <li class="mi">
      ${gauge(m.percent, m.level)}
      <div class="mi-main">
        <div class="mi-title">${esc(m.label)}</div>
        <div class="mi-when ${m.level}">${when}</div>
        <div class="mi-sub">${sub}</div>
      </div>
      ${m.resettable ? `<button class="done-btn" data-reset="${m.key}">טופל</button>` : ""}
    </li>`;
  }).join("");

  const dock = state.dock || {};
  const bagStates = { okay: "תקינה", full: "השקית מלאה", not_installed: "יש לבדוק שהשקית מותקנת" };
  const bagText = bagStates[dock.dust_bag] || "מצב השקית אינו ידוע";
  let count = "טרם התקבל מונה ריקונים";
  if (dock.empties_since_change != null) count = `${dock.empties_since_change} ריקונים מאז ההחלפה שתועדה`;
  else if (dock.empties != null) count = `${dock.empties} ריקונים במונה התחנה`;
  $("dockRow").innerHTML = `<div class="mi-main"><div class="mi-title">שקית האבק בתחנה</div>
    <div class="mi-when">${bagText}</div><div class="mi-sub">${count}</div></div>
    <button class="done-btn" data-bag-change>החלפנו שקית</button>`;
  const events = state.maintenance_history || [];
  const labels = Object.fromEntries(state.maintenance.map(item => [item.key, item.label]));
  const dateFormat = new Intl.DateTimeFormat("he-IL", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
  $("journal").innerHTML = events.length ? events.map(event =>
    `<li><b>${event.part === "dust_bag" ? "החלפת שקית אבק" : esc(labels[event.part] || "טיפול בחלק")}</b>
    <time>${dateFormat.format(event.ts * 1000)}</time></li>`).join("")
    : "<li>כשתסמנו טיפול או החלפת שקית, התאריך יופיע כאן בשני הטלפונים.</li>";

  const u = state.usage;
  $("rateHint").textContent = u.cleans
    ? `התחזית מבוססת על ${u.cleans} ניקויים ב-${Math.round(u.days)} הימים האחרונים, בממוצע ${Math.round(u.hours * 60)} דקות ביום.`
    : "התחזית תופיע אחרי שייאספו כמה ניקויים.";
  $("stats").innerHTML = `
    <div class="stat"><b>${u.total_cleans ?? "–"}</b><span>ניקויים</span></div>
    <div class="stat"><b>${u.total_hours ?? "–"}</b><span>שעות עבודה</span></div>
    <div class="stat"><b>${u.total_area ? Math.round(u.total_area).toLocaleString("he-IL") : "–"}</b><span>מ״ר שנוקו</span></div>
    <div class="stat"><b>${u.cleans ? (u.cleans / Math.max(u.days, 1) * 7).toFixed(1) : "–"}</b><span>ניקויים בשבוע</span></div>`;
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
    render();
  } catch (e) {
    if (sequence !== readSequence) return;
    loadState.fails = (loadState.fails || 0) + 1;
    connectionLost = true;
    if (!state) {
      $("headline").textContent = loadState.fails > 6 ? "לא מצליח להתחבר ל-Rubi" : "מתחבר ל-Rubi…";
      $("subline").textContent = loadState.fails > 6 ? e.message : "זה יכול לקחת עד דקה";
    } else {
      $("conn").className = "conn bad";
      $("connectionText").textContent = "מנותק";
      $("banner").textContent = "אין קשר עם השרת. מוצגים הנתונים מהחיבור האחרון.";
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
    $("mapMessage").textContent = next.stale ? "מוצגת מפה שמורה. לבחירת חדרים השתמשו ברשימה למטה." : "";
    $("mapMessage").hidden = !next.stale;
    renderMapLayer();
  } catch {
    if (mapMeta) mapMeta.stale = true;
    renderMapLayer();
    $("mapMessage").textContent = floorPlan ? "מוצגת מפה שמורה. לבחירת חדרים השתמשו ברשימה למטה." : "המפה אינה זמינה כרגע. אפשר לבחור חדרים מהרשימה.";
    $("mapMessage").hidden = false;
  }
  finally { loadingMap = false; }
}

$("mapZoom").onclick = () => {
  const viewport = $("mapViewport");
  const zoomed = viewport.classList.toggle("zoomed");
  $("mapZoom").textContent = zoomed ? "הצגת כל המפה" : "הגדלה";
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
  if (connectionLost) return toast("ממתינים לחידוש הקשר עם הרובוט");
  if (actionPending) return;
  actionPending = true;
  try {
    await fn();
    toast(label);
    await loadState(true);
  } catch (e) {
    toast(`לא הצליח: ${e.message}`, 4000);
  } finally {
    actionPending = false;
  }
}
const CMD_TOAST = { start: "ממשיך לנקות", pause: "הושהה", home: "חוזר לתחנה", locate: "Rubi מצפצף", stop: "נעצר", cancel: "הניקוי בוטל, חוזר לתחנה" };
const cmd = (c) => run(CMD_TOAST[c], () => api(`/api/cmd/${c}`, { method: "POST" }));

$("cta").onclick = () => {
  const a = $("cta").dataset.action;
  if (a === "rooms") { location.hash = "rooms"; return; }
  if (a === "resolve") return run("סומן כטופל", () => api("/api/resolve", { method: "POST" }));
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
    if (confirm("לתעד שהחלפתם עכשיו את שקית האבק?")) {
      return run("ההחלפה נשמרה ביומן", () => api("/api/maintenance/dust-bag/replacement", { method: "POST" }));
    }
    return;
  }
  const reset = ev.target.closest("[data-reset]");
  if (reset) {
    const m = state.maintenance.find((x) => x.key === reset.dataset.reset);
    if (!confirm(`לסמן ש"${m.label}" טופל? המונה יתאפס.`)) return;
    return run("סומן כטופל", () => api(`/api/maintenance/${m.key}/reset`, { method: "POST" }));
  }
  const ren = ev.target.closest("[data-rename]");
  if (ren) {
    const r = state.rooms.find((x) => x.id === Number(ren.dataset.rename));
    const name = prompt("שם החדר:", r.name);
    if (name && name.trim()) run("השם נשמר", () => api(`/api/rooms/${r.id}`, { method: "PUT", body: { name } }));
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
    if (!body.name) { $("routineName").focus(); return toast("תנו לרוטינה שם"); }
    if (!body.rooms.length) return toast("בחרו לפחות חדר אחד");
    const url = routine.id ? `/api/routines/${routine.id}?revision=${routine.revision}` : "/api/routines";
    return run("הרוטינה נשמרה", async () => {
      await api(url, { method: routine.id ? "PUT" : "POST", body });
      closeSheet();
    });
  }
  const label = sheet.mode === "mop" ? "יוצא לשטוף" : "יוצא לנקות";
  closeSheet();
  run(label, async () => {
    await api("/api/clean", { method: "POST", body });
    if (body.rooms) { selected.clear(); renderRooms(); }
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
  try { await navigator.clipboard.writeText($("topic").textContent); toast("הועתק"); }
  catch { toast("סמנו את הטקסט והעתיקו ידנית"); }
};
$("btnTestNotify").onclick = () => run("נשלחה התראת ניסיון", () => api("/api/notify/test", { method: "POST" }));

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
// ---------------------------------------------------------------- polling
loadState();
showTab(location.hash.slice(1));
setInterval(() => { if (!document.hidden) loadState(); }, 8000);
setInterval(() => { if (!document.hidden && currentTab === "rooms") loadMap(); }, 20000);
document.addEventListener("visibilitychange", () => { if (!document.hidden) loadState(); });
