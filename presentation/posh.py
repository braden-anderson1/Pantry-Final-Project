"""Showpiece slides and deck-wide polish for the standalone HTML deck."""
import base64, os, json

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)


def b64(path, mime):
    return f'data:{mime};base64,' + base64.b64encode(open(path, 'rb').read()).decode()


HERO = b64(f'{REPO}/pantry/assets/home.jpg', 'image/jpeg')
SHOTS = [
    (b64(f'{REPO}/docs/images/tab-home.png', 'image/png'), 'Home: the guided 1-2-3 path'),
    (b64(f'{REPO}/docs/images/tab-inventory.png', 'image/png'), 'My Kitchen: cards by storage, soonest-spoiling first'),
    (b64(f'{REPO}/docs/images/tab-cook-now.png', 'image/png'), 'Cook Now: a recipe beside its verification report'),
]
QR = open(f'{HERE}/qr.svg').read()

# ------------------------------------------------------------------ app stack
# container-relative boxes: x, y, w, h
NODES = {
    'you':    dict(x=0,    y=195, w=150, h=100, kind='you',  label='', title='You', sub='photos · goals'),
    'ui':     dict(x=220,  y=165, w=340, h=160, kind='',     label='Interface', title='Gradio 6', sub='Python 3.11 · 8 tabs'),
    'core':   dict(x=650,  y=110, w=430, h=270, kind='core', label='Pantry core · our Python', title='Verification engine', sub='All the math, every check, up to 3 attempts. The model never sets a number.'),
    'db':     dict(x=700,  y=445, w=330, h=115, kind='',     label='Storage', title='SQLite', sub='kitchen · goals · plans · cache'),
    'qwen':   dict(x=1230, y=52,  w=410, h=96,  kind='ai',   label='Vision + recipes', title='Qwen3.6-35B-A3B', sub='writes recipes as JSON'),
    'nemo':   dict(x=1230, y=158, w=410, h=96,  kind='ai',   label='Embeddings', title='Nemotron-3-Embed-1B', sub='“scallions” = “green onions”'),
    'usda':   dict(x=1230, y=352, w=410, h=96,  kind='api',  label='Nutrition', title='USDA FoodData Central', sub='real macros per 100 g'),
    'kroger': dict(x=1230, y=458, w=410, h=96,  kind='api',  label='Prices', title='Kroger Products API', sub='your nearest store'),
}
GROUPS = [
    dict(x=1200, y=0,   w=464, h=270, title='Class GPU server · GenAI'),
    dict(x=1200, y=300, w=464, h=270, title='Live data APIs'),
]


def _path(a, b):
    """Bezier from point a to b (horizontal tangents)."""
    (x1, y1), (x2, y2) = a, b
    mx = (x1 + x2) / 2
    return f'M{x1},{y1} C{mx},{y1} {mx},{y2} {x2},{y2}'


def _edges():
    N = NODES
    cy = lambda n: N[n]['y'] + N[n]['h'] / 2
    right = lambda n: N[n]['x'] + N[n]['w']
    core_r = right('core')
    return {
        'p-you-ui':     f"M{right('you')},{cy('you')} L{N['ui']['x']},{cy('ui')}",
        'p-ui-core':    f"M{right('ui')},{cy('ui')} L{N['core']['x']},{cy('core')}",
        'p-core-db':    f"M{N['core']['x'] + N['core']['w']/2},{N['core']['y'] + N['core']['h']} L{N['db']['x'] + N['db']['w']/2},{N['db']['y']}",
        'p-core-qwen':  _path((core_r, 160), (N['qwen']['x'], cy('qwen'))),
        'p-core-nemo':  _path((core_r, 215), (N['nemo']['x'], cy('nemo'))),
        'p-core-usda':  _path((core_r, 290), (N['usda']['x'], cy('usda'))),
        'p-core-kroger': _path((core_r, 340), (N['kroger']['x'], cy('kroger'))),
    }


