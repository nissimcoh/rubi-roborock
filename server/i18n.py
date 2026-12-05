"""Server-side wording in English and Hebrew.

Each request carries the phone's language (X-Rubi-Lang header, or ?lang= on the camera socket).
Phone notifications use the household language saved in data/settings.json.
"""

from __future__ import annotations

import json
import os
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

LANGS = ("en", "he")
_request_lang: ContextVar[str | None] = ContextVar("rubi_lang", default=None)
_settings_path: Path | None = None
_household = os.environ.get("RUBI_LANG", "en") if os.environ.get("RUBI_LANG") in LANGS else "en"


def setup(data_dir: Path) -> None:
    """Load the household language (used for notifications and as the default)."""
    global _settings_path, _household
    _settings_path = data_dir / "settings.json"
    if _settings_path.exists():
        lang = json.loads(_settings_path.read_text()).get("lang")
        if lang in LANGS:
            _household = lang


def household() -> str:
    return _household


def set_household(lang: str) -> None:
    global _household
    if lang not in LANGS:
        raise ValueError(lang)
    _household = lang
    if _settings_path is not None:
        cfg = json.loads(_settings_path.read_text()) if _settings_path.exists() else {}
        cfg["lang"] = lang
        tmp = _settings_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(cfg, indent=2))
        tmp.replace(_settings_path)


def pick(header: str | None) -> str | None:
    """'he', 'en-US', or an Accept-Language list -> a supported language, if any."""
    for part in (header or "").split(","):
        code = part.split(";")[0].strip().lower()[:2]
        if code == "iw":
            code = "he"
        if code in LANGS:
            return code
    return None


def current() -> str:
    return _request_lang.get() or _household


def use(lang: str | None):
    return _request_lang.set(lang if lang in LANGS else None)


@contextmanager
def using(lang: str):
    token = _request_lang.set(lang)
    try:
        yield
    finally:
        _request_lang.reset(token)


def t(key: str, **kw) -> str:
    entry = TEXT[key]
    text = entry.get(current()) or entry["en"]
    return text.format(**kw) if kw else text


