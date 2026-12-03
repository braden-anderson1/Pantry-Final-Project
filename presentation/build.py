"""Build the presentation as one self-contained HTML file.

Usage (from the repo root):  python3 presentation/build.py
Writes presentation/Pantry-Presentation-Group-D.html. Standard library only.
"""
import json, re, base64, html, sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import interactive, posh

HERE = os.path.dirname(os.path.abspath(__file__))
DECK = os.path.join(HERE, 'deck')
IMG = os.path.join(os.path.dirname(HERE), 'docs', 'images')
OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, 'Pantry-Presentation-Group-D.html')

d = json.load(open(f'{DECK}/deck.json'))
css = open(f'{DECK}/deck.css').read().split('/* ===== showpiece slides ===== */')[0]

blobs = {
    '/_blob/667cde499f0ebffc2bb9cda4e2d77390': 'tab-home.png',
    '/_blob/965a9ecdf7fadde8f0636ccbf3de728c': 'tab-inventory.png',
    '/_blob/7e48223013578e628739543f9fd53f6f': 'tab-cook-now.png',
}

slides, notes = [], []
ORDER = [x for x in d['order'] if x != 'backup']
for sid in ORDER:
    h = open(f'{DECK}/slides/{sid}.html').read()
    h = posh.unport(h)
    if sid == 'appstack': h = posh.appstack(posh.APPSTACK_NOTES)
    if sid == 'buildstack': h = posh.buildstack(posh.BUILD_NOTES)
    if sid == 'live': h = re.sub(r'<aside>.*?</aside>', '<aside>' + posh.LIVE_NOTES + '</aside>', h, flags=re.S)
    if sid == 'pipeline': h = h.replace('SPEAKER 1 — about 35 seconds, then hand to the demo.', 'SPEAKER 1 — about 35 seconds, then hand to the demo. Click “Run a recipe through the checks” as you start: it takes about 30 seconds and its captions follow what you say below. Click it again to pause or resume.')
    if sid == 'demo': h = h.replace('go to the next slide (screenshots) and narrate the same steps.', 'go to the next slide and press B for the backup screenshots, then narrate the same steps.')
    m = re.search(r'<aside>(.*?)</aside>', h, re.S)
    notes.append(html.unescape(m.group(1)) if m else '')
    h = re.sub(r'<aside>.*?</aside>', '', h, flags=re.S)
    for blob, fn in blobs.items():
        if blob in h:
            b64 = base64.b64encode(open(f'{IMG}/{fn}', 'rb').read()).decode()
            h = h.replace(blob, f'data:image/png;base64,{b64}')
    h = interactive.enhance(sid, h.strip())
    if sid == 'cover': h = posh.cover(h)
    if sid == 'thanks': h = posh.thanks(h)
    if sid == 'live': h = posh.live(h)
    for fn in set(re.findall(r'src="demo-photos/([\w-]+\.jpg)"', h)):
        b64 = base64.b64encode(open(os.path.join(HERE, 'demo-photos', fn), 'rb').read()).decode()
        h = h.replace(f'src="demo-photos/{fn}"', f'src="data:image/jpeg;base64,{b64}"')
    slides.append(h)

assert '/_blob/' not in ''.join(slides)