TRACE = [
    (['you', 'ui'], ['p-you-ui'], 'You ask for dinner, with a craving and your goals.'),
    (['core', 'db'], ['p-ui-core', 'p-core-db'], 'Pantry reads your kitchen, goals and allergies from SQLite.'),
    (['qwen'], ['p-core-qwen'], 'Qwen3.6-35B writes a recipe as structured JSON.'),
    (['nemo'], ['p-core-nemo'], 'Nemotron embeddings match every ingredient to something you own.'),
    (['usda'], ['p-core-usda'], 'USDA FoodData Central supplies the real macros.'),
    (['kroger'], ['p-core-kroger'], 'Kroger prices each ingredient at your nearest store.'),
    (['core'], [], 'Our Python checks every number. A failure goes back to Qwen, up to 3 tries.'),
    (['ui', 'you'], ['p-ui-core', 'p-you-ui'], '✅ A verified recipe and its report appear in Cook Now.'),
]


def appstack(notes):
    edges = _edges()
    svg = ['<svg class="arch-svg" width="1664" height="570" viewBox="0 0 1664 570" aria-hidden="true">']
    for g in GROUPS:
        svg.append(f'<rect class="arch-group" x="{g["x"]}" y="{g["y"]}" width="{g["w"]}" height="{g["h"]}" rx="22"/>')
    for pid, d in edges.items():
        svg.append(f'<path id="{pid}" class="arch-edge" d="{d}"/>')
    for k, pid in enumerate(edges):
        dur = 2.2 + (k % 3) * 0.5
        svg.append(f'<circle class="arch-packet" r="6"><animateMotion dur="{dur}s" begin="{k*0.37:.2f}s" repeatCount="indefinite"><mpath href="#{pid}"/></animateMotion></circle>')
    svg.append('</svg>')
    groups = ''.join(f'<p class="arch-group-title" style="left:{g["x"]+24}px;top:{g["y"]+14}px">{g["title"]}</p>' for g in GROUPS)
    nodes = ''.join(
        f'<div class="arch-node {n["kind"]}" data-node="{k}" style="left:{n["x"]}px;top:{n["y"]}px;width:{n["w"]}px;height:{n["h"]}px">'
        + (f'<p class="an-label">{n["label"]}</p>' if n['label'] else '')
        + f'<p class="an-title">{n["title"]}</p><p class="an-sub">{n["sub"]}</p></div>'
        for k, n in NODES.items())
    return f'''<section id="appstack">
<p class="eyebrow">App software, APIs and models</p>
<h2 class="title">What makes Pantry work</h2>
<div class="arch rise" style="--i:0">{''.join(svg)}{groups}{nodes}</div>
<div class="sim-bar arch-bar"><button class="ix sim-btn" id="trace-run">▶ Trace one recipe</button><p class="sim-status" id="trace-status">Two models on the class server, two live APIs, and our own code in the middle.</p></div>
<aside>{notes}</aside>
</section>'''


APPSTACK_NOTES = """SPEAKER 2 — about 40 seconds. Click “Trace one recipe” as you start; each step holds about 4.5 seconds (about 35 seconds in all), so talk over it. Click the button again to pause or resume.
Here’s what makes Pantry work. You use a Gradio interface, written in Python. In the middle is our own code, the verification engine.
On the right are the GenAI parts. Two models run on the class GPU server: Qwen3.6-35B, which reads photos and writes recipes as structured JSON, and Nemotron embeddings, which match names like “scallions” and “green onions”. Below them are two live data APIs: USDA for nutrition and Kroger for prices. Everything you save lives in SQLite.
The key design choice is the middle box: our Python does all the math and all the checking. The model never sets a calorie count or a price."""

# ---------------------------------------------------------------- build stack
BUILD_NOTES = """SPEAKER 2 — about 35 seconds.
Five people, three AI tools, six days. 54 commits, and 47 of them were co-written with Claude.
Jack, Lucas and Marco worked in Claude Code, the harness, with Claude Opus 5.5 as the model: bug bashes, features, the redesign, tests and docs. Braden and Ethan used Hermes Agent with DeepSeek-V4-Flash on the class server for the first working build and the QA pass. And ChatGPT made one image, the cookbook cover.
And since this is an AI class: this deck was built the same way. Claude Code wrote it from our repo, our docs and our git history, including the animations you’ve seen. Every AI contribution is listed in docs/AI_USAGE.md."""


