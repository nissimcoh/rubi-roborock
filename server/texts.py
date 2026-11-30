"""Robot and dock problems, in English and Hebrew."""

from . import i18n

ERRORS = {
    "lidar_blocked": {"en": "The laser sensor on top is blocked. Check that nothing is on it", "he": "חיישן הלייזר למעלה חסום. כדאי לבדוק שאין עליו משהו"},
    "bumper_stuck": {"en": "The bumper is stuck. Clean around it and make sure it moves freely", "he": "הפגוש תקוע. לנקות סביבו ולוודא שהוא זז חופשי"},
    "wheels_suspended": {"en": "The wheels are off the ground. It probably climbed onto something", "he": "הגלגלים באוויר. כנראה עלה על משהו"},
    "cliff_sensor_error": {"en": "The cliff sensors are dirty. Wipe them", "he": "חיישני הנפילה מלוכלכים. לנגב אותם"},
    "main_brush_jammed": {"en": "The main brush is jammed, probably hair or string", "he": "המברשת הראשית נתקעה. כנראה שיער או חוט"},
    "side_brush_jammed": {"en": "The side brush is jammed", "he": "מברשת הצד נתקעה"},
    "wheels_jammed": {"en": "A wheel is jammed", "he": "גלגל נתקע"},
    "robot_trapped": {"en": "Stuck and can't find a way out", "he": "נתקע ולא מוצא איך לצאת"},
    "no_dustbin": {"en": "The dustbin isn't in place", "he": "מיכל האבק לא במקום"},
    "strainer_error": {"en": "The filter is wet or blocked", "he": "המסנן רטוב או חסום"},
    "low_battery": {"en": "The battery is almost empty", "he": "הסוללה כמעט ריקה"},
    "charging_error": {"en": "Charging problem. Check the contacts on the dock", "he": "בעיה בטעינה. לבדוק את המגעים בתחנה"},
    "wall_sensor_dirty": {"en": "The wall sensor is dirty", "he": "חיישן הקיר מלוכלך"},
    "robot_tilted": {"en": "The robot is tilted", "he": "הרובוט עומד עקום"},
    "side_brush_error": {"en": "Side brush error", "he": "תקלה במברשת הצד"},
    "fan_error": {"en": "Fan error", "he": "תקלה במאוורר"},
    "dock": {"en": "The dock isn't plugged in", "he": "התחנה לא מחוברת לחשמל"},
    "optical_flow_sensor_dirt": {"en": "The bottom sensor is dirty", "he": "החיישן התחתון מלוכלך"},
    "vertical_bumper_pressed": {"en": "The top bumper is pressed. It's probably stuck under furniture", "he": "הפגוש העליון לחוץ. כנראה נתקע מתחת לרהיט"},
    "dock_locator_error": {"en": "Can't find the dock", "he": "לא מוצא את התחנה"},
    "return_to_dock_fail": {"en": "Couldn't get back to the dock", "he": "לא הצליח לחזור לתחנה"},
    "nogo_zone_detected": {"en": "It's inside a no-go zone", "he": "נמצא בתוך אזור אסור"},
    "visual_sensor": {"en": "Camera error", "he": "תקלה במצלמה"},
    "filter_blocked": {"en": "The filter is clogged", "he": "המסנן סתום"},
    "cannot_cross_carpet": {"en": "Can't get across the carpet", "he": "לא מצליח לעבור את השטיח"},
    "internal_error": {"en": "Internal error. Try restarting it", "he": "תקלה פנימית. כדאי להפעיל מחדש"},
    "clear_water_box_hoare": {"en": "Check the clean water tank", "he": "לבדוק את מיכל המים הנקיים"},
    "dirty_water_box_hoare": {"en": "Check the dirty water tank", "he": "לבדוק את מיכל המים המלוכלכים"},
    "clear_water_box_exception": {"en": "The clean water tank is empty", "he": "מיכל המים הנקיים ריק"},
    "filter_screen_exception": {"en": "Clean the dock's water filter", "he": "לנקות את מסנן המים בתחנה"},
    "temperature_protection": {"en": "Too hot, paused to cool down", "he": "חם מדי, עצר כדי להתקרר"},
}

DOCK_ERRORS = {
    "no_dustbin_or_filter": {"en": "The dock is missing its dustbin or filter", "he": "בתחנה חסר מיכל אבק או מסנן"},
    "auto_empty_dock_fan_error": {"en": "The dock's emptying fan failed", "he": "תקלה במאוורר הריקון של התחנה"},
    "duct_blockage": {"en": "The dock's dust duct is blocked", "he": "צינור האבק בתחנה סתום"},
    "auto_empty_dock_voltage_error": {"en": "Power problem in the dock", "he": "בעיית חשמל בתחנה"},
    "water_empty": {"en": "The dock's clean water tank is empty", "he": "מיכל המים הנקיים בתחנה ריק"},
    "waste_water_tank_full": {"en": "The dock's dirty water tank is full", "he": "מיכל המים המלוכלכים בתחנה מלא"},
    "maintenance_brush_jammed": {"en": "The dock's cleaning brush is jammed", "he": "מברשת הניקוי בתחנה תקועה"},
    "dirty_tank_latch_open": {"en": "The dirty water tank lid is open", "he": "מכסה מיכל המים המלוכלכים פתוח"},
    "no_dustbin": {"en": "The dock's dust bag is missing", "he": "שקית האבק בתחנה חסרה"},
    "cleaning_tank_full_or_blocked": {"en": "The dock's wash tray is full or blocked", "he": "מגש הניקוי בתחנה מלא או סתום"},
}


def problem_code(status: dict) -> str | None:
    """A stable id for the current problem, e.g. "robot:lidar_blocked" or "dock:water_empty"."""
    err = status.get("error")
    if err and err != "none":
        return f"robot:{err}"
    dock = status.get("dock_error")
    if dock and dock not in ("ok", "unknown"):
        return f"dock:{dock}"
    return None


def problem_text(code: str | None) -> str | None:
    """The problem in the current language."""
    if not code:
        return None
    kind, _, err = code.partition(":")
    table = DOCK_ERRORS if kind == "dock" else ERRORS
    if err in table:
        return table[err][i18n.current()]
    he = i18n.current() == "he"
    if kind == "dock":
        return f"תקלה בתחנה ({err})" if he else f"Dock error ({err})"
    return f"תקלה ({err})" if he else f"Error ({err})"
