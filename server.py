"""
WebsiteFilter — Cloud Server
FastAPI + SQLite + Playwright
"""

import uuid
import io
from pathlib import Path
from typing import Optional
from concurrent.futures import ThreadPoolExecutor

from fastapi import FastAPI, BackgroundTasks, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

# ── paths ──────────────────────────────────────────────────────────────────────
DATA_DIR        = Path("data")
SCREENSHOTS_DIR = DATA_DIR / "screenshots"
DATA_DIR.mkdir(exist_ok=True)
SCREENSHOTS_DIR.mkdir(exist_ok=True)

# ── shared modules ─────────────────────────────────────────────────────────────
from database import WebsiteDatabase
from analyzer import analyze_website

db = WebsiteDatabase(str(DATA_DIR / "websites.db"))

# task tracking  { task_id: {status, url, error?} }
_tasks: dict = {}
_executor = ThreadPoolExecutor(max_workers=4)

# ── app ────────────────────────────────────────────────────────────────────────
app = FastAPI(title="WebsiteFilter", version="2.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/screenshots", StaticFiles(directory=str(SCREENSHOTS_DIR)), name="screenshots")


# ── schemas ────────────────────────────────────────────────────────────────────
class AnalyzeRequest(BaseModel):
    url: str

class SiteUpdate(BaseModel):
    name:            Optional[str] = None
    description:     Optional[str] = None
    industry:        Optional[str] = None
    style:           Optional[str] = None
    layout:          Optional[str] = None
    target_audience: Optional[str] = None
    color_scheme:    Optional[str] = None


# ── screenshot helper ──────────────────────────────────────────────────────────
def _take_screenshot(url: str, save_path: str, og_image: str = '') -> bool:
    try:
        from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout
        with sync_playwright() as p:
            browser = p.chromium.launch(
                headless=True,
                args=['--no-sandbox', '--disable-gpu', '--disable-dev-shm-usage'],
            )
            ctx = browser.new_context(
                viewport={'width': 1280, 'height': 900},
                user_agent=(
                    'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) '
                    'AppleWebKit/537.36 (KHTML, like Gecko) '
                    'Chrome/124.0.0.0 Safari/537.36'
                ),
            )
            page = ctx.new_page()
            page.goto(url, wait_until='load', timeout=30000)
            try:
                page.wait_for_load_state('networkidle', timeout=8000)
            except PWTimeout:
                pass
            try:
                page.evaluate('() => document.fonts.ready')
                page.wait_for_timeout(500)
            except Exception:
                pass
            page.evaluate('''() => new Promise(resolve => {
                const step = 400;
                let pos = 0;
                const h = document.body.scrollHeight;
                const timer = setInterval(() => {
                    window.scrollBy(0, step);
                    pos += step;
                    if (pos >= h) {
                        clearInterval(timer);
                        window.scrollTo(0, 0);
                        resolve();
                    }
                }, 120);
            })''')
            page.wait_for_timeout(1200)
            page.screenshot(path=save_path, full_page=True)
            browser.close()
        return True
    except Exception:
        pass

    # fallback: og:image
    if og_image:
        try:
            import requests
            from PIL import Image
            r = requests.get(og_image, timeout=10, headers={'User-Agent': 'Mozilla/5.0'})
            if r.status_code == 200:
                img = Image.open(io.BytesIO(r.content)).convert('RGB')
                img.save(save_path, 'PNG')
                return True
        except Exception:
            pass
    return False


def _url_to_filename(url: str) -> str:
    from urllib.parse import urlparse
    netloc = urlparse(url).netloc.replace('.', '_').replace(':', '_')
    return f"{netloc}.png"


# ── background task ────────────────────────────────────────────────────────────
def _do_analyze(task_id: str, url: str):
    _tasks[task_id] = {'status': 'analyzing', 'url': url}
    try:
        data = analyze_website(url)
        fname = _url_to_filename(url)
        path  = str(SCREENSHOTS_DIR / fname)
        data['screenshot_path'] = path
        site_id = db.upsert(data)
        _tasks[task_id]['status'] = 'screenshotting'
        _take_screenshot(url, path, data.get('og_image', ''))
        db.update_fields(url, {'screenshot_path': path})
        _tasks[task_id] = {'status': 'done', 'url': url, 'site_id': site_id}
    except Exception as e:
        _tasks[task_id] = {'status': 'error', 'url': url, 'error': str(e)}


# ── routes ─────────────────────────────────────────────────────────────────────
@app.get("/api/sites")
def get_sites():
    return db.get_all()


@app.post("/api/sites", status_code=202)
def add_site(req: AnalyzeRequest, background_tasks: BackgroundTasks):
    task_id = str(uuid.uuid4())
    background_tasks.add_task(_do_analyze, task_id, req.url)
    return {"task_id": task_id, "status": "queued"}


@app.get("/api/tasks/{task_id}")
def get_task(task_id: str):
    return _tasks.get(task_id, {"status": "not_found"})


@app.get("/api/sites/{site_id}")
def get_site(site_id: int):
    all_sites = db.get_all()
    site = next((s for s in all_sites if s['id'] == site_id), None)
    if not site:
        raise HTTPException(404, "Not found")
    return site


@app.put("/api/sites/{site_id}")
def update_site(site_id: int, data: SiteUpdate):
    all_sites = db.get_all()
    site = next((s for s in all_sites if s['id'] == site_id), None)
    if not site:
        raise HTTPException(404, "Not found")
    updates = {k: v for k, v in data.model_dump().items() if v is not None}
    db.update_fields(site['url'], updates)
    return db.get_by_url(site['url'])


@app.delete("/api/sites/{site_id}")
def delete_site(site_id: int):
    all_sites = db.get_all()
    site = next((s for s in all_sites if s['id'] == site_id), None)
    if not site:
        raise HTTPException(404, "Not found")
    if site.get('screenshot_path'):
        try:
            Path(site['screenshot_path']).unlink()
        except Exception:
            pass
    db.delete(site['url'])
    return {"ok": True}


@app.post("/api/sites/{site_id}/screenshot", status_code=202)
def retake_screenshot(site_id: int, background_tasks: BackgroundTasks):
    all_sites = db.get_all()
    site = next((s for s in all_sites if s['id'] == site_id), None)
    if not site:
        raise HTTPException(404, "Not found")
    task_id = str(uuid.uuid4())
    path = str(SCREENSHOTS_DIR / _url_to_filename(site['url']))

    def _retake():
        _tasks[task_id] = {'status': 'screenshotting', 'url': site['url']}
        _take_screenshot(site['url'], path, '')
        db.update_fields(site['url'], {'screenshot_path': path})
        _tasks[task_id] = {'status': 'done', 'url': site['url']}

    background_tasks.add_task(_retake)
    return {"task_id": task_id}


@app.get("/api/filters")
def get_filters():
    return db.get_filter_options()


@app.get("/api/health")
def health():
    return {"ok": True, "sites": len(db.get_all())}


if __name__ == '__main__':
    import uvicorn
    uvicorn.run(app, host='0.0.0.0', port=8000, reload=False)