TEXT: dict[str, dict[str, str]] = {
    # notifications
    "n.maint_title": {"en": "Rubi needs maintenance", "he": "תחזוקה ל-Rubi"},
    "n.help_title": {"en": "Rubi needs help", "he": "Rubi צריך עזרה"},
    "n.solved_title": {"en": "Problem solved", "he": "הבעיה נפתרה"},
    "n.solved_body": {"en": "Rubi is back to normal", "he": "Rubi חזר לעצמו"},
    "n.bag_title": {"en": "Dock dust bag", "he": "שקית האבק בתחנה"},
    "n.bag_full": {"en": "The bag is full", "he": "השקית מלאה"},
    "n.bag_missing": {"en": "Check that the bag is installed in the dock", "he": "בדקו שהשקית מותקנת בתחנה"},
    "n.water_title": {"en": "Refill the water", "he": "צריך למלא מים"},
    "n.water_body": {"en": "The dock's clean water tank is empty", "he": "המיכל של המים הנקיים בתחנה ריק"},
    "n.done_title": {"en": "Rubi is done 🧹", "he": "Rubi סיים 🧹"},
    "n.done_rooms": {"en": "Cleaned: {rooms}", "he": "ניקה: {rooms}"},
    "n.done_body": {"en": "Finished cleaning", "he": "סיים את הניקוי"},
    "n.test_title": {"en": "Hello from Rubi 👋", "he": "שלום מ-Rubi 👋"},
    "n.test_body": {"en": "Notifications work. You'll hear from Rubi when it gets stuck or needs something.",
                    "he": "ההתראות עובדות. מעכשיו תקבלו הודעה אם הוא נתקע או צריך משהו."},
    # API errors
    "e.connecting": {"en": "Connecting to the robot…", "he": "מתחבר לרובוט…"},
    "e.map_unavailable": {"en": "The map isn't available right now", "he": "המפה אינה זמינה כרגע"},
    "e.map_changed": {"en": "The map was updated", "he": "המפה התעדכנה"},
    "e.pick_rooms": {"en": "Choose rooms from the current map", "he": "בחרו חדרים מהמפה הנוכחית"},
    "e.rooms_loading": {"en": "The room list is still loading", "he": "רשימת החדרים עדיין נטענת"},
    "e.bad_settings": {"en": "These cleaning settings aren't available", "he": "הגדרות הניקוי אינן זמינות"},
    "e.bad_water": {"en": "Check the water amount and number of passes", "he": "בדקו את כמות המים ומספר המעברים"},
    "e.routine_name": {"en": "Give the routine a name", "he": "תנו לרוטינה שם"},
    "e.routine_changed": {"en": "This routine was changed on another phone. Open it again.",
                          "he": "הרוטינה השתנתה במכשיר אחר. פתחו אותה מחדש"},
    "e.routine_pending": {"en": "A start request was already sent", "he": "כבר נשלחה בקשת הפעלה"},
    "e.routine_busy": {"en": "Routines can start when the robot is free", "he": "אפשר להפעיל רוטינה כשהרובוט פנוי"},
    "e.not_cleaning": {"en": "Rubi isn't cleaning right now", "he": "Rubi לא באמצע ניקוי"},
    "e.cant_defer": {"en": "Only a room that hasn't been cleaned in this run can move to the end",
                     "he": "אפשר לדחות רק חדר שעוד לא נוקה בסבב הזה"},
    "e.unknown_part": {"en": "Unknown part", "he": "חלק לא מוכר"},
    "e.room_missing": {"en": "This room isn't on the map", "he": "חדר לא נמצא במפה"},
    "e.room_empty": {"en": "Enter a room name", "he": "הזינו שם לחדר"},
    "e.room_long": {"en": "Room name is too long (40 characters max)", "he": "שם החדר ארוך מדי (עד 40 תווים)"},
    "e.bad_lang": {"en": "Unsupported language", "he": "שפה לא נתמכת"},
    # camera
    "c.bad_drive": {"en": "Invalid drive command", "he": "פקודת נהיגה לא תקינה"},
    "c.too_big": {"en": "Camera request is too large", "he": "בקשת מצלמה גדולה מדי"},
    "c.bad_request": {"en": "Invalid camera request", "he": "התקבלה בקשת מצלמה לא תקינה"},
    "c.pattern_short": {"en": "Draw a pattern through at least 4 dots", "he": "ציירו תבנית של לפחות 4 נקודות"},
    "c.enter_code": {"en": "Enter your Roborock camera code", "he": "הזינו את קוד הצפייה של Roborock"},
    "c.drive_refused": {"en": "The robot didn't accept the drive command", "he": "הרובוט לא אישר את פקודת הנהיגה"},
    "c.wait": {"en": "Too many wrong codes. Try again in {n} seconds", "he": "יותר מדי ניסיונות שגויים. נסו שוב בעוד {n} שניות"},
    "c.code_rejected": {"en": "The code wasn't accepted. Try again, and check that remote viewing is on in the Roborock app.",
                        "he": "הקוד לא התקבל. נסו שוב, ובדקו שהצפייה מרחוק מופעלת באפליקציית Roborock."},
    "c.video_timeout": {"en": "The video connection timed out", "he": "פג הזמן לחיבור הווידאו"},
    "c.drive_when_free": {"en": "Driving is available when Rubi is free or on the dock",
                          "he": "נהיגה זמינה כשרובי פנוי או בתחנה"},
    "c.not_now": {"en": "This camera request isn't available right now", "he": "בקשת המצלמה אינה זמינה במצב הנוכחי"},
    "c.offline": {"en": "No connection to the robot right now", "he": "אין קשר עם הרובוט כרגע"},
    "c.unavailable": {"en": "The camera isn't available on this connection", "he": "המצלמה אינה זמינה בחיבור הנוכחי"},
    "c.busy": {"en": "The camera is already open on another phone", "he": "המצלמה כבר פתוחה במכשיר אחר"},
    "c.ended": {"en": "The camera session ended. Check that remote viewing is on and the camera is free.",
                "he": "החיבור למצלמה הסתיים. בדקו שהצפייה מרחוק מופעלת ושהמצלמה פנויה."},
    # rooms (defaults for the names the robot reports; renamed rooms keep their own name)
    "r.kids_room": {"en": "{name}'s room", "he": "החדר של {name}"},
    # maintenance
    "m.sensor": {"en": "Sensors", "he": "ניקוי חיישנים"},
    "m.sensor_do": {"en": "Wipe the sensors with a dry cloth", "he": "לנגב את החיישנים במטלית יבשה"},
    "m.side_brush": {"en": "Side brush", "he": "מברשת צד"},
    "m.side_brush_do": {"en": "Replace the side brush", "he": "להחליף מברשת צד"},
    "m.filter": {"en": "Filter", "he": "מסנן"},
    "m.filter_do": {"en": "Replace the filter", "he": "להחליף מסנן"},
    "m.main_brush": {"en": "Main brush", "he": "מברשת ראשית"},
    "m.main_brush_do": {"en": "Replace the main brush", "he": "להחליף מברשת ראשית"},
    "m.strainer": {"en": "Dock strainer", "he": "מסננת בתחנה"},
    "m.strainer_do": {"en": "Clean the dock's water strainer", "he": "לנקות את מסננת המים בתחנה"},
}

ROOM_NAMES_HE = {
    "Kitchen": "מטבח",
    "Dining room": "פינת אוכל",
    "Living room": "סלון",
    "Corridor": "מסדרון",
    "Bathroom": "אמבטיה",
    "Guest bedroom": "חדר אורחים",
    "Master bedroom": "חדר שינה",
    "Bedroom": "חדר שינה",
}


def room_name(raw: str) -> str:
    """Default display name for a room, from the name the robot reports."""
    raw = raw.replace("’", "'")
    if current() == "he":
        if raw.endswith("'s room"):
            return t("r.kids_room", name=raw[:-7])
        return ROOM_NAMES_HE.get(raw, raw)
    return raw
