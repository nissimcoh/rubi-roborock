"use strict";
/* Rubi wording in English and Hebrew. Each phone keeps its own choice (localStorage). */

const LANGS = ["en", "he"];
const LANG = (() => {
  try {
    const saved = localStorage.getItem("rubi.lang");
    if (LANGS.includes(saved)) return saved;
  } catch {}
  return /^(he|iw)\b/i.test(navigator.language || "") ? "he" : "en";
})();
const LANG_CHOSEN = (() => { try { return LANGS.includes(localStorage.getItem("rubi.lang")); } catch { return false; } })();
const LOCALE = LANG === "he" ? "he-IL" : "en-US";
document.documentElement.lang = LANG;
document.documentElement.dir = LANG === "he" ? "rtl" : "ltr";

const STRINGS = {
  en: {
    // chrome
    "nav.label": "Navigation", "nav.home": "Home", "nav.rooms": "Rooms", "nav.routines": "Routines", "nav.maint": "Care",
    "lang.switch": "עברית", "lang.switchLabel": "החלפה לעברית",
    "conn.connecting": "Connecting", "conn.offline": "Offline", "conn.demo": "Demo mode", "conn.online": "Connected",
    // home
    "home.connecting": "Connecting to Rubi…", "home.cantConnect": "Can't reach Rubi", "home.mayTake": "This can take up to a minute",
    "home.soon": "Coming up", "head.help": "Rubi needs help", "head.returning": "Heading back to the dock",
    "sub.returning": "Done cleaning, on the way home", "head.paused": "Paused", "sub.paused": "Will resume from the same spot: {how}",
    "head.emptying": "Emptying dust into the dock", "sub.emptying": "Just a few more seconds",
    "head.washing": "Washing the mops", "sub.washing": "The dock is rinsing the mops with clean water",
    "sub.error": "Something's wrong. Take a look at it.", "head.offline": "Rubi is offline",
    "sub.offline": "Check that it's on and connected to Wi‑Fi",
    "head.phase2": "Vacuuming done, mopping next", "sub.phase2": "Washing the mops, then heading out again",
    "head.phase": "Step {n} of 2: {verb}{where}", "verb.vacuum": "vacuuming", "verb.mop": "mopping", "where": " {rooms}",
    "head.cleaningRooms": "Cleaning {rooms}", "head.cleaningHome": "Cleaning the whole home", "head.cleaning": "Cleaning",
    "head.ready": "Home and ready", "head.charging": "Charging, {pct}%", "sub.last": "Last clean: {when}",
    "head.idle": "Waiting", "sub.idle": "Not on the dock",
    "fact.min": "min", "fact.area": "m²", "fact.battery": "Battery", "fact.last": "Last clean", "fact.allGood": "All good",
    "fact.todo": "To do", "fact.care": "Care",
    "banner.water": "The clean water tank is empty. Please refill it.",
    "banner.dirty": "Check whether the dirty water tank is full or missing.",
    "banner.drain": "The dock reports a drainage problem.",
    "banner.offline": "No connection to the robot. Showing the last data received.",
    "banner.server": "No connection to the server. Showing data from the last connection.",
    // controls
    "tool.whole": "Whole home", "tool.home": "Dock", "tool.locate": "Find me", "tool.cancel": "Cancel & dock",
    "confirm.cancel": "Cancel cleaning and send Rubi back to the dock?",
    "cta.resolve": "Fixed it, carry on", "cta.pause": "Pause", "cta.resume": "Resume cleaning", "cta.stop": "Stop here",
    "cta.rooms": "Choose rooms to clean",
    // live run
    "run.now": "Now in {room}", "run.room": "a room", "run.skip": "Skip this room", "run.later": "Clean it last",
    "run.next": "On the way to the next room", "run.after": "Next: {rooms}",
    "run.afterHint": "When Rubi is back on the dock it will head out to the rooms you left for last.",
    "run.done": "Done", "run.nowTag": "Now", "run.lastTag": "At the end", "run.undo": "Undo", "run.toEnd": "Do last",
    "toast.skippedLater": "Skipped. Rubi will come back to this room at the end", "toast.skipped": "Room skipped",
    "toast.movedEnd": "Room moved to the end", "toast.movedBack": "Room is back in its place",
    // sheet
    "mode.vacuum": "Vacuum", "mode.vac_and_mop": "Vacuum & mop", "mode.mop": "Mop", "mode.vac_then_mop": "Vacuum, then mop",
    "modeBtn.vac_then_mop": "Vacuum first", "modeBtn.vac_and_mop": "Together", "modeBtn.mop": "Mop only", "modeBtn.vacuum": "Vacuum only",
    "desc.vac_then_mop": "Vacuums everything, returns to the dock, then goes out again to mop. The most thorough.",
    "desc.vac_and_mop": "Vacuums and mops in one pass. Good for everyday cleaning.",
    "desc.mop": "Mopping only, no vacuuming. Just this once.",
    "desc.vacuum": "Vacuuming only, the mops stay up. Just this once.",
    "fan.quiet": "Quiet", "fan.balanced": "Balanced", "fan.turbo": "Turbo", "fan.max": "Max", "fan.max_plus": "Max+",
    "fan.off": "Off", "fan.smart_mode": "Smart", "fan.custom": "Custom",
    "route.fast": "Fast", "route.standard": "Standard", "route.deep_plus": "Deep",
    "water.1": "Very little", "water.2": "Little", "water.3": "Gentle", "water.4": "Medium", "water.5": "Medium+",
    "water.6": "A lot", "water.7": "Maximum",
    "waterMode.slight": "Very little", "waterMode.low": "Little", "waterMode.gentle": "Gentle", "waterMode.medium": "Medium",
    "waterMode.moderate": "Medium+", "waterMode.high": "A lot", "waterMode.extreme": "Maximum",
    "how.route": ", {route} route", "how.vacuum": "Vacuuming at {fan}{route}", "how.mop": "Mopping, water: {water}{route}",
    "how.both": "Vacuuming at {fan} and mopping, water: {water}{route}",
    "sheet.clean": "Clean", "sheet.cleanRooms": "Clean {rooms}", "sheet.cleanHome": "Clean the whole home",
    "sheet.nRooms": "{n} rooms", "sheet.oneRoom": "1 room", "sheet.allRooms": "Every room on the map",
    "sheet.editRoutine": "Edit routine", "sheet.newRoutine": "New routine",
    "sheet.routineName": "Routine name", "sheet.routinePh": "e.g. After dinner", "sheet.whichRooms": "Which rooms?",
    "sheet.advanced": "Advanced cleaning options", "sheet.fan": "Suction", "sheet.water": "Water",
    "sheet.waterWarn": "Lots of water can leave marks and make it slip", "sheet.repeat": "Passes",
    "sheet.once": "Once", "sheet.twice": "Twice", "sheet.route": "Route",
    "sheet.order": "Clean in my order", "sheet.orderHint": "Tap rooms in the order Rubi should clean them. Rooms without a number go last.",
    "sheet.orderReset": "Start over", "sheet.cancel": "Cancel", "sheet.start": "Start",
    "sheet.saveRoutine": "Save routine", "go.vacuum": "Start vacuuming", "go.mop": "Start mopping",
    "go.vac_and_mop": "Start vacuuming & mopping", "go.vac_then_mop": "Start with vacuuming",
    "toast.nameRoutine": "Give the routine a name", "toast.pickRoom": "Choose at least one room",
    "toast.routineSaved": "Routine saved", "toast.mopping": "Heading out to mop", "toast.cleaning": "Heading out to clean",
    // routines
    "routines.title": "Our routines", "routines.new": "New routine", "routines.missingRoom": "Room missing from the map",
    "routines.run": "Run", "routines.edit": "Edit", "routines.delete": "Delete",
    "routines.empty": "Save rooms and cleaning settings here, and run them together whenever you like.",
    "routines.confirmDelete": "Delete the routine “{name}” from both phones?", "routines.deleted": "Routine deleted",
    "routines.started": "Routine “{name}” started",
    // rooms
    "rooms.map": "Home map", "rooms.camera": "Camera", "rooms.zoom": "Zoom", "rooms.fit": "Show whole map",
    "rooms.loadingMap": "Loading the map…", "rooms.tapHint": "Tap a room to select it for cleaning",
    "rooms.title": "Rooms", "rooms.clear": "Clear selection", "rooms.cleanSel": "Clean selected rooms",
    "rooms.cleanOne": "Clean {room}", "rooms.cleanN": "Clean {n} rooms",
    "rooms.last": "Last clean · {when}", "rooms.never": "No cleaning recorded yet", "rooms.rename": "Rename {room}",
    "rooms.renamePrompt": "Room name:", "rooms.renamed": "Name saved",
    "map.dock": "Charging dock", "map.robotDocked": "Robot on the dock", "map.robot": "Robot location",
    "map.saved": "Showing a saved map. Use the list below to choose rooms.",
    "map.unavailable": "The map isn't available right now. You can choose rooms from the list.",
    // time
    "ago.now": "just now", "ago.hours": "{n} h ago", "ago.yesterday": "yesterday", "ago.month": "over a month ago",
    "ago.days": "{n} days ago", "in.now": "now", "in.tomorrow": "tomorrow", "in.days": "in {n} days",
    "in.weeks": "in {n} weeks", "in.months": "in {n} months",
    // care
    "care.soon": "Coming up", "care.parts": "Parts", "care.overdue": "Overdue",
    "unit.hours": "hours", "unit.washes": "washes", "unit.times": "emptyings",
    "care.over": "Over by {n} {unit}", "care.left": "{left} of {total} {unit} left", "care.done": "Done",
    "bag.title": "Dock dust bag", "bag.okay": "OK", "bag.full": "The bag is full", "bag.not_installed": "Check that the bag is installed",
    "bag.unknown": "Bag status unknown", "bag.noCount": "No emptying count yet", "bag.since": "{n} emptyings since the recorded change",
    "bag.counter": "{n} emptyings on the dock counter", "bag.changed": "We changed the bag",
    "bag.confirm": "Record that you just changed the dust bag?", "bag.saved": "Change saved to the log",
    "journal.title": "Care log", "journal.bag": "Dust bag changed", "journal.part": "Part serviced",
    "journal.empty": "When you mark a part as done or change the bag, the date shows up here on both phones.",
    "rate.based": "Forecast based on {n} cleans over the last {days} days, about {min} minutes a day.",
    "rate.none": "The forecast appears once a few cleans are recorded.",
    "stats.title": "So far", "stats.cleans": "Cleans", "stats.hours": "Hours", "stats.area": "m² cleaned", "stats.week": "Cleans a week",
    "reset.confirm": "Mark “{part}” as done? Its counter will reset.", "toast.markedDone": "Marked as done",
    // notifications
    "notify.title": "Phone notifications",
    "notify.intro": "Get a message when Rubi gets stuck, needs water or a part, and when it finishes cleaning.",
    "notify.step1": "Install the free <b>ntfy</b> app on your phone.", "notify.step2": "Tap + and add this topic:",
    "notify.copy": "Copy", "notify.test": "Send a test notification", "notify.copied": "Copied",
    "notify.copyManual": "Select the text and copy it", "notify.sent": "Test notification sent",
    // generic
    "toast.waiting": "Waiting for the robot connection to come back", "toast.failed": "Didn't work: {msg}",
    "cmd.start": "Resuming", "cmd.pause": "Paused", "cmd.home": "Heading to the dock", "cmd.locate": "Rubi is beeping",
    "cmd.stop": "Stopped", "cmd.cancel": "Cleaning cancelled, heading to the dock", "cmd.resolved": "Marked as fixed",
    // camera
    "cam.title": "Rubi's camera", "cam.close": "Close", "cam.drawHint": "Draw the viewing pattern you set in the Roborock app",
    "cam.patternLabel": "Draw pattern", "cam.pinLabel": "Roborock viewing code", "cam.open": "Open live view",
    "cam.usePin": "I have a number code", "cam.usePattern": "I have a pattern", "cam.live": "Live",
    "cam.full": "Full screen", "cam.exitFull": "Exit full screen", "cam.listen": "Listen", "cam.talk": "Hold to talk",
    "cam.talking": "Talking…", "cam.drive": "Drive", "cam.joystick": "Joystick: drag to drive, let go to stop",
    "cam.rotate": "Turn your phone for full screen", "cam.noImage": "No picture from the robot. You can try again.",
    "cam.lost": "The camera connection dropped.", "cam.stopped": "The stream stopped. You can reconnect.",
    "cam.playFailed": "Couldn't play the video.", "cam.driving": "Manual driving",
    "cam.demo": "The camera works when connected to your own robot.", "cam.https": "To watch, open Rubi over HTTPS.",
    "cam.connecting": "Connecting to the camera…", "cam.iphone": "Couldn't open the stream on this phone.",
    "cam.closed": "The camera connection closed.", "cam.short": "The pattern needs to pass through at least 4 dots.",
    "cam.mic": "Allow microphone access", "cam.startDrive": "Starting drive…",
  },
  he: {
    "nav.label": "ניווט", "nav.home": "בית", "nav.rooms": "חדרים", "nav.routines": "רוטינות", "nav.maint": "תחזוקה",
    "lang.switch": "English", "lang.switchLabel": "Switch to English",
    "conn.connecting": "מתחבר", "conn.offline": "מנותק", "conn.demo": "מצב הדגמה", "conn.online": "מחובר",
    "home.connecting": "מתחבר ל-Rubi…", "home.cantConnect": "לא מצליח להתחבר ל-Rubi", "home.mayTake": "זה יכול לקחת עד דקה",
    "home.soon": "לטפל בקרוב", "head.help": "Rubi צריך עזרה", "head.returning": "חוזר לתחנה",
    "sub.returning": "סיים לנקות, בדרך הביתה", "head.paused": "מושהה", "sub.paused": "ימשיך מאותה נקודה: {how}",
    "head.emptying": "מרוקן אבק לתחנה", "sub.emptying": "עוד כמה שניות וזה נגמר",
    "head.washing": "שוטף את המגבים", "sub.washing": "התחנה מנקה את המגבים במים נקיים",
    "sub.error": "יש תקלה. כדאי לבדוק אותו.", "head.offline": "Rubi לא מחובר",
    "sub.offline": "בדקו שהוא דלוק ומחובר ל-Wi-Fi",
    "head.phase2": "סיים לשאוב, עכשיו שטיפה", "sub.phase2": "שוטף את המגבים ויוצא לשלב השני",
    "head.phase": "שלב {n} מתוך 2: {verb}{where}", "verb.vacuum": "שואב", "verb.mop": "שוטף", "where": " את {rooms}",
    "head.cleaningRooms": "מנקה את {rooms}", "head.cleaningHome": "מנקה את כל הבית", "head.cleaning": "מנקה",
    "head.ready": "בבית ומוכן לעבודה", "head.charging": "נטען, {pct}%", "sub.last": "ניקוי אחרון: {when}",
    "head.idle": "ממתין", "sub.idle": "לא על התחנה",
    "fact.min": "דקות", "fact.area": "מ״ר", "fact.battery": "סוללה", "fact.last": "ניקוי אחרון", "fact.allGood": "הכל תקין",
    "fact.todo": "לטפל", "fact.care": "תחזוקה",
    "banner.water": "המיכל של המים הנקיים ריק. צריך למלא אותו.",
    "banner.dirty": "בדקו אם מיכל המים המלוכלכים מלא או חסר.",
    "banner.drain": "התחנה מדווחת על בעיית ניקוז.",
    "banner.offline": "אין קשר עם הרובוט. מוצגים הנתונים האחרונים שהתקבלו.",
    "banner.server": "אין קשר עם השרת. מוצגים הנתונים מהחיבור האחרון.",
    "tool.whole": "כל הבית", "tool.home": "לתחנה", "tool.locate": "איפה אתה?", "tool.cancel": "בטל וחזור",
    "confirm.cancel": "לבטל את הניקוי ולהחזיר את Rubi לתחנה?",
    "cta.resolve": "טיפלתי, אפשר להמשיך", "cta.pause": "השהה", "cta.resume": "המשך לנקות", "cta.stop": "עצור כאן",
    "cta.rooms": "בחירת חדרים לניקוי",
    "run.now": "עכשיו {room}", "run.room": "חדר", "run.skip": "דלג על החדר", "run.later": "לנקות אותו בסוף",
    "run.next": "בדרך לחדר הבא", "run.after": "אחר כך: {rooms}",
    "run.afterHint": "כש-Rubi יחזור לתחנה הוא ייצא לחדרים שהשארתם לסוף.",
    "run.done": "נוקה", "run.nowTag": "עכשיו", "run.lastTag": "בסוף", "run.undo": "ביטול", "run.toEnd": "לסוף",
    "toast.skippedLater": "דילג. יחזור לחדר הזה בסוף", "toast.skipped": "דילג על החדר",
    "toast.movedEnd": "החדר עבר לסוף", "toast.movedBack": "החדר חזר למקומו",
    "mode.vacuum": "שאיבה", "mode.vac_and_mop": "שאיבה ושטיפה", "mode.mop": "שטיפה", "mode.vac_then_mop": "שאיבה ואחר כך שטיפה",
    "modeBtn.vac_then_mop": "קודם שאיבה", "modeBtn.vac_and_mop": "ביחד", "modeBtn.mop": "רק שטיפה", "modeBtn.vacuum": "רק שאיבה",
    "desc.vac_then_mop": "קודם שואב את הכל, חוזר לתחנה ואז יוצא לשטוף. הכי יסודי.",
    "desc.vac_and_mop": "שואב ושוטף באותו מעבר. מתאים לניקוי יומי.",
    "desc.mop": "רק שטיפה, בלי שאיבה. לפעם אחת.",
    "desc.vacuum": "רק שאיבה, המגבים לא יורדים. לפעם אחת.",
    "fan.quiet": "שקט", "fan.balanced": "רגיל", "fan.turbo": "טורבו", "fan.max": "חזק", "fan.max_plus": "מקס+",
    "fan.off": "כבויה", "fan.smart_mode": "חכמה", "fan.custom": "מותאמת",
    "route.fast": "מהיר", "route.standard": "רגיל", "route.deep_plus": "יסודי",
    "water.1": "מעט מאוד", "water.2": "מעט", "water.3": "עדין", "water.4": "בינוני", "water.5": "בינוני+",
    "water.6": "הרבה", "water.7": "מקסימום",
    "waterMode.slight": "מעט מאוד", "waterMode.low": "מעט", "waterMode.gentle": "עדין", "waterMode.medium": "בינוני",
    "waterMode.moderate": "בינוני+", "waterMode.high": "הרבה", "waterMode.extreme": "מקסימום",
    "how.route": ", מסלול {route}", "how.vacuum": "שואב בעוצמת {fan}{route}", "how.mop": "שוטף, מים: {water}{route}",
    "how.both": "שואב בעוצמת {fan} ושוטף, מים: {water}{route}",
    "sheet.clean": "לנקות", "sheet.cleanRooms": "לנקות את {rooms}", "sheet.cleanHome": "לנקות את כל הבית",
    "sheet.nRooms": "{n} חדרים", "sheet.oneRoom": "חדר אחד", "sheet.allRooms": "כל החדרים במפה",
    "sheet.editRoutine": "עריכת רוטינה", "sheet.newRoutine": "יצירת רוטינה",
    "sheet.routineName": "שם הרוטינה", "sheet.routinePh": "למשל אחרי הארוחה", "sheet.whichRooms": "אילו חדרים לנקות?",
    "sheet.advanced": "אפשרויות ניקוי מתקדמות", "sheet.fan": "עוצמת שאיבה", "sheet.water": "כמות מים",
    "sheet.waterWarn": "הרבה מים יכולים להשאיר סימנים ולגרום לו להחליק", "sheet.repeat": "כמה פעמים לעבור",
    "sheet.once": "פעם אחת", "sheet.twice": "פעמיים", "sheet.route": "מסלול",
    "sheet.order": "חשוב לי הסדר", "sheet.orderHint": "געו בחדרים לפי הסדר שבו Rubi ינקה אותם. חדר בלי מספר ינוקה בסוף.",
    "sheet.orderReset": "מספור מחדש", "sheet.cancel": "ביטול", "sheet.start": "התחל",
    "sheet.saveRoutine": "שמירת הרוטינה", "go.vacuum": "להתחיל שאיבה", "go.mop": "להתחיל שטיפה",
    "go.vac_and_mop": "להתחיל שאיבה ושטיפה", "go.vac_then_mop": "להתחיל בשאיבה",
    "toast.nameRoutine": "תנו לרוטינה שם", "toast.pickRoom": "בחרו לפחות חדר אחד",
    "toast.routineSaved": "הרוטינה נשמרה", "toast.mopping": "יוצא לשטוף", "toast.cleaning": "יוצא לנקות",
    "routines.title": "הרוטינות שלנו", "routines.new": "יצירת רוטינה", "routines.missingRoom": "חדר חסר במפה",
    "routines.run": "הפעלה", "routines.edit": "עריכה", "routines.delete": "מחיקה",
    "routines.empty": "כאן אפשר לשמור חדרים והגדרות ניקוי ולהפעיל אותם יחד מתי שתרצו.",
    "routines.confirmDelete": "למחוק את הרוטינה ״{name}״ משני המכשירים?", "routines.deleted": "הרוטינה נמחקה",
    "routines.started": "הרוטינה ״{name}״ הופעלה",
    "rooms.map": "מפת הבית", "rooms.camera": "מצלמה", "rooms.zoom": "הגדלה", "rooms.fit": "הצגת כל המפה",
    "rooms.loadingMap": "טוען את המפה…", "rooms.tapHint": "געו בחדר כדי לבחור אותו לניקוי",
    "rooms.title": "חדרים", "rooms.clear": "ביטול בחירה", "rooms.cleanSel": "נקה חדרים נבחרים",
    "rooms.cleanOne": "נקה את {room}", "rooms.cleanN": "נקה {n} חדרים",
    "rooms.last": "ניקוי אחרון · {when}", "rooms.never": "טרם תועד ניקוי", "rooms.rename": "שינוי שם החדר {room}",
    "rooms.renamePrompt": "שם החדר:", "rooms.renamed": "השם נשמר",
    "map.dock": "תחנת העגינה", "map.robotDocked": "הרובוט בתחנה", "map.robot": "מיקום הרובוט",
    "map.saved": "מוצגת מפה שמורה. לבחירת חדרים השתמשו ברשימה למטה.",
    "map.unavailable": "המפה אינה זמינה כרגע. אפשר לבחור חדרים מהרשימה.",
    "ago.now": "עכשיו", "ago.hours": "לפני {n} שע׳", "ago.yesterday": "אתמול", "ago.month": "לפני יותר מחודש",
    "ago.days": "לפני {n} ימים", "in.now": "עכשיו", "in.tomorrow": "מחר", "in.days": "בעוד {n} ימים",
    "in.weeks": "בעוד {n} שבועות", "in.months": "בעוד {n} חודשים",
    "care.soon": "לטפל בקרוב", "care.parts": "מצב החלקים", "care.overdue": "עבר הזמן",
    "unit.hours": "שעות", "unit.washes": "שטיפות", "unit.times": "ריקונים",
    "care.over": "חרג ב-{n} {unit}", "care.left": "נשארו {left} מתוך {total} {unit}", "care.done": "טופל",
    "bag.title": "שקית האבק בתחנה", "bag.okay": "תקינה", "bag.full": "השקית מלאה", "bag.not_installed": "יש לבדוק שהשקית מותקנת",
    "bag.unknown": "מצב השקית אינו ידוע", "bag.noCount": "טרם התקבל מונה ריקונים", "bag.since": "{n} ריקונים מאז ההחלפה שתועדה",
    "bag.counter": "{n} ריקונים במונה התחנה", "bag.changed": "החלפנו שקית",
    "bag.confirm": "לתעד שהחלפתם עכשיו את שקית האבק?", "bag.saved": "ההחלפה נשמרה ביומן",
    "journal.title": "יומן תחזוקה", "journal.bag": "החלפת שקית אבק", "journal.part": "טיפול בחלק",
    "journal.empty": "כשתסמנו טיפול או החלפת שקית, התאריך יופיע כאן בשני הטלפונים.",
    "rate.based": "התחזית מבוססת על {n} ניקויים ב-{days} הימים האחרונים, בממוצע {min} דקות ביום.",
    "rate.none": "התחזית תופיע אחרי שייאספו כמה ניקויים.",
    "stats.title": "עד היום", "stats.cleans": "ניקויים", "stats.hours": "שעות עבודה", "stats.area": "מ״ר שנוקו", "stats.week": "ניקויים בשבוע",
    "reset.confirm": "לסמן ש״{part}״ טופל? המונה יתאפס.", "toast.markedDone": "סומן כטופל",
    "notify.title": "התראות לטלפון",
    "notify.intro": "תקבלו הודעה כש-Rubi נתקע, כשצריך למלא מים או לטפל בחלק, וכשהוא מסיים לנקות.",
    "notify.step1": "מתקינים בטלפון את האפליקציה <b>ntfy</b> (חינם).", "notify.step2": "לוחצים + ומוסיפים את הנושא הזה:",
    "notify.copy": "העתק", "notify.test": "שלח התראת ניסיון", "notify.copied": "הועתק",
    "notify.copyManual": "סמנו את הטקסט והעתיקו ידנית", "notify.sent": "נשלחה התראת ניסיון",
    "toast.waiting": "ממתינים לחידוש הקשר עם הרובוט", "toast.failed": "לא הצליח: {msg}",
    "cmd.start": "ממשיך לנקות", "cmd.pause": "הושהה", "cmd.home": "חוזר לתחנה", "cmd.locate": "Rubi מצפצף",
    "cmd.stop": "נעצר", "cmd.cancel": "הניקוי בוטל, חוזר לתחנה", "cmd.resolved": "סומן כטופל",
    "cam.title": "המצלמה של רובי", "cam.close": "סגירה", "cam.drawHint": "ציירו את תבנית הצפייה שהגדרתם באפליקציית Roborock",
    "cam.patternLabel": "ציור תבנית", "cam.pinLabel": "קוד הצפייה של Roborock", "cam.open": "פתיחת שידור",
    "cam.usePin": "יש לי קוד מספרי", "cam.usePattern": "יש לי תבנית", "cam.live": "שידור חי",
    "cam.full": "מסך מלא", "cam.exitFull": "יציאה ממסך מלא", "cam.listen": "שמע", "cam.talk": "החזיקו לדבר",
    "cam.talking": "מדבר…", "cam.drive": "נהיגה", "cam.joystick": "ג׳ויסטיק: גררו כדי לנסוע, שחררו כדי לעצור",
    "cam.rotate": "סובבו את הטלפון למסך מלא", "cam.noImage": "לא התקבלה תמונה מהרובוט. אפשר לנסות שוב.",
    "cam.lost": "הקשר למצלמה נותק.", "cam.stopped": "השידור נעצר. אפשר להתחבר מחדש.",
    "cam.playFailed": "לא הצלחנו להפעיל את הווידאו.", "cam.driving": "נהיגה ידנית",
    "cam.demo": "מצלמה זמינה בחיבור לרובוט הביתי.", "cam.https": "לצפייה פתחו את Rubi בכתובת HTTPS.",
    "cam.connecting": "מתחבר למצלמה…", "cam.iphone": "לא הצלחנו לפתוח את השידור באייפון.",
    "cam.closed": "הקשר למצלמה נסגר.", "cam.short": "התבנית צריכה לעבור דרך לפחות 4 נקודות.",
    "cam.mic": "צריך לאשר גישה למיקרופון", "cam.startDrive": "מפעיל נהיגה…",
  },
};

