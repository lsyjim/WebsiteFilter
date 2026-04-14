"""
Website analysis engine — heuristic-based, no AI required.
Extracts: name, description, industry, style, layout, target_audience,
          color_scheme, primary_color, colors[], favicon_url
"""

import re
import colorsys
from collections import Counter
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

# ── KEYWORD DICTIONARIES ──────────────────────────────────────────────────────

INDUSTRIES: dict[str, list] = {
    '電商/購物':  ['shop','buy','cart','checkout','purchase','store','product','price','購物','商品','購買','優惠','訂單'],
    '科技/軟體':  ['tech','software','digital','app','cloud','ai','saas','platform','api','科技','軟體','數位','人工智慧'],
    '金融/投資':  ['bank','finance','invest','loan','insurance','trading','fund','銀行','金融','投資','理財','保險','基金'],
    '醫療/健康':  ['health','medical','hospital','doctor','clinic','wellness','pharma','醫療','健康','醫院','醫師','診所'],
    '教育/學習':  ['education','school','course','learn','university','training','tutorial','教育','課程','學習','大學','培訓'],
    '媒體/新聞':  ['news','media','blog','article','magazine','podcast','editorial','新聞','媒體','文章','雜誌','部落格'],
    '餐飲/美食':  ['food','restaurant','menu','recipe','dining','cafe','cuisine','餐廳','美食','菜單','料理','咖啡'],
    '旅遊/住宿':  ['travel','hotel','flight','tour','vacation','resort','booking','旅遊','飯店','旅行','住宿','訂房'],
    '設計/創意':  ['design','creative','portfolio','art','photography','studio','agency','設計','創意','作品集','攝影','工作室'],
    '企業/B2B':   ['enterprise','solution','consulting','b2b','corporate','partner','whitepaper','企業','解決方案','諮詢','顧問'],
    '房地產':     ['real estate','property','house','apartment','mortgage','realty','房地產','房屋','公寓','租屋','不動產'],
    '遊戲/娛樂':  ['game','gaming','entertainment','esport','play','sport','遊戲','娛樂','競技','運動'],
}

STYLES: dict[str, list] = {
    '極簡/簡約': ['minimal','minimalist','clean','simple','whitespace','less is more','簡約','極簡'],
    '企業/專業': ['professional','corporate','trusted','reliable','established','secure','專業','企業','可信賴'],
    '時尚/現代': ['modern','trendy','fashion','lifestyle','premium','luxury','contemporary','時尚','現代','精品'],
    '活潑/趣味': ['fun','playful','creative','colorful','community','friendly','vibrant','活潑','趣味','社群'],
    '傳統/復古': ['classic','traditional','heritage','vintage','since','established','傳統','復古','經典'],
}

LAYOUTS: dict[str, list] = {
    '單頁式':      ['single page','one page','onepage','smooth scroll','#section'],
    'Landing Page':['hero','cta','call to action','get started','sign up free','try for free','free trial'],
    '電商目錄':    ['add to cart','wishlist','product listing','filter','sort by','商品列表','加入購物車'],
    '部落格/文章': ['blog','post','article','category','tag','comment','archive','作者','留言'],
    '多欄式':      ['columns','sidebar','two column','三欄','雙欄'],
    '卡片式':      ['card','tile','grid','masonry','卡片','瀑布'],
}

AUDIENCES: dict[str, list] = {
    'B2B 企業':  ['enterprise','whitepaper','demo request','contact sales','request a demo','roi','b2b','企業方案','索取報價'],
    'B2C 消費者':['buy now','add to cart','shop now','free shipping','限時優惠','立即購買','加入購物車'],
    '年輕族群':  ['gen z','trending','tiktok','instagram','discord','community','潮流','社群','年輕'],
    '專業人士':  ['certification','whitepaper','technical','specification','expert','industry report','認證','技術文件'],
    '一般大眾':  ['family','everyone','community','all ages','大眾','全家','社區'],
}

# ── HELPERS ───────────────────────────────────────────────────────────────────

def _best_match(text: str, keyword_dict: dict) -> str | None:
    t = text.lower()
    scores = {cat: sum(1 for kw in kws if kw.lower() in t) for cat, kws in keyword_dict.items()}
    scores = {k: v for k, v in scores.items() if v > 0}
    return max(scores, key=scores.get) if scores else None


def _extract_hex_colors(soup: BeautifulSoup) -> list[str]:
    pattern = re.compile(
        r'(?:color|background(?:-color)?)\s*:\s*(#[0-9a-fA-F]{3,8}|rgb\([^)]+\))',
        re.IGNORECASE
    )
    raw = []
    for tag in soup.find_all('style'):
        raw += pattern.findall(tag.string or '')
    for el in soup.find_all(style=True):
        raw += pattern.findall(el.get('style', ''))

    hexes = []
    for c in raw:
        c = c.strip()
        if c.startswith('#'):
            c = c[:7]
            if len(c) == 4:
                c = '#' + ''.join(ch * 2 for ch in c[1:])
            if len(c) == 7:
                hexes.append(c.upper())
        elif c.startswith('rgb'):
            nums = re.findall(r'\d+', c)
            if len(nums) >= 3:
                hexes.append('#{:02X}{:02X}{:02X}'.format(*map(int, nums[:3])))

    # Filter out pure black/white as they are likely defaults
    useful = [h for h in hexes if h not in ('#000000', '#FFFFFF', '#FFFFFFFF')]
    top = [c for c, _ in Counter(useful).most_common(8)]
    return top[:5]


