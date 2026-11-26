# Rubi — אפליקציה משפחתית ל-Roborock

אתר (PWA) לשליטה ב-Roborock Saros 20: בחירה ידנית של חדרים, ניקוי כל הבית בלחיצה על ״כל הבית״,
ותחזוקה עם תחזית לפי קצב השימוש בפועל.

```
iPhone (PWA)  →  FastAPI server (this repo, runs on the Mac)  →  python-roborock  →  robot
```

## הרצה
```bash
uv run login.py                                              # פעם אחת: מייל + קוד
uv run uvicorn server.app:app --host 127.0.0.1 --port 8000     # השרת + האתר
```
פותחים http://localhost:8000. באייפון משתמשים בכתובת הפרטית שהוגדרה ב־Tailscale Serve.

פיתוח בלי רובוט: `ROBOROCK_MOCK=1 uv run uvicorn server.app:app --port 8011` (פותחים http://localhost:8011). הדמו כולל מפה סינתטית, שומר נתונים ב־`data-demo/` ומשבית משלוח התראות.

## מבנה
- `server/robot.py` — עטיפה ל-python-roborock (ו-MockRobot לפיתוח)
- `server/app.py` — API + polling + זיהוי אילו חדרים נוקו בסוף כל ריצה
- `server/maintenance.py` — חישוב מצב חלקים ותחזית לפי קצב השימוש
- `server/db.py` — היסטוריה ב-SQLite (`data/history.db`)
- `web/` — האתר (HTML/CSS/JS בלי build)

## סודות
`data/` לא נכנס לגיט: יש בו את ה-session של Roborock, ההיסטוריה והגדרות החדרים.

בדיקות מקומיות: `uv run --frozen python -m unittest discover -s tests`.

ליצירת קובץ LaunchAgent עבור תיקיית ההתקנה הנוכחית במק:
```bash
mkdir -p data
python3 - <<'PY'
import plistlib
from pathlib import Path
root = Path.cwd()
cfg = plistlib.loads((root / "com.rubi.server.plist.in").read_bytes())
cfg["ProgramArguments"] = ["/bin/zsh", str(root / "run.sh")]
cfg["WorkingDirectory"] = str(root)
cfg["StandardOutPath"] = cfg["StandardErrorPath"] = str(root / "data" / "server.log")
print(plistlib.dumps(cfg).decode())
PY
```
הפקודה מציגה את הגדרות השירות לעיון. בהתקנה קיימת שמשתמשת באותה תיקייה, קובץ השירות המותקן כבר מצביע ל־`run.sh`.