page = f'''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(d["title"])}</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Playfair+Display:ital,wght@0,600;0,700;1,600&family=Inter:wght@400;600;700&display=swap" rel="stylesheet">
<style>
{css}
/* ---- standalone player ---- */
html, body {{ margin: 0; height: 100%; background: #0B0A08; overflow: hidden; }}
body {{ counter-reset: page; }}
#stage {{ position: absolute; left: 50%; top: 50%; width: 1920px; height: 1080px; transform-origin: 0 0; }}
#stage > section {{ position: absolute; inset: 0; width: 1920px; height: 1080px; visibility: hidden; opacity: 0; transition: opacity .35s ease; }}
#stage > section.active {{ visibility: visible; opacity: 1; }}
#stage > section:not(.active) .rise, #stage > section:not(.active) .live-dot {{ animation: none; }}
#hud {{ position: fixed; left: 16px; bottom: 12px; font: 13px Inter, Arial, sans-serif; color: #8A8478; opacity: 0; transition: opacity .3s; user-select: none; }}
body:hover #hud {{ opacity: 1; }}
#hud kbd {{ border: 1px solid #4A4740; border-radius: 4px; padding: 0 5px; }}
#notes {{ position: fixed; left: 0; right: 0; bottom: 0; max-height: 38vh; overflow: auto; background: rgba(20,19,15,.96); color: #EDE8DC; border-top: 3px solid #CFB87C; font: 17px/1.55 Inter, Arial, sans-serif; padding: 18px 28px 22px; box-sizing: border-box; white-space: pre-wrap; display: none; z-index: 5; }}
#notes.show {{ display: block; }}
#notes b {{ color: #CFB87C; }}
{interactive.CSS}
{posh.CSS}
@media print {{
  html, body {{ overflow: visible; height: auto; background: none; }}
  @page {{ size: 1920px 1080px; margin: 0; }}
  #stage {{ position: static; transform: none !important; width: auto; height: auto; }}
  #stage > section {{ position: relative; visibility: visible; opacity: 1; page-break-after: always; break-after: page; }}
  #stage > section .rise {{ animation: none; }}
  #hud, #notes {{ display: none !important; }}
}}
</style>
</head>
<body>
<div id="stage">
{chr(10).join(slides)}
</div>
<div id="notes"></div>
{interactive.HTML}
{posh.HTML}
<div id="hud"><span id="count"></span> · <kbd>←</kbd><kbd>→</kbd> move · <kbd>F</kbd> full screen · <kbd>N</kbd> speaker notes · <kbd>S</kbd> speaker window · <kbd>L</kbd> laser · <button onclick="toggleOverview()">O</button> all slides</div>
<script>
const NOTES = {json.dumps(notes, ensure_ascii=False)};
const slides = [...document.querySelectorAll('#stage > section')];
const stage = document.getElementById('stage');
const notesEl = document.getElementById('notes');
const chan = 'BroadcastChannel' in window ? new BroadcastChannel('pantry-deck') : null;
let i = 0;

function fit() {{
  const s = Math.min(innerWidth / 1920, innerHeight / 1080);
  stage.style.transform = `translate(-50%, -50%) scale(${{s}})`;
  stage.style.transformOrigin = 'center center';
}}
function esc(t) {{ return t.replace(/[&<>]/g, c => ({{'&':'&amp;','<':'&lt;','>':'&gt;'}})[c]); }}
function show(n, fromRemote) {{
  i = Math.max(0, Math.min(slides.length - 1, n));
  slides.forEach((s, k) => s.classList.toggle('active', k === i));
  document.getElementById('count').textContent = `${{i + 1}} / ${{slides.length}}`;
  notesEl.innerHTML = '<b>Slide ' + (i + 1) + '</b>  ' + esc(NOTES[i] || '(no notes)');
  history.replaceState(null, '', '#' + (i + 1));
  if (chan && !fromRemote) chan.postMessage({{ slide: i }});
  if (window.onSlide) window.onSlide(slides[i], i);
}}
function openSpeaker() {{
  const w = window.open('', 'pantry-speaker', 'width=900,height=700');
  if (!w) return;
  w.document.write(`<!DOCTYPE html><title>Speaker notes · Pantry</title>
<style>body{{margin:0;background:#14130F;color:#EDE8DC;font:20px/1.6 Inter,Arial,sans-serif;padding:28px 36px}}
#h{{display:flex;justify-content:space-between;align-items:baseline;color:#CFB87C;font-weight:700;letter-spacing:2px;text-transform:uppercase;font-size:15px}}
#t{{font-size:44px;font-weight:700;font-variant-numeric:tabular-nums;color:#EDE8DC;letter-spacing:0}}
#n{{white-space:pre-wrap;margin-top:18px}} #nx{{margin-top:28px;color:#8A8478;font-size:16px;white-space:pre-wrap;border-top:1px solid #333;padding-top:14px}}
button{{background:#24221C;color:#EDE8DC;border:1px solid #4A4740;border-radius:8px;padding:8px 18px;font:inherit;font-size:16px;cursor:pointer;margin-right:8px}}</style>
<div id="h"><span id="c"></span><span id="t">0:00</span></div>
<div style="margin-top:12px"><button id="p">← Back</button><button id="f">Next →</button><button id="r">Reset timer</button></div>
<div id="n"></div><div id="nx"></div>
<script>
const ch=new BroadcastChannel('pantry-deck');let start=Date.now();
document.getElementById('r').onclick=()=>start=Date.now();
setInterval(()=>{{const s=Math.floor((Date.now()-start)/1000);document.getElementById('t').textContent=Math.floor(s/60)+':'+String(s%60).padStart(2,'0')}},500);
document.getElementById('p').onclick=()=>ch.postMessage({{go:-1}});
document.getElementById('f').onclick=()=>ch.postMessage({{go:1}});
addEventListener('keydown',e=>{{if(['ArrowRight','ArrowDown',' ','PageDown'].includes(e.key))ch.postMessage({{go:1}});if(['ArrowLeft','ArrowUp','PageUp'].includes(e.key))ch.postMessage({{go:-1}});}});
ch.onmessage=e=>{{if(e.data.render){{document.getElementById('c').textContent=e.data.render.label;document.getElementById('n').textContent=e.data.render.note;document.getElementById('nx').textContent=e.data.render.next;}}}};
ch.postMessage({{hello:1}});
<\\/script>`);
  w.document.close();
  setTimeout(renderRemote, 300);
}}
function renderRemote() {{
  if (!chan) return;
  const nextTitle = slides[i + 1] ? (slides[i + 1].querySelector('h1,h2')?.textContent || '') : 'End of deck';
  chan.postMessage({{ render: {{ label: `Slide ${{i + 1}} of ${{slides.length}}`, note: NOTES[i] || '(no notes)', next: 'Next: ' + nextTitle }} }});
}}
if (chan) chan.onmessage = e => {{
  if (e.data.go) {{ show(i + e.data.go); renderRemote(); }}
  if (e.data.hello) renderRemote();
}};
const _show = show;
show = (n, r) => {{ _show(n, r); renderRemote(); }};

addEventListener('keydown', e => {{
  if (e.metaKey || e.ctrlKey || e.altKey) return;
  if (document.querySelector('#overview.show, #lightbox.show')) return;
  const k = e.key;
  if (['ArrowRight', 'ArrowDown', ' ', 'PageDown', 'Enter'].includes(k)) {{ e.preventDefault(); show(i + 1); }}
  else if (['ArrowLeft', 'ArrowUp', 'PageUp', 'Backspace'].includes(k)) {{ e.preventDefault(); show(i - 1); }}
  else if (k === 'Home') show(0);
  else if (k === 'End') show(slides.length - 1);
  else if (k === 'f' || k === 'F') {{ document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen(); }}
  else if (k === 'n' || k === 'N') notesEl.classList.toggle('show');
  else if (k === 's' || k === 'S') openSpeaker();
}});
addEventListener('click', e => {{
  if (e.target.closest('#notes, #hud, a, button, .ix, #overview, #lightbox')) return;
  show(i + (e.clientX < innerWidth / 3 ? -1 : 1));
}});
EXTRA_JS
addEventListener('resize', fit);
fit();
show((parseInt(location.hash.slice(1)) || 1) - 1);
</script>
</body>
</html>
'''
page = page.replace('EXTRA_JS', interactive.js() + posh.js())
open(OUT, 'w').write(page)
print(OUT, len(page) // 1024, 'KB', len(slides), 'slides')
