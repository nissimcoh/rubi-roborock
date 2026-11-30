# Rubi — אפליקציה משפחתית ל-Roborock

אתר (PWA) לשליטה ב-Roborock Saros 20: ניקוי לפי חדרים, "נקה מה שצריך" לפי תדירות לכל חדר,
ותחזוקה עם תחזית לפי קצב השימוש בפועל.

```
iPhone (PWA)  →  FastAPI server (this repo, runs on the Mac)  →  python-roborock  →  robot
```

## הרצה
```bash
uv run login.py                                              # פעם אחת: מייל + קוד
uv run uvicorn server.app:app --host 0.0.0.0 --port 8000     # השרת + האתר
```
פותחים http://localhost:8000 (או מהאייפון באותה רשת: http://<שם-המק>.local:8000).

פיתוח בלי רובוט: `ROBOROCK_MOCK=1 uv run uvicorn server.app:app --port 8000`
(צריך `data/mock_map.png`).

## מבנה
- `server/robot.py` — עטיפה ל-python-roborock (ו-MockRobot לפיתוח)
- `server/app.py` — API + polling + זיהוי אילו חדרים נוקו בסוף כל ריצה
- `server/maintenance.py` — חישוב מצב חלקים ותחזית לפי קצב השימוש
- `server/db.py` — היסטוריה ב-SQLite (`data/history.db`)
- `web/` — האתר (HTML/CSS/JS בלי build)

## סודות
`data/` לא נכנס לגיט: יש בו את ה-session של Roborock, ההיסטוריה והגדרות החדרים.