def buildstack(notes):
    stats = [(54, '', 'commits in 6 days'), (47, '', 'co-written with Claude'), (526, '', 'automated tests'), (7345, '', 'lines of app code')]
    stat_html = ''.join(f'<div class="bs-stat rise" style="--i:{k}"><p class="bs-num" data-count="{n}">{n:,}</p><p class="bs-cap">{c}</p></div>' for k, (n, _, c) in enumerate(stats))
    tools = [
        ('Claude Code', 'Claude Opus 5.5', 'Jack · Lucas · Marco', 'Bug bashes, new features, the redesign, tests and docs', 'claude'),
        ('Hermes Agent', 'DeepSeek-V4-Flash-0731', 'Braden · Ethan', 'The first working build, then the QA pass and its fixes, on the class server', 'hermes'),
        ('ChatGPT', 'OpenAI', 'Jack', 'The “Pantry: The Cookbook” cover image on the Saved tab', 'gpt'),
    ]
    tool_html = ''.join(
        f'<div class="bs-tool {cls} rise" style="--i:{k+4}"><p class="bs-tool-name">{name}</p>'
        f'<div class="bs-chips"><span class="chip"><i>Harness</i>{name if cls != "gpt" else "ChatGPT app"}</span><span class="chip"><i>Model</i>{model}</span></div>'
        f'<p class="bs-who">{who}</p><p class="bs-what">{what}</p></div>'
        for k, (name, model, who, what, cls) in enumerate(tools))
    return f'''<section id="buildstack" class="dark">
<p class="eyebrow">Build stack · AI coding tools</p>
<h2 class="title">Five people, three AIs, six days</h2>
<div class="bs-stats">{stat_html}</div>
<div class="bs-tools">{tool_html}</div>
<div class="bs-meta rise" style="--i:8"><span class="spark">✦</span><p><b>This deck, too.</b> Written and coded in Claude Code from our repo, docs and git history, including every animation you’ve seen. Full record: <b>docs/AI_USAGE.md</b></p></div>
<aside>{notes}</aside>
</section>'''


# ---------------------------------------------------------------- cover / thanks / live
def cover(h):
    h = h.replace('<section id="cover" class="dark nonum" data-transition="fade">',
                  f'<section id="cover" class="dark nonum hero-bg"><div class="hero-img" style="background-image:url({HERO})"></div><div class="hero-shade"></div>')
    h = h.replace('<h1 class="cover-title rise" style="--i:1">Pantry<span class="gold">.</span></h1>',
                  '<h1 class="cover-title">' + ''.join(f'<span class="ch" style="--c:{k}">{c}</span>' for k, c in enumerate('Pantry')) + '<span class="gold dot ch" style="--c:6">.</span></h1>')
    return h


def thanks(h):
    h = h.replace('<section id="thanks" class="dark nonum">',
                  f'<section id="thanks" class="dark nonum hero-bg"><div class="hero-img" style="background-image:url({HERO})"></div><div class="hero-shade"></div>')
    h = h.replace('<div class="cover-wrap">', '<div class="cover-wrap thanks-wrap">')
    h = h.replace('</section>', f'<div class="qr rise" style="--i:3">{QR}<p>Scan for the code, docs<br>and full bug log</p></div>\n</section>', 1)
    return h


def live(h):
    h = h.replace('<section id="live" class="dark nonum" data-transition="fade">',
                  f'<section id="live" class="dark nonum hero-bg"><div class="hero-img" style="background-image:url({HERO})"></div><div class="hero-shade"></div>')
    h = h.replace('<p class="cover-date rise" style="--i:5">About 5 minutes · then back to the slides</p>',
                  '<p class="app-status rise" style="--i:5" id="app-status"><span class="sd"></span><span id="app-status-text">Checking for Pantry…</span></p>'
                  '<p class="cover-date rise" style="--i:6">About 5 minutes · <a href="#" class="ix" id="open-backup">backup screenshots (B)</a></p>')
    return h


LIVE_NOTES = """HAND-OFF CUE — leave this on screen while the demo laptop takes over the projector.
BEFORE CLASS: double-click “Start Pantry” on the Desktop (or run .venv/bin/python run.py in the repo). The pill on this slide turns green when the app is running.
[Speaker 1]: “Enough slides. [Demo A] and [Demo B] are going to show you Pantry running live.”
[Demo A]: click “Open Pantry ↗” (or switch to the browser tab already open on the Home tab) and start step 1 of the script in the previous slide’s notes.
When the demo ends, come back to this tab and press → for App Stack.
If the app or class server won’t respond within about 15 seconds, don’t troubleshoot live: press B for the backup screenshots and narrate the same steps."""


