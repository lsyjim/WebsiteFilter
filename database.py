import sqlite3
import json
from pathlib import Path
from datetime import datetime


class WebsiteDatabase:
    def __init__(self, db_path: str):
        self.db_path = db_path
        self._init_db()

    def _init_db(self):
        with sqlite3.connect(self.db_path) as conn:
            conn.execute('''
                CREATE TABLE IF NOT EXISTS websites (
                    id              INTEGER PRIMARY KEY AUTOINCREMENT,
                    url             TEXT UNIQUE NOT NULL,
                    name            TEXT,
                    description     TEXT,
                    industry        TEXT,
                    style           TEXT,
                    layout          TEXT,
                    target_audience TEXT,
                    color_scheme    TEXT,
                    primary_color   TEXT,
                    colors          TEXT,
                    screenshot_path TEXT,
                    favicon_url     TEXT,
                    added_at        TEXT,
                    updated_at      TEXT,
                    tags            TEXT
                )
            ''')
            conn.commit()

    # ── WRITE ────────────────────────────────────────────────
    def upsert(self, data: dict) -> int:
        now = datetime.now().isoformat()
        with sqlite3.connect(self.db_path) as conn:
            conn.execute('''
                INSERT INTO websites
                    (url,name,description,industry,style,layout,target_audience,
                     color_scheme,primary_color,colors,screenshot_path,favicon_url,
                     added_at,updated_at,tags)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(url) DO UPDATE SET
                    name=excluded.name, description=excluded.description,
                    industry=excluded.industry, style=excluded.style,
                    layout=excluded.layout, target_audience=excluded.target_audience,
                    color_scheme=excluded.color_scheme, primary_color=excluded.primary_color,
                    colors=excluded.colors, screenshot_path=excluded.screenshot_path,
                    favicon_url=excluded.favicon_url, updated_at=excluded.updated_at
            ''', (
                data.get('url'), data.get('name'), data.get('description'),
                data.get('industry'), data.get('style'), data.get('layout'),
                data.get('target_audience'), data.get('color_scheme'),
                data.get('primary_color'), json.dumps(data.get('colors', [])),
                data.get('screenshot_path'), data.get('favicon_url'),
                now, now, json.dumps(data.get('tags', []))
            ))
            conn.commit()
            return conn.execute('SELECT id FROM websites WHERE url=?', (data['url'],)).fetchone()[0]

    def update_fields(self, url: str, fields: dict):
        if not fields:
            return
        now = datetime.now().isoformat()
        cols, vals = [], []
        for k, v in fields.items():
            cols.append(f'{k}=?')
            vals.append(json.dumps(v) if isinstance(v, (list, dict)) else v)
        cols.append('updated_at=?')
        vals.extend([now, url])
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(f'UPDATE websites SET {",".join(cols)} WHERE url=?', vals)
            conn.commit()

    def delete(self, url: str):
        with sqlite3.connect(self.db_path) as conn:
            conn.execute('DELETE FROM websites WHERE url=?', (url,))
            conn.commit()

    # ── READ ─────────────────────────────────────────────────
    def get_all(self) -> list:
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute('SELECT * FROM websites ORDER BY added_at DESC').fetchall()
        return [self._parse(r) for r in rows]

    def get_by_url(self, url: str) -> dict | None:
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute('SELECT * FROM websites WHERE url=?', (url,)).fetchone()
        return self._parse(row) if row else None

    def get_filter_options(self) -> dict:
        with sqlite3.connect(self.db_path) as conn:
            opts = {}
            for f in ['industry', 'style', 'layout', 'target_audience', 'color_scheme']:
                rows = conn.execute(
                    f'SELECT DISTINCT {f} FROM websites WHERE {f} IS NOT NULL AND {f}!=""'
                ).fetchall()
                opts[f] = sorted(set(r[0] for r in rows if r[0]))
        return opts

    # ── INTERNAL ─────────────────────────────────────────────
    @staticmethod
    def _parse(row) -> dict:
        d = dict(row)
        for f in ('colors', 'tags'):
            try:
                d[f] = json.loads(d[f]) if d.get(f) else []
            except Exception:
                d[f] = []
        return d