def _color_scheme(colors: list[str]) -> str:
    if not colors:
        return '未知'
    bs, warm, cool = [], 0, 0
    for h in colors[:5]:
        try:
            r, g, b = int(h[1:3], 16)/255, int(h[3:5], 16)/255, int(h[5:7], 16)/255
            hue, sat, val = colorsys.rgb_to_hsv(r, g, b)
            bs.append(r*.299 + g*.587 + b*.114)
            if sat > 0.25:
                if hue <= 0.17 or hue >= 0.9:
                    warm += 1
                elif 0.33 <= hue <= 0.67:
                    cool += 1
        except Exception:
            pass
    if not bs:
        return '未知'
    avg = sum(bs) / len(bs)
    if avg < 0.25:
        return '深色系'
    base = '淺色' if avg > 0.72 else ('暖色' if warm > cool else ('冷色' if cool > warm else '中性'))
    if avg > 0.72:
        return base + ('暖調' if warm > cool else '冷調' if cool > warm else '系')
    return base + '系'

# ── MAIN ENTRY ────────────────────────────────────────────────────────────────

HEADERS = {
    'User-Agent': (
        'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) '
        'AppleWebKit/537.36 (KHTML, like Gecko) '
        'Chrome/124.0.0.0 Safari/537.36'
    ),
    'Accept-Language': 'zh-TW,zh;q=0.9,en;q=0.8',
}


def analyze_website(url: str) -> dict:
    if not url.startswith(('http://', 'https://')):
        url = 'https://' + url

    parsed = urlparse(url)
    domain = parsed.netloc

    try:
        resp = requests.get(url, headers=HEADERS, timeout=15, allow_redirects=True)
        resp.encoding = resp.apparent_encoding
        soup = BeautifulSoup(resp.text, 'html.parser')
    except Exception as e:
        raise RuntimeError(f'無法讀取網站：{e}')

    # ── NAME ──────────────────────────────────────────────────
    def _meta(prop=None, name=None):
        if prop:
            t = soup.find('meta', property=prop)
        else:
            t = soup.find('meta', {'name': name})
        return (t.get('content') or '').strip() if t else ''

    name = (_meta('og:site_name')
            or _meta('og:title').split('|')[0].split('–')[0].split('-')[0]
            or (soup.find('title').text.split('|')[0].split('–')[0].split('-')[0].strip()
                if soup.find('title') else '')
            or domain.replace('www.', '').split('.')[0].title())

    # ── DESCRIPTION ───────────────────────────────────────────
    desc = _meta('og:description') or _meta(name='description')
    desc = desc[:250] if desc else ''

    # ── ANALYSIS CORPUS ───────────────────────────────────────
    body_text = soup.get_text(separator=' ', strip=True)[:4000]
    css_text  = ' '.join(s.string or '' for s in soup.find_all('style'))
    corpus    = f'{name} {desc} {_meta(name="keywords")} {body_text}'

    # ── INDUSTRY ──────────────────────────────────────────────
    industry = _best_match(corpus, INDUSTRIES) or '其他'

    # ── STYLE ─────────────────────────────────────────────────
    style = _best_match(corpus, STYLES)
    if not style:
        has_dark  = any(x in css_text for x in ['#000', '#111', '#1a', '#0b', 'dark'])
        has_serif = 'serif' in css_text.lower()
        style = '時尚/現代' if has_dark else ('傳統/復古' if has_serif else '企業/專業')

    # ── LAYOUT ────────────────────────────────────────────────
    layout = _best_match(body_text + css_text, LAYOUTS)
    if not layout:
        has_articles = bool(soup.find_all('article'))
        has_grid     = 'display:grid' in css_text.replace(' ', '') or 'display: grid' in css_text
        layout = '部落格/文章' if has_articles else ('卡片式' if has_grid else '標準式')

    # ── AUDIENCE ──────────────────────────────────────────────
    audience = _best_match(corpus, AUDIENCES) or '一般大眾'

    # ── COLORS ────────────────────────────────────────────────
    colors  = _extract_hex_colors(soup)
    scheme  = _color_scheme(colors)
    primary = colors[0] if colors else '#CCCCCC'

    # ── FAVICON ───────────────────────────────────────────────
    fav = ''
    icon = soup.find('link', rel=lambda r: r and 'icon' in r)
    if icon:
        href = icon.get('href', '')
        fav = href if href.startswith('http') else f'{parsed.scheme}://{parsed.netloc}{href}'
    if not fav:
        fav = f'{parsed.scheme}://{parsed.netloc}/favicon.ico'

    # ── OG IMAGE (used as thumbnail fallback) ─────────────────
    og_img = _meta('og:image') or _meta('twitter:image')

    return {
        'url':            url,
        'name':           name.strip()[:80],
        'description':    desc,
        'industry':       industry,
        'style':          style,
        'layout':         layout,
        'target_audience':audience,
        'color_scheme':   scheme,
        'primary_color':  primary,
        'colors':         colors,
        'favicon_url':    fav,
        'og_image':       og_img,
    }