/** T("rooms.cleanN", { n: 3 }) -> "Clean 3 rooms" */
function T(key, vars) {
  let s = STRINGS[LANG][key] ?? STRINGS.en[key] ?? key;
  if (vars) s = s.replace(/\{(\w+)\}/g, (m, k) => (k in vars ? String(vars[k]) : m));
  return s;
}

// ---------------------------------------------------------------- room-name grammar
/** Hebrew definite article: "מטבח" -> "המטבח", "חדר אורחים" -> "חדר האורחים". English: unchanged. */
function theRoom(name) {
  if (LANG !== "he" || !/^[א-ת]/.test(name) || name.startsWith("ה")) return name;
  const w = name.split(" ");
  if (w.length === 2 && ["חדר", "פינת", "חדרון"].includes(w[0]) && !w[1].startsWith("ה")) return `${w[0]} ה${w[1]}`;
  return `ה${name}`;
}
/** ["Kitchen", "Hall", "Den"] -> "Kitchen, Hall and Den" (Hebrew: "המטבח, המסדרון והסלון"). */
function joinRooms(list) {
  const d = list.map(theRoom);
  if (d.length <= 1) return d.join("");
  const last = d[d.length - 1];
  return LANG === "he" ? `${d.slice(0, -1).join(", ")} ו${last}` : `${d.slice(0, -1).join(", ")} and ${last}`;
}
/** "סלון" -> "בסלון", "החדר של הילדים" -> "בחדר של הילדים"; English: "Kitchen". */
function inRoom(name) {
  if (LANG !== "he") return name;
  return name.startsWith("ה") ? `ב${name.slice(1)}` : `ב${name}`;
}

/** Fill static text in the page: data-i18n (text), data-i18n-html, data-i18n-aria, data-i18n-ph. */
function translatePage(root = document) {
  for (const el of root.querySelectorAll("[data-i18n]")) el.textContent = T(el.dataset.i18n);
  for (const el of root.querySelectorAll("[data-i18n-html]")) el.innerHTML = T(el.dataset.i18nHtml);
  for (const el of root.querySelectorAll("[data-i18n-aria]")) el.setAttribute("aria-label", T(el.dataset.i18nAria));
  for (const el of root.querySelectorAll("[data-i18n-ph]")) el.placeholder = T(el.dataset.i18nPh);
}

function switchLanguage() {
  const next = LANG === "he" ? "en" : "he";
  try { localStorage.setItem("rubi.lang", next); } catch {}
  // The household language decides what the phone notifications say.
  fetch("/api/language", { method: "PUT", headers: { "Content-Type": "application/json" },
                           body: JSON.stringify({ lang: next }) })
    .catch(() => {}).finally(() => location.reload());
}

translatePage();