CSS = r'''
/* ===== posh layer ===== */
#stage > section { transition: opacity .6s ease, transform .8s cubic-bezier(.2,.7,.2,1), filter .6s ease; transform: scale(1.015); filter: blur(6px); }
#stage > section.active { transform: none; filter: none; }
section.dark::before { content: ""; position: absolute; inset: 0; pointer-events: none; opacity: .07; mix-blend-mode: overlay; z-index: 0;
  background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='220' height='220'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='.85' numOctaves='3' stitchTiles='stitch'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23n)'/%3E%3C/svg%3E"); }
section > *:not(.sim-bar):not(.hint):not(.qr):not(.hero-img):not(.hero-shade) { position: relative; z-index: 1; }
.sim-bar, .hint { z-index: 2; }

/* hero photo slides */
.hero-bg { overflow: hidden; }
.hero-img { position: absolute !important; inset: -40px; z-index: 0 !important; background-size: cover; background-position: center; filter: blur(1.5px) saturate(1.1); opacity: .55; }
section.active .hero-img { animation: kenburns 26s ease-out both; }
@keyframes kenburns { from { transform: scale(1.12) translateX(30px); } to { transform: scale(1) translateX(0); } }
.hero-shade { position: absolute !important; inset: 0; z-index: 0 !important; background: linear-gradient(90deg, rgba(20,19,15,.97) 0%, rgba(20,19,15,.9) 42%, rgba(20,19,15,.55) 100%), radial-gradient(ellipse at 80% 50%, transparent 0%, rgba(20,19,15,.5) 70%); }
.cover-title .ch { display: inline-block; opacity: 0; transform: translateY(60px) rotate(4deg); filter: blur(10px); }
section.active .cover-title .ch { animation: chIn .9s cubic-bezier(.2,.8,.2,1) forwards; animation-delay: calc(.25s + var(--c) * 70ms); }
@keyframes chIn { to { opacity: 1; transform: none; filter: none; } }
section.active .cover-title .dot { animation: chIn .9s cubic-bezier(.2,.8,.2,1) forwards, glow 3.2s ease-in-out 1.6s infinite; animation-delay: .8s, 1.8s; }
@keyframes glow { 50% { text-shadow: 0 0 40px rgba(207,184,124,.9), 0 0 90px rgba(207,184,124,.45); } }

/* thanks + QR */
.thanks-wrap { width: 1150px; }
.qr { position: absolute !important; right: 128px; top: 50%; margin-top: -230px; width: 380px; background: #F4F0E8; border-radius: 28px; padding: 25px 25px 20px; box-sizing: border-box; text-align: center; box-shadow: 0 30px 80px rgba(0,0,0,.5); }
.qr svg { width: 330px; height: 330px; display: block; }
.qr p { font-size: 22px; line-height: 1.35; color: #4A4740; margin: 16px 0 0; }

/* live cue */
.app-status { display: inline-flex; align-items: center; gap: 14px; font-size: 24px; color: #C9C2B2; margin: 28px 0 0; padding: 10px 22px; border-radius: 999px; background: rgba(255,255,255,.06); border: 1px solid rgba(255,255,255,.12); align-self: flex-start; }
.app-status .sd { width: 14px; height: 14px; border-radius: 50%; background: #8A8478; }
.app-status.up .sd { background: #5FBF77; box-shadow: 0 0 14px #5FBF77; }
.app-status.down .sd { background: #E0533D; }
#lightbox .lb-nav { position: absolute; top: 50%; transform: translateY(-50%); font: 700 40px Inter, Arial; color: #EDE8DC; background: rgba(255,255,255,.08); border: 0; width: 64px; height: 64px; border-radius: 50%; cursor: pointer; }
#lightbox .lb-prev { left: 24px; } #lightbox .lb-next { right: 24px; }
#lightbox .lb-cap { position: absolute; bottom: 24px; left: 0; right: 0; text-align: center; font: 600 18px Inter, Arial; color: #C9C2B2; }
#lightbox .lb-nav[hidden], #lightbox .lb-cap:empty { display: none; }

/* architecture diagram */
.arch { position: relative; width: 1664px; height: 570px; margin-top: 44px; }
.arch-svg { position: absolute !important; left: 0; top: 0; overflow: visible; }
.arch-group { fill: rgba(207,184,124,.08); stroke: #DED7C6; stroke-width: 2; stroke-dasharray: 6 8; }
.arch-group-title { position: absolute !important; margin: 0; font-size: 18px; font-weight: 700; letter-spacing: 2.5px; text-transform: uppercase; color: var(--gold-deep); }
.arch-edge { fill: none; stroke: #CFC5AE; stroke-width: 3; transition: stroke .3s, stroke-width .3s; }
.arch-edge.lit { stroke: var(--gold); stroke-width: 6; stroke-dasharray: 14 10; animation: flow .6s linear infinite; }
@keyframes flow { to { stroke-dashoffset: -24; } }
.arch-packet { fill: var(--gold); opacity: .9; }
.arch-node { position: absolute !important; box-sizing: border-box; background: var(--paper); border: 2px solid var(--line); border-radius: 18px; padding: 14px 20px; display: flex; flex-direction: column; justify-content: center; box-shadow: 0 10px 26px rgba(20,19,15,.07); transition: transform .3s, box-shadow .3s, border-color .3s; }
.arch-node:hover, .arch-node.lit { transform: translateY(-4px) scale(1.02); border-color: var(--gold); box-shadow: 0 0 0 4px rgba(207,184,124,.55), 0 22px 44px rgba(122,101,40,.22); }
.arch-node.you { border-radius: 50px; align-items: center; text-align: center; background: var(--ink); border-color: var(--ink); }
.arch-node.you .an-title { color: var(--cream); } .arch-node.you .an-sub { color: var(--muted-dark); }
.arch-node.core { background: var(--ink); border-color: var(--ink); padding: 26px 32px; }
.arch-node.core .an-title { color: var(--cream); font-size: 42px; } .arch-node.core .an-sub { color: var(--muted-dark); font-size: 24px; }
.arch-node.core .an-label { color: var(--gold); }
.arch-node.ai { border-left: 8px solid var(--gold); }
.arch-node.api { border-left: 8px solid #7C8B6F; }
.an-label { margin: 0; font-size: 16px; font-weight: 700; letter-spacing: 2px; text-transform: uppercase; color: var(--gold-deep); }
.an-title { margin: 4px 0 0; font-family: 'Playfair Display', Georgia, serif; font-size: 30px; font-weight: 700; line-height: 1.1; color: var(--ink); }
.an-sub { margin: 6px 0 0; font-size: 20px; line-height: 1.3; color: var(--muted); }
.arch-bar { bottom: 64px; }

/* build stack */
.bs-stats { display: flex; gap: 0; margin-top: 44px; border-top: 1px solid rgba(207,184,124,.35); border-bottom: 1px solid rgba(207,184,124,.35); }
.bs-stat { flex: 1; padding: 24px 0 22px 0; }
.bs-stat + .bs-stat { padding-left: 40px; border-left: 1px solid rgba(207,184,124,.25); }
.bs-num { margin: 0; font-family: 'Playfair Display', Georgia, serif; font-size: 84px; line-height: 1; font-weight: 700; color: var(--gold); font-variant-numeric: lining-nums tabular-nums; }
.bs-cap { margin: 8px 0 0; font-size: 24px; color: var(--muted-dark); }
.bs-tools { display: flex; gap: 28px; margin-top: 36px; }
.bs-tool { flex: 1; border-radius: 22px; padding: 28px 30px; box-sizing: border-box; background: linear-gradient(160deg, rgba(255,255,255,.08), rgba(255,255,255,.02)); border: 1px solid rgba(255,255,255,.12); box-shadow: inset 0 1px 0 rgba(255,255,255,.08); transition: transform .3s, border-color .3s; }
.bs-tool:hover { transform: translateY(-6px); border-color: var(--gold); }
.bs-tool.claude { background: linear-gradient(160deg, rgba(207,184,124,.22), rgba(207,184,124,.04)); border-color: rgba(207,184,124,.5); }
.bs-tool-name { margin: 0; font-family: 'Playfair Display', Georgia, serif; font-size: 40px; font-weight: 700; color: var(--cream); }
.bs-chips { display: flex; flex-wrap: wrap; gap: 10px; margin-top: 14px; }
.chip { font-size: 19px; color: #EDE8DC; background: rgba(0,0,0,.3); border: 1px solid rgba(255,255,255,.14); border-radius: 999px; padding: 5px 14px; }
.chip i { font-style: normal; color: var(--gold); font-weight: 700; margin-right: 8px; letter-spacing: 1px; text-transform: uppercase; font-size: 15px; }
.bs-who { margin: 16px 0 0; font-size: 22px; font-weight: 700; color: var(--gold); letter-spacing: 1px; }
.bs-what { margin: 6px 0 0; font-size: 24px; line-height: 1.4; color: var(--muted-dark); }
.bs-meta { display: flex; align-items: center; gap: 22px; margin-top: 30px; padding: 18px 28px; border-radius: 16px; background: rgba(207,184,124,.12); border: 1px solid rgba(207,184,124,.35); }
.bs-meta p { margin: 0; font-size: 24px; line-height: 1.4; color: #EDE8DC; }
.bs-meta b { color: var(--gold); }
.spark { font-size: 36px; color: var(--gold); animation: twinkle 2.4s ease-in-out infinite; }
@keyframes twinkle { 50% { opacity: .35; transform: scale(.8) rotate(20deg); } }

/* laser pointer */
#laser { position: fixed; width: 18px; height: 18px; margin: -9px 0 0 -9px; border-radius: 50%; background: #FFE29A; box-shadow: 0 0 12px 4px rgba(255,200,90,.85), 0 0 40px 12px rgba(207,184,124,.5); pointer-events: none; z-index: 30; display: none; }
body.laser { cursor: none; } body.laser #laser { display: block; }

@media (prefers-reduced-motion: reduce) { #stage > section, .hero-img, .cover-title .ch, .arch-packet, .spark { animation: none !important; transition: none !important; filter: none !important; transform: none !important; opacity: 1 !important; } }
@media print { .hero-img { animation: none !important; } .cover-title .ch { opacity: 1 !important; transform: none !important; filter: none !important; } #stage > section { transform: none !important; filter: none !important; } .arch-packet, .arch-bar, #laser { display: none !important; } }
'''

