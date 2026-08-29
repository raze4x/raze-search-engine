"""
RAZE — Private Search Engine (Single-File Version)
=====================================================
Everything in ONE file — no templates/static folders needed.

Setup:
    pip install flask ddgs anthropic

Optional (for AI Overview):
    Windows:  set ANTHROPIC_API_KEY=your_key_here
    Mac/Linux: export ANTHROPIC_API_KEY=your_key_here

Run:
    python raze.py

Then open: http://localhost:5000
"""

import os
import time
import logging
from functools import lru_cache, wraps

from flask import Flask, render_template_string, request, jsonify
from ddgs import DDGS

try:
    import anthropic
    ANTHROPIC_AVAILABLE = True
except ImportError:
    ANTHROPIC_AVAILABLE = False

logging.basicConfig(level=logging.INFO, format="[RAZE] %(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("raze")

app = Flask(__name__)

# --------------------------------------------------------------------------
# Access control — set RAZE_USERNAME + RAZE_PASSWORD as environment
# variables to lock the whole site down to just you. If either is unset,
# the site stays open to everyone (useful for local testing).
# --------------------------------------------------------------------------

RAZE_USERNAME = os.environ.get("RAZE_USERNAME")
RAZE_PASSWORD = os.environ.get("RAZE_PASSWORD")
AUTH_ENABLED = bool(RAZE_USERNAME and RAZE_PASSWORD)


def check_auth(username, password):
    return username == RAZE_USERNAME and password == RAZE_PASSWORD


def require_auth(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not AUTH_ENABLED:
            return f(*args, **kwargs)
        auth = request.authorization
        if not auth or not check_auth(auth.username, auth.password):
            return (
                "Access restricted.",
                401,
                {"WWW-Authenticate": 'Basic realm="RAZE"'},
            )
        return f(*args, **kwargs)
    return decorated


if AUTH_ENABLED:
    logger.info("Access control: ENABLED (password protected)")
else:
    logger.info("Access control: DISABLED (site is public — set RAZE_USERNAME + RAZE_PASSWORD to lock it)")

ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY")
AI_SUMMARY_ENABLED = ANTHROPIC_AVAILABLE and bool(ANTHROPIC_API_KEY)

if AI_SUMMARY_ENABLED:
    claude_client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
    logger.info("AI Overview: ENABLED")
else:
    claude_client = None
    logger.info("AI Overview: DISABLED (set ANTHROPIC_API_KEY to enable)")


# ==========================================================================
# SEARCH BACKEND
# ==========================================================================

@lru_cache(maxsize=256)
def _cached_search(query, max_results, region, safesearch):
    results = []
    with DDGS() as ddgs:
        for r in ddgs.text(query, region=region, safesearch=safesearch, max_results=max_results):
            results.append({
                "title": r.get("title", ""),
                "url": r.get("href", ""),
                "snippet": r.get("body", ""),
            })
    return results


def run_web_search(query, max_results=12, region="wt-wt", safesearch="moderate"):
    start = time.time()
    try:
        results = _cached_search(query, max_results, region, safesearch)
    except Exception as exc:
        logger.error(f"Search failed for query='{query}': {exc}")
        return [], 0.0
    return results, round(time.time() - start, 3)


def run_image_search(query, max_results=12):
    results = []
    try:
        with DDGS() as ddgs:
            for r in ddgs.images(query, max_results=max_results):
                results.append({
                    "title": r.get("title", ""),
                    "image": r.get("image", ""),
                    "thumbnail": r.get("thumbnail", ""),
                    "url": r.get("url", ""),
                })
    except Exception as exc:
        logger.error(f"Image search failed for query='{query}': {exc}")
    return results


def generate_ai_overview(query, results):
    if not AI_SUMMARY_ENABLED or not results:
        return None
    context = "\n\n".join(
        f"[{i}] {r['title']}\n{r['snippet']}\nSource: {r['url']}"
        for i, r in enumerate(results[:6], start=1)
    )
    prompt = (
        f'You are generating a concise overview for a search engine called RAZE.\n'
        f'User query: "{query}"\n\nSearch results:\n{context}\n\n'
        f"Write a tight 2-4 sentence overview that directly answers the query, "
        f"grounded only in the results above. Reference sources inline like [1], [2]. "
        f"If the results don't clearly answer the query, say so briefly. No preamble."
    )
    try:
        response = claude_client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=300,
            messages=[{"role": "user", "content": prompt}],
        )
        return response.content[0].text.strip()
    except Exception as exc:
        logger.error(f"AI overview failed: {exc}")
        return None


# ==========================================================================
# FRONTEND (embedded — HTML + CSS + JS all in one string)
# ==========================================================================

PAGE_TEMPLATE = """
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>RAZE — Search without the noise</title>
<link href="https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;500;700;800&family=Inter:wght@400;500;600&display=swap" rel="stylesheet">
<style>
:root {
  --black:#050505; --black-soft:#0c0c0c; --panel:#111111; --line:#2a1010;
  --red:#ff1e3c; --red-dim:#7a0f1f; --red-glow:rgba(255,30,60,0.35);
  --text:#e9e5e2; --text-dim:#8a8380; --text-faint:#55504e;
  --mono:'JetBrains Mono',monospace; --sans:'Inter',sans-serif;
}
* { box-sizing: border-box; }
html,body { margin:0; padding:0; background:var(--black); color:var(--text); font-family:var(--sans); height:100%; overflow-x:hidden; }
::selection { background:var(--red); color:var(--black); }
.scanlines { position:fixed; inset:0; pointer-events:none; z-index:999; background:repeating-linear-gradient(to bottom, rgba(255,255,255,0.015) 0px, rgba(255,255,255,0.015) 1px, transparent 1px, transparent 3px); mix-blend-mode:overlay; }
.vignette { position:fixed; inset:0; pointer-events:none; z-index:998; background:radial-gradient(ellipse at center, transparent 40%, rgba(0,0,0,0.6) 100%); }
.boot { position:fixed; inset:0; background:var(--black); z-index:1000; display:flex; flex-direction:column; justify-content:center; padding:4vw; font-family:var(--mono); color:var(--red); font-size:14px; }
.boot-line { opacity:0; animation:bootline .4s forwards; margin-bottom:10px; text-shadow:0 0 8px var(--red-glow); }
.boot-line:nth-child(1){animation-delay:.1s} .boot-line:nth-child(2){animation-delay:.6s} .boot-line:nth-child(3){animation-delay:1.1s}
@keyframes bootline { from{opacity:0; transform:translateX(-6px);} to{opacity:1; transform:translateX(0);} }
.boot-cursor { animation:blink .9s steps(1) infinite; margin-top:6px; }
@keyframes blink { 50%{opacity:0;} }
.app { position:relative; z-index:1; min-height:100vh; display:flex; flex-direction:column; }
.hidden { display:none !important; }
.topbar { padding:22px 4vw 0; }
.logo { display:flex; align-items:baseline; gap:14px; font-family:var(--mono); font-weight:800; font-size:18px; letter-spacing:2px; cursor:pointer; width:fit-content; }
.logo-mark { color:var(--red); text-shadow:0 0 12px var(--red-glow); }
.logo-status { font-family:var(--mono); font-size:10px; color:var(--text-faint); display:flex; align-items:center; gap:6px; margin-left:4px; }
.dot { width:6px; height:6px; border-radius:50%; background:var(--text-faint); }
.dot.on { background:var(--red); box-shadow:0 0 8px var(--red); }
.home { flex:1; display:flex; flex-direction:column; align-items:center; justify-content:center; padding:0 4vw; text-align:center; }
.hero-mark { font-family:var(--mono); font-weight:800; font-size:clamp(56px,12vw,120px); letter-spacing:10px; color:var(--text); position:relative; text-shadow:0 0 20px var(--red-glow), 0 0 60px rgba(255,30,60,0.15); }
.hero-mark::after { content:'RAZE'; position:absolute; left:2px; top:0; color:var(--red); opacity:.5; clip-path:inset(0 0 60% 0); animation:glitch 5s infinite; }
@keyframes glitch { 0%,92%,100%{transform:translate(0,0); opacity:0;} 93%{transform:translate(-2px,1px); opacity:.6;} 94%{transform:translate(2px,-1px); opacity:.3;} 95%{opacity:0;} }
.hero-tag { font-family:var(--mono); color:var(--text-dim); font-size:13px; letter-spacing:2px; margin:14px 0 44px; }
.search-form { width:min(620px,90vw); }
.search-box { display:flex; align-items:center; gap:10px; background:var(--panel); border:1px solid var(--line); border-radius:4px; padding:16px 18px; transition:.2s; }
.search-box:focus-within { border-color:var(--red-dim); box-shadow:0 0 0 1px var(--red-dim), 0 0 24px rgba(255,30,60,0.12); }
.search-box.small { padding:10px 14px; }
.prompt-char { font-family:var(--mono); color:var(--red); font-weight:700; font-size:16px; }
#search-input, #search-input-top { flex:1; background:transparent; border:none; outline:none; color:var(--text); font-family:var(--mono); font-size:16px; }
#search-input::placeholder, #search-input-top::placeholder { color:var(--text-faint); }
.search-submit { background:transparent; border:none; color:var(--text-dim); cursor:pointer; display:flex; padding:4px; transition:.2s; }
.search-submit:hover { color:var(--red); }
.search-actions { display:flex; justify-content:center; gap:12px; margin-top:22px; }
.btn-ghost { font-family:var(--mono); font-size:12px; letter-spacing:1px; background:var(--black-soft); border:1px solid var(--line); color:var(--text-dim); padding:10px 18px; border-radius:3px; cursor:pointer; transition:.2s; }
.btn-ghost:hover { border-color:var(--red-dim); color:var(--text); box-shadow:0 0 16px rgba(255,30,60,0.1); }
.results-view { padding:20px 4vw 80px; max-width:780px; margin:0 auto; width:100%; }
.search-form-top { display:flex; align-items:center; gap:14px; margin-bottom:8px; }
.search-form-top .search-box { flex:1; }
.mode-toggle { display:flex; gap:4px; background:var(--black-soft); border:1px solid var(--line); border-radius:3px; padding:3px; }
.mode-btn { font-family:var(--mono); font-size:11px; letter-spacing:1px; background:transparent; border:none; color:var(--text-faint); padding:7px 12px; border-radius:2px; cursor:pointer; transition:.15s; }
.mode-btn.active { background:var(--red-dim); color:var(--text); }
.meta-line { font-family:var(--mono); font-size:11px; color:var(--text-faint); margin:18px 2px 22px; border-bottom:1px solid var(--line); padding-bottom:14px; }
.ai-overview { background:linear-gradient(180deg, rgba(255,30,60,0.06), transparent); border:1px solid var(--line); border-left:2px solid var(--red); border-radius:3px; padding:18px 20px; margin-bottom:28px; }
.ai-overview-header { font-family:var(--mono); font-size:11px; font-weight:700; letter-spacing:2px; color:var(--red); margin-bottom:10px; }
.ai-overview-body { font-size:14.5px; line-height:1.65; }
.results-list { display:flex; flex-direction:column; gap:26px; }
.result-url { font-family:var(--mono); font-size:11.5px; color:var(--text-faint); margin-bottom:4px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.result-title { font-size:17px; font-weight:600; color:var(--text); text-decoration:none; display:inline-block; margin-bottom:6px; transition:.15s; }
.result-title:hover { color:var(--red); }
.result-snippet { font-size:14px; line-height:1.6; color:var(--text-dim); }
.images-grid { display:grid; grid-template-columns:repeat(auto-fill,minmax(150px,1fr)); gap:12px; }
.image-card { position:relative; border:1px solid var(--line); border-radius:3px; overflow:hidden; aspect-ratio:1; background:var(--panel); display:block; }
.image-card img { width:100%; height:100%; object-fit:cover; transition:.3s; filter:grayscale(.15) contrast(1.05); }
.image-card:hover img { transform:scale(1.05); filter:grayscale(0) contrast(1.1); }
.empty-state, .loading { text-align:center; padding:60px 0; color:var(--text-faint); font-family:var(--mono); font-size:13px; }
.empty-glyph { font-size:32px; color:var(--red-dim); margin-bottom:10px; }
.loader-bar { width:220px; height:2px; background:var(--line); margin:0 auto 14px; overflow:hidden; border-radius:2px; }
.loader-fill { width:40%; height:100%; background:var(--red); box-shadow:0 0 10px var(--red); animation:loading-slide 1.1s ease-in-out infinite; }
@keyframes loading-slide { 0%{transform:translateX(-100%);} 100%{transform:translateX(350%);} }
@media (max-width:640px) { .search-form-top{flex-wrap:wrap;} .mode-toggle{order:3; width:100%; justify-content:center;} .hero-mark{letter-spacing:6px;} }
a:focus-visible, button:focus-visible, input:focus-visible { outline:2px solid var(--red); outline-offset:2px; }
</style>
</head>
<body>
<div class="scanlines"></div>
<div class="vignette"></div>

<div id="boot" class="boot">
  <div class="boot-line">INITIALIZING RAZE_CORE...</div>
  <div class="boot-line">ESTABLISHING SECURE CHANNEL...</div>
  <div class="boot-line">INDEX SYNC: OK</div>
  <div class="boot-cursor">_</div>
</div>

<div id="app" class="app hidden">
  <header class="topbar">
    <div class="logo" id="logo-home">
      <span class="logo-mark">R</span><span>AZE</span>
    </div>
  </header>

  <section id="home" class="home">
    <div class="hero-mark">RAZE</div>
    <div class="hero-tag">// search that cuts through the noise</div>
    <form id="search-form" class="search-form" autocomplete="off">
      <div class="search-box">
        <span class="prompt-char">&gt;</span>
        <input id="search-input" type="text" placeholder="run query..." autofocus>
        <button type="submit" class="search-submit">
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none"><circle cx="11" cy="11" r="7" stroke="currentColor" stroke-width="2"/><path d="M21 21L16.65 16.65" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>
        </button>
      </div>
      <div class="search-actions">
        <button type="submit" class="btn-ghost">RAZE Search</button>
        <button type="button" id="lucky-btn" class="btn-ghost">Feeling Reckless</button>
      </div>
    </form>
  </section>

  <section id="results-view" class="results-view hidden">
    <form id="search-form-top" class="search-form-top" autocomplete="off">
      <div class="search-box small">
        <span class="prompt-char">&gt;</span>
        <input id="search-input-top" type="text" placeholder="run query...">
        <button type="submit" class="search-submit">
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none"><circle cx="11" cy="11" r="7" stroke="currentColor" stroke-width="2"/><path d="M21 21L16.65 16.65" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>
        </button>
      </div>
      <div class="mode-toggle">
        <button type="button" class="mode-btn active" data-mode="web">WEB</button>
        <button type="button" class="mode-btn" data-mode="images">IMAGES</button>
      </div>
    </form>
    <div class="meta-line" id="meta-line"></div>
    <div id="ai-overview" class="ai-overview hidden">
      <div class="ai-overview-header">◆ RAZE OVERVIEW</div>
      <div class="ai-overview-body" id="ai-overview-body"></div>
    </div>
    <div id="results-list" class="results-list"></div>
    <div id="images-grid" class="images-grid hidden"></div>
    <div id="empty-state" class="empty-state hidden">
      <div class="empty-glyph">×</div>
      <div>No results. Try another query.</div>
    </div>
    <div id="loading" class="loading hidden">
      <div class="loader-bar"><div class="loader-fill"></div></div>
      <div>SCANNING NETWORK...</div>
    </div>
  </section>
</div>

<script>
const boot = document.getElementById('boot');
const app = document.getElementById('app');
setTimeout(() => {
  boot.style.transition = 'opacity .4s ease';
  boot.style.opacity = '0';
  setTimeout(() => { boot.classList.add('hidden'); app.classList.remove('hidden'); document.getElementById('search-input').focus(); }, 400);
}, 1700);

const homeView = document.getElementById('home');
const resultsView = document.getElementById('results-view');
const searchForm = document.getElementById('search-form');
const searchInput = document.getElementById('search-input');
const searchFormTop = document.getElementById('search-form-top');
const searchInputTop = document.getElementById('search-input-top');
const luckyBtn = document.getElementById('lucky-btn');
const logoHome = document.getElementById('logo-home');
const metaLine = document.getElementById('meta-line');
const aiOverview = document.getElementById('ai-overview');
const aiOverviewBody = document.getElementById('ai-overview-body');
const resultsList = document.getElementById('results-list');
const imagesGrid = document.getElementById('images-grid');
const emptyState = document.getElementById('empty-state');
const loading = document.getElementById('loading');
const modeButtons = document.querySelectorAll('.mode-btn');
let currentMode = 'web', currentQuery = '';

function escapeHtml(str) { const d = document.createElement('div'); d.textContent = str; return d.innerHTML; }
function showResultsView() { homeView.classList.add('hidden'); resultsView.classList.remove('hidden'); }
function showHomeView() { resultsView.classList.add('hidden'); homeView.classList.remove('hidden'); searchInput.value=''; searchInput.focus(); }
function setLoading(v) { loading.classList.toggle('hidden', !v); if (v) { resultsList.innerHTML=''; imagesGrid.innerHTML=''; aiOverview.classList.add('hidden'); emptyState.classList.add('hidden'); metaLine.textContent=''; } }

function renderWebResults(data) {
  resultsList.classList.remove('hidden'); imagesGrid.classList.add('hidden');
  metaLine.textContent = `${data.count} results · ${data.time}s · query: "${data.query}"`;
  if (data.ai_overview) { aiOverviewBody.textContent = data.ai_overview; aiOverview.classList.remove('hidden'); } else { aiOverview.classList.add('hidden'); }
  if (!data.results.length) { resultsList.innerHTML=''; emptyState.classList.remove('hidden'); return; }
  emptyState.classList.add('hidden');
  resultsList.innerHTML = data.results.map(r => `
    <div class="result-item">
      <div class="result-url">${escapeHtml(r.url)}</div>
      <a class="result-title" href="${escapeHtml(r.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(r.title)}</a>
      <div class="result-snippet">${escapeHtml(r.snippet)}</div>
    </div>`).join('');
}

function renderImageResults(data) {
  resultsList.classList.add('hidden'); aiOverview.classList.add('hidden'); imagesGrid.classList.remove('hidden');
  metaLine.textContent = `${data.results.length} images · query: "${data.query}"`;
  if (!data.results.length) { imagesGrid.innerHTML=''; emptyState.classList.remove('hidden'); return; }
  emptyState.classList.add('hidden');
  imagesGrid.innerHTML = data.results.map(r => `
    <a class="image-card" href="${escapeHtml(r.url)}" target="_blank" rel="noopener noreferrer" title="${escapeHtml(r.title)}">
      <img src="${escapeHtml(r.thumbnail || r.image)}" loading="lazy" alt="${escapeHtml(r.title)}">
    </a>`).join('');
}

async function runSearch(query, mode='web') {
  if (!query.trim()) return;
  currentQuery = query; currentMode = mode;
  showResultsView(); searchInputTop.value = query; setLoading(true);
  try {
    const res = await fetch(`/api/search?q=${encodeURIComponent(query)}&mode=${mode}`);
    const data = await res.json();
    setLoading(false);
    mode === 'images' ? renderImageResults(data) : renderWebResults(data);
  } catch (err) {
    setLoading(false); emptyState.classList.remove('hidden');
    emptyState.querySelector('div:last-child').textContent = 'Connection lost. Backend unreachable.';
  }
}

searchForm.addEventListener('submit', e => { e.preventDefault(); runSearch(searchInput.value, 'web'); });
searchFormTop.addEventListener('submit', e => { e.preventDefault(); runSearch(searchInputTop.value, currentMode); });
luckyBtn.addEventListener('click', () => { if (searchInput.value.trim()) runSearch(searchInput.value, 'web'); });
logoHome.addEventListener('click', showHomeView);
modeButtons.forEach(btn => btn.addEventListener('click', () => {
  modeButtons.forEach(b => b.classList.remove('active')); btn.classList.add('active');
  const mode = btn.dataset.mode;
  if (currentQuery) runSearch(currentQuery, mode); else currentMode = mode;
}));
</script>
</body>
</html>
"""


# ==========================================================================
# ROUTES
# ==========================================================================

@app.route("/")
@require_auth
def home():
    return render_template_string(PAGE_TEMPLATE, ai_enabled=AI_SUMMARY_ENABLED)


@app.route("/api/search")
@require_auth
def api_search():
    query = request.args.get("q", "").strip()
    mode = request.args.get("mode", "web")
    if not query:
        return jsonify({"error": "empty query"}), 400

    if mode == "images":
        results = run_image_search(query)
        return jsonify({"query": query, "mode": "images", "results": results})

    results, elapsed = run_web_search(query)
    overview = generate_ai_overview(query, results) if results else None
    return jsonify({
        "query": query, "mode": "web", "results": results,
        "count": len(results), "time": elapsed, "ai_overview": overview,
    })


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=True)
