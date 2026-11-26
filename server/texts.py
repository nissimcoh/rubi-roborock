"""Hebrew wording for robot and dock problems."""

ERRORS_HE = {
    "lidar_blocked": "חיישן הלייזר למעלה חסום. כדאי לבדוק שאין עליו משהו",
    "bumper_stuck": "הפגוש תקוע. לנקות סביבו ולוודא שהוא זז חופשי",
    "wheels_suspended": "הגלגלים באוויר. כנראה עלה על משהו",
    "cliff_sensor_error": "חיישני הנפילה מלוכלכים. לנגב אותם",
    "main_brush_jammed": "המברשת הראשית נתקעה. כנראה שיער או חוט",
    "side_brush_jammed": "מברשת הצד נתקעה",
    "wheels_jammed": "גלגל נתקע",
    "robot_trapped": "נתקע ולא מוצא איך לצאת",
    "no_dustbin": "מיכל האבק לא במקום",
    "strainer_error": "המסנן רטוב או חסום",
    "low_battery": "הסוללה כמעט ריקה",
    "charging_error": "בעיה בטעינה. לבדוק את המגעים בתחנה",
    "wall_sensor_dirty": "חיישן הקיר מלוכלך",
    "robot_tilted": "הרובוט עומד עקום",
    "side_brush_error": "תקלה במברשת הצד",
    "fan_error": "תקלה במאוורר",
    "dock": "התחנה לא מחוברת לחשמל",
    "optical_flow_sensor_dirt": "החיישן התחתון מלוכלך",
    "vertical_bumper_pressed": "הפגוש העליון לחוץ. כנראה נתקע מתחת לרהיט",
    "dock_locator_error": "לא מוצא את התחנה",
    "return_to_dock_fail": "לא הצליח לחזור לתחנה",
    "nogo_zone_detected": "נמצא בתוך אזור אסור",
    "visual_sensor": "תקלה במצלמה",
    "filter_blocked": "המסנן סתום",
    "cannot_cross_carpet": "לא מצליח לעבור את השטיח",
    "internal_error": "תקלה פנימית. כדאי להפעיל מחדש",
    "clear_water_box_hoare": "לבדוק את מיכל המים הנקיים",
    "dirty_water_box_hoare": "לבדוק את מיכל המים המלוכלכים",
    "clear_water_box_exception": "מיכל המים הנקיים ריק",
    "filter_screen_exception": "לנקות את מסנן המים בתחנה",
    "temperature_protection": "חם מדי, עצר כדי להתקרר",
}

DOCK_ERRORS_HE = {
    "no_dustbin_or_filter": "בתחנה חסר מיכל אבק או מסנן",
    "auto_empty_dock_fan_error": "תקלה במאוורר הריקון של התחנה",
    "duct_blockage": "צינור האבק בתחנה סתום",
    "auto_empty_dock_voltage_error": "בעיית חשמל בתחנה",
    "water_empty": "מיכל המים הנקיים בתחנה ריק",
    "waste_water_tank_full": "מיכל המים המלוכלכים בתחנה מלא",
    "maintenance_brush_jammed": "מברשת הניקוי בתחנה תקועה",
    "dirty_tank_latch_open": "מכסה מיכל המים המלוכלכים פתוח",
    "no_dustbin": "שקית האבק בתחנה חסרה",
    "cleaning_tank_full_or_blocked": "מגש הניקוי בתחנה מלא או סתום",
}


def error_text(status: dict) -> str | None:
    err = status.get("error")
    if err and err != "none":
        return ERRORS_HE.get(err, f"תקלה ({err})")
    dock = status.get("dock_error")
    if dock and dock not in ("ok", "unknown"):
        return DOCK_ERRORS_HE.get(dock, f"תקלה בתחנה ({dock})")
    return None