HTML = '<div id="laser"></div>'

JS = r'''
/* ===== posh layer ===== */
(function () {
  const SHOTS = __SHOTS__;
  const TRACE = __TRACE__;
  const wait = ms => new Promise(r => setTimeout(r, ms));

  // trace a recipe through the architecture
  const tr = document.getElementById('trace-run'), ts = document.getElementById('trace-status');
  const tsDefault = ts ? ts.textContent : '';
  let tracing = 0;
  function clearTrace() { document.querySelectorAll('.arch-node.lit, .arch-edge.lit').forEach(e => e.classList.remove('lit')); }
  let trPaused = false, trRunning = false;
  async function trWait(ms, me) { let t = 0; while (t < ms) { await wait(100); if (me !== tracing) throw 'stop'; if (!trPaused) t += 100; } }
  if (tr) tr.addEventListener('click', async () => {
    if (trRunning) { trPaused = !trPaused; tr.textContent = trPaused ? '▶ Resume' : '❚❚ Pause'; return; }
    const me = ++tracing; trRunning = true; trPaused = false; tr.textContent = '❚❚ Pause'; clearTrace();
    try {
      for (const [k, [nodes, edges, cap]] of TRACE.entries()) {
        clearTrace();
        edges.forEach(p => document.getElementById(p)?.classList.add('lit'));
        nodes.forEach(n => document.querySelector(`[data-node="${n}"]`)?.classList.add('lit'));
        ts.textContent = `${k + 1} / ${TRACE.length} · ${cap}`;
        await trWait(4500, me);
      }
      trRunning = false; tr.textContent = '↺ Trace again';
    } catch (e) { /* reset while running */ }
  });
  window.resetTrace = () => { tracing++; trRunning = false; trPaused = false; clearTrace(); if (tr) { tr.textContent = '▶ Trace one recipe'; ts.textContent = tsDefault; } };

  // is the app running?
  const st = document.getElementById('app-status'), stt = document.getElementById('app-status-text');
  let polling = null;
  async function checkApp() {
    try {
      await fetch('http://127.0.0.1:7860/', { mode: 'no-cors', cache: 'no-store' });
      st.className = 'app-status up'; stt.textContent = 'Pantry is running at 127.0.0.1:7860';
    } catch (e) {
      st.className = 'app-status down'; stt.textContent = 'Pantry isn’t running: double-click “Start Pantry” on the Desktop';
    }
  }
  window.watchApp = on => { clearInterval(polling); if (on && st) { checkApp(); polling = setInterval(checkApp, 3000); } };

  // backup screenshot gallery (lightbox from the interactive layer)
  const lb = document.getElementById('lightbox');
  let gi = -1;
  if (lb && !lb.querySelector('.lb-nav')) {
    lb.insertAdjacentHTML('beforeend', '<button class="lb-nav lb-prev" aria-label="Previous">‹</button><button class="lb-nav lb-next" aria-label="Next">›</button><p class="lb-cap"></p>');
  }
  function gallery(k) {
    gi = (k + SHOTS.length) % SHOTS.length;
    const img = lb.querySelector('img'); img.src = SHOTS[gi][0]; img.alt = SHOTS[gi][1];
    lb.querySelector('.lb-cap').textContent = `${gi + 1} / ${SHOTS.length} · ${SHOTS[gi][1]}`;
    lb.querySelectorAll('.lb-nav').forEach(b => b.hidden = false);
    lb.classList.add('show');
  }
  window.openGallery = () => gallery(0);
  lb.querySelector('.lb-prev').addEventListener('click', e => { e.stopPropagation(); gallery(gi - 1); });
  lb.querySelector('.lb-next').addEventListener('click', e => { e.stopPropagation(); gallery(gi + 1); });
  new MutationObserver(() => { if (!lb.classList.contains('show')) { gi = -1; lb.querySelectorAll('.lb-nav').forEach(b => b.hidden = true); lb.querySelector('.lb-cap').textContent = ''; } }).observe(lb, { attributes: true, attributeFilter: ['class'] });
  document.getElementById('open-backup')?.addEventListener('click', e => { e.preventDefault(); e.stopPropagation(); gallery(0); });

  // laser pointer
  const laser = document.getElementById('laser');
  addEventListener('mousemove', e => { laser.style.left = e.clientX + 'px'; laser.style.top = e.clientY + 'px'; });

  addEventListener('keydown', e => {
    if (e.metaKey || e.ctrlKey || e.altKey) return;
    if (lb.classList.contains('show') && gi >= 0) {
      if (e.key === 'ArrowRight') { e.stopImmediatePropagation(); e.preventDefault(); gallery(gi + 1); return; }
      if (e.key === 'ArrowLeft') { e.stopImmediatePropagation(); e.preventDefault(); gallery(gi - 1); return; }
    }
    if (e.key === 'b' || e.key === 'B') { e.stopImmediatePropagation(); lb.classList.contains('show') ? lb.classList.remove('show') : gallery(0); }
    if (e.key === 'l' || e.key === 'L') document.body.classList.toggle('laser');
  }, true);

  // per-slide hooks
  const prev = window.onSlide;
  window.onSlide = (sec, k) => {
    prev && prev(sec, k);
    if (sec.id === 'appstack') resetTrace();
    watchApp(sec.id === 'live');
  };
})();
'''


def js():
    return (JS.replace('__SHOTS__', json.dumps(SHOTS))
              .replace('__TRACE__', json.dumps(TRACE, ensure_ascii=False)))


def unport(h):
    """Undo the artifact's static showpiece markup so the HTML build can apply its own."""
    import re as _re
    h = _re.sub(r'<img class="hero-img" src="/_blob/[0-9a-f]+" alt="">', '', h)
    h = h.replace('<div class="hero-shade"></div>', '').replace(' hero-bg"', '"')
    h = _re.sub(r'<h1 class="cover-title">(?:<span class="ch"[^>]*>.</span>)+<span class="gold dot ch"[^>]*>\.</span></h1>',
                '<h1 class="cover-title rise" style="--i:1">Pantry<span class="gold">.</span></h1>', h)
    h = _re.sub(r'<div class="qr rise".*?</div>\n', '', h, flags=_re.S)
    h = h.replace('<div class="cover-wrap thanks-wrap">', '<div class="cover-wrap">')
    return h
