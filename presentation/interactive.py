"""Interactive extras for the standalone HTML deck (not used by the artifact)."""

ARROW = ('<svg class="flow-arrow-svg" width="64" height="24" viewBox="0 0 64 24" aria-hidden="true">'
         '<line x1="0" y1="12" x2="54" y2="12" stroke="currentColor" stroke-width="4"/>'
         '<path d="M50 3 L62 12 L50 21" fill="none" stroke="currentColor" stroke-width="4" '
         'stroke-linejoin="round" stroke-linecap="round"/></svg>')

TIMELINE = [
    ("Nov 27 · Braden", "Braden used Hermes Agent (DeepSeek-V4-Flash) to build the first working app: photo scan, recipe, verify, shopping list."),
    ("Nov 29 · Ethan", "Ethan ran the first QA pass, wrote a report, reproduced 8 bugs and fixed them."),
    ("Nov 30 AM · Lucas, Jack", "Lucas matched the app to our proposal and fixed 19 bugs (PR #3). Jack’s bug bash fixed amounts, units and pricing."),
    ("Nov 30 PM · Lucas, Jack, Marco", "Lucas: Cook Now preferences, diet and allergy rules, I Cooked This, dark mode. Jack: the CU-colors redesign, cookbook and source links. Marco: loading screen, goal checks, Home 1-2-3 path, Balance for Me."),
    ("Dec 1 · Marco", "Marco’s PR #7: goals checked by meal mode, ingredients re-weighted to hit goals, better USDA matching, de-duplicated scans."),
    ("Dec 2 · Jack", "Jack built this presentation with Claude Code from our repo, docs and git history, and planned the live demo with Marco."),
]

FIXES = [
    "Fix: the verifier now checks every amount against what you have, and sends the recipe back if it uses more.",
    "Fix: a store match now has to share the ingredient’s name, so the wrong product can’t set the price.",
    "Fix: the never-use list now matches singular and plural forms.",
]

LINKS = [
    "https://fdc.nal.usda.gov/",
    "https://stock.adobe.com/free",
    None,
]


def enhance(sid, h):
    h = h.replace('<x-connector class="flow-arrow" head="end"></x-connector>', ARROW)

    if sid == 'problem':
        h = h.replace('<p class="big">$3,000</p>', '<p class="big" data-count="3000" data-prefix="$">$3,000</p>')

    if sid == 'pipeline':
        h = h.replace('<div class="flow">', '<div class="flow" id="sim-flow">')
        h = h.replace('<div class="checks rise" style="--i:4">', '<div class="checks rise" style="--i:4" id="sim-checks">')
        h = h.replace('</section>',
                      '<div class="sim-bar"><button class="ix sim-btn" id="sim-run">▶ Run a recipe through the checks</button>'
                      '<p class="sim-status" id="sim-status"></p></div>\n</section>')

    if sid == 'process':
        for k in range(len(TIMELINE)):
            h = h.replace(f'<div class="tl-item rise" style="--i:{k}">',
                          f'<div class="tl-item rise ix" style="--i:{k}" data-tl="{k}" tabindex="0">', 1)
        h = h.replace('<p class="changed-label">', '<p class="changed-label" id="tl-label">')
        h = h.replace('<p class="changed-text">', '<p class="changed-text" id="tl-text">')
        h = h.replace('<h2 class="title">', '<p class="hint">Click a day for detail</p><h2 class="title">', 1)

    if sid == 'testing':
        h = h.replace('<p class="big">526</p>', '<p class="big" data-count="526">526</p>')
        h = h.replace('<p class="big">87</p>', '<p class="big" data-count="87">87</p>')
        parts = h.split('<p class="catch">')
        out = parts[0]
        for k, p in enumerate(parts[1:]):
            body, rest = p.split('</p>', 1)
            out += (f'<p class="catch ix" tabindex="0">{body}<span class="fix">{FIXES[k]}</span></p>' + rest)
        h = out
        h = h.replace('<p class="body">Found only by using the real app with live data:</p>',
                      '<p class="body">Found only by using the real app with live data. Click one to see the fix.</p>')

    if sid == 'backup':
        h = h.replace('<img ', '<img class="ix zoomable" title="Click to enlarge" ')

    if sid == 'credits':
        h = h.replace('<th data-m=', '<th class="ix" tabindex="0" data-m=')
        h = h.replace('testing their code.</p>', 'testing their code. <b>Click a name to see what they built.</b></p>')

    if sid == 'live':
        h = h.replace('<div class="cover-rule rise" style="--i:3"></div>',
                      '<div class="cover-rule rise" style="--i:3"></div>\n'
                      '<p class="rise" style="--i:3;margin:40px 0 0"><a class="ix open-app" href="http://127.0.0.1:7860" target="_blank" rel="noopener">Open Pantry ↗</a></p>')

    if sid == 'thanks':
        h = h.replace('<p class="cover-members">github.com/braden-anderson1/Pantry-Final-Project</p>',
                      '<p class="cover-members"><a class="repo-link" href="https://github.com/braden-anderson1/Pantry-Final-Project" target="_blank" rel="noopener">github.com/braden-anderson1/Pantry-Final-Project</a></p>')
    return h


CSS = r'''
/* ---- interactive extras ---- */
a { color: inherit; text-decoration: underline; text-decoration-color: var(--gold); text-decoration-thickness: 3px; text-underline-offset: 6px; }
a:hover { color: var(--gold-deep); }
.dark a:hover { color: var(--gold); }
.flow-arrow-svg { flex-shrink: 0; color: var(--gold-deep); }
.card { transition: transform .25s ease, box-shadow .25s ease; }
.card:hover { transform: translateY(-6px); box-shadow: 0 20px 40px rgba(20,19,15,.12); }
.hint { position: absolute; right: 128px; top: 128px; margin: 0; font-size: 22px; color: #8A8478; letter-spacing: 1px; }

/* pipeline simulation */
.flow-box { transition: box-shadow .3s, transform .3s, border-color .3s; }
.flow-box.on { border-color: var(--gold); box-shadow: 0 0 0 4px var(--gold), 0 18px 40px rgba(122,101,40,.25); transform: translateY(-6px); }
.flow-box.fail { box-shadow: 0 0 0 4px #C0503A, 0 18px 40px rgba(192,80,58,.25); }
.check { transition: color .3s; }
.check .mark { display: inline-block; width: 40px; font-weight: 700; }
.check.ok .mark { color: #3F7D4E; }
.check.bad { color: #A33E2B; }
.check.bad .mark { color: #C0503A; }
.sim-bar { position: absolute; left: 128px; right: 128px; bottom: 72px; display: flex; align-items: center; gap: 32px; }
.sim-btn { font: 700 24px Inter, Arial, sans-serif; color: var(--cream); background: var(--ink); border: 0; border-radius: 999px; padding: 16px 32px; cursor: pointer; }
.sim-btn:hover { background: var(--gold-deep); }
.sim-btn:disabled { opacity: .5; cursor: default; }
.sim-status { margin: 0; font-size: 26px; color: var(--muted); }

/* timeline */
.tl-item { cursor: pointer; padding: 12px 12px 16px; margin: -12px; border-radius: 14px; transition: background .2s; }
.tl-item:hover { background: rgba(207,184,124,.18); }
.tl-item.sel { background: rgba(207,184,124,.32); }
.credit-matrix th.ix { cursor: pointer; }
.credit-matrix th.ix:hover { color: var(--gold-deep); }
.changed-text { transition: opacity .2s; }

/* testing fixes */
.catch.ix { cursor: pointer; transition: background .2s; border-radius: 0 10px 10px 0; padding-top: 6px; padding-bottom: 6px; }
.catch.ix:hover { background: rgba(207,184,124,.15); }
.catch .fix { display: block; max-height: 0; overflow: hidden; opacity: 0; color: #3F7D4E; font-weight: 600; transition: max-height .35s ease, opacity .35s ease, margin .35s; }
.catch.open .fix { max-height: 120px; opacity: 1; margin-top: 8px; }

/* screenshots */
.zoomable { cursor: zoom-in; transition: transform .25s; }
.zoomable:hover { transform: scale(1.03); }
#lightbox { position: fixed; inset: 0; background: rgba(11,10,8,.92); display: none; align-items: center; justify-content: center; z-index: 20; cursor: zoom-out; }
#lightbox.show { display: flex; }
#lightbox img { max-width: 94vw; max-height: 90vh; border-radius: 12px; box-shadow: 0 30px 80px rgba(0,0,0,.6); }

/* live cue */
.open-app { display: inline-block; font: 700 30px Inter, Arial, sans-serif; color: var(--ink); background: var(--gold); padding: 18px 40px; border-radius: 999px; text-decoration: none; }
.open-app:hover { background: var(--cream); color: var(--ink); }
.repo-link { text-decoration-thickness: 2px; }

/* progress + overview */
#progress { position: fixed; left: 0; top: 0; height: 4px; background: #CFB87C; transition: width .35s ease; z-index: 6; }
#overview { position: fixed; inset: 0; background: rgba(11,10,8,.96); z-index: 15; display: none; overflow: auto; padding: 40px; box-sizing: border-box; }
#overview.show { display: grid; grid-template-columns: repeat(auto-fill, minmax(320px, 1fr)); grid-auto-rows: max-content; gap: 24px; align-content: start; }
.ov-item { display: flex; flex-direction: column; min-height: max-content; cursor: pointer; border-radius: 10px; overflow: hidden; outline: 3px solid transparent; transition: outline-color .2s, transform .2s; background: #24221C; }
.ov-item:hover { outline-color: #CFB87C; transform: translateY(-3px); }
.ov-item.cur { outline-color: #CFB87C; }
.ov-thumb { position: relative; width: 100%; height: 0; padding-top: 56.25%; overflow: hidden; }
.ov-thumb > section { position: absolute; left: 0; top: 0; width: 1920px; height: 1080px; transform-origin: 0 0; visibility: visible !important; opacity: 1 !important; pointer-events: none; }
.ov-thumb .rise { animation: none !important; }
.ov-cap { font: 600 14px Inter, Arial, sans-serif; color: #C9C2B2; padding: 8px 12px; }
#hud button { font: inherit; color: inherit; background: none; border: 1px solid #4A4740; border-radius: 4px; cursor: pointer; padding: 0 6px; }
@media print { #progress, #overview, #lightbox, .sim-bar, .hint { display: none !important; } .catch .fix { max-height: none; opacity: 1; margin-top: 8px; } }
'''

HTML = '''
<div id="progress"></div>
<div id="overview"></div>
<div id="lightbox"><img alt=""></div>
'''

JS = r'''
/* ---- interactive extras ---- */
(function () {
  const TL = __TIMELINE__;
  const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;

  // count-up numbers when a slide appears
  function countUp(sec) {
    sec.querySelectorAll('[data-count]').forEach(el => {
      const end = +el.dataset.count, pre = el.dataset.prefix || '';
      if (reduce) { el.textContent = pre + end.toLocaleString('en-US'); return; }
      const t0 = performance.now(), dur = 1100;
      (function tick(t) {
        const p = Math.min(1, (t - t0) / dur), e = 1 - Math.pow(1 - p, 3);
        el.textContent = pre + Math.round(end * e).toLocaleString('en-US');
        if (p < 1) requestAnimationFrame(tick);
      })(t0);
    });
  }

  // pipeline simulation (slow, with pause: click the button again to pause/resume)
  const run = document.getElementById('sim-run');
  let simTok = 0, simPaused = false, simRunning = false;
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  async function simWait(ms, tok) { let t = 0; while (t < ms) { await sleep(100); if (tok !== simTok) throw 'stop'; if (!simPaused) t += 100; } }
  function resetSim() {
    simTok++; simRunning = false; simPaused = false;
    document.querySelectorAll('#sim-flow .flow-box').forEach(b => b.classList.remove('on', 'fail'));
    document.querySelectorAll('#sim-checks .check').forEach(c => { c.classList.remove('ok', 'bad'); c.querySelector('.mark')?.remove(); });
    const s = document.getElementById('sim-status'); if (s) s.textContent = '';
    if (run) run.textContent = '▶ Run a recipe through the checks';
  }
  if (run) run.addEventListener('click', async () => {
    if (simRunning) { simPaused = !simPaused; run.textContent = simPaused ? '▶ Resume' : '❚❚ Pause'; return; }
    resetSim(); const tok = simTok; simRunning = true; run.textContent = '❚❚ Pause';
    const boxes = [...document.querySelectorAll('#sim-flow .flow-box')];
    const checks = [...document.querySelectorAll('#sim-checks .check')];
    const status = document.getElementById('sim-status');
    const wait = ms => simWait(reduce ? 0 : ms, tok);
    const mark = (c, ok) => { c.querySelector('.mark')?.remove(); c.classList.toggle('ok', ok); c.classList.toggle('bad', !ok);
      const m = document.createElement('span'); m.className = 'mark'; m.textContent = ok ? '✓' : '✗'; c.prepend(m); };
    const light = k => { boxes.forEach((b, j) => b.classList.toggle('on', j === k)); };
    try {
      light(0); status.textContent = '1 · Stock: the kitchen has 100 g chicken, rice, peppers and eggs.'; await wait(4000);
      light(1); status.textContent = '2 · Generate: Qwen writes a chicken fried rice recipe as structured data.'; await wait(4000);
      light(2); status.textContent = '3 · Verify: our code checks it against the kitchen, USDA and Kroger…'; await wait(2000);
      mark(checks[0], false); boxes[2].classList.add('fail');
      status.textContent = '✗ It fails: the recipe uses 300 g chicken, but you only have 100 g.'; await wait(4500);
      status.textContent = '↩ The exact error goes back to Qwen for another try.'; await wait(3500);
      boxes[2].classList.remove('fail'); checks.forEach(c => { c.classList.remove('ok','bad'); c.querySelector('.mark')?.remove(); });
      light(1); status.textContent = '4 · Attempt 2: Qwen rewrites the recipe with 100 g chicken.'; await wait(4000);
      light(2); status.textContent = '5 · Verify again: kitchen…';
      const labels = ['5 · Verify again: kitchen ✓, nutrition…', '5 · Verify again: kitchen ✓, nutrition ✓, price…', '5 · Verify again: kitchen ✓, nutrition ✓, price ✓'];
      for (const [k, c] of checks.entries()) { await wait(1800); mark(c, true); status.textContent = labels[k]; }
      await wait(1500);
      light(3); status.textContent = '✅ Verified on attempt 2: every item in your kitchen, macros from USDA, priced at your Kroger.';
      simRunning = false; run.textContent = '↺ Run again';
    } catch (e) { /* reset while running */ }
  });

  // timeline detail
  const tlLabel = document.getElementById('tl-label'), tlText = document.getElementById('tl-text');
  const tlDefault = tlLabel ? [tlLabel.textContent, tlText.textContent] : null;
  function pickTL(item) {
    const items = document.querySelectorAll('[data-tl]');
    const on = !item.classList.contains('sel');
    items.forEach(x => x.classList.remove('sel'));
    const [lab, txt] = on ? TL[+item.dataset.tl] : tlDefault;
    if (on) item.classList.add('sel');
    tlText.style.opacity = 0;
    setTimeout(() => { tlLabel.textContent = lab; tlText.textContent = txt; tlText.style.opacity = 1; }, 150);
  }
  document.querySelectorAll('[data-tl]').forEach(x => {
    x.addEventListener('click', () => pickTL(x));
    x.addEventListener('keydown', e => { if (e.key === 'Enter') { e.stopPropagation(); pickTL(x); } });
  });

  // credits: click a name to see what they built
  const BUILT = [
    'Braden built the first working version with Hermes Agent: photo scan, recipe, verify and shopping list.',
    'Jack ran the bug bashes and accuracy fixes, redesigned the interface in CU colors, and wrote the docs and this deck.',
    'Lucas matched the app to our proposal, checked Kroger live, and built diet rules, I Cooked This and dark mode.',
    'Marco built the loading screen, goal checks, the guided Home path, Balance for Me and the USDA fixes.',
    'Ethan ran the first QA pass with Hermes Agent, reproduced 8 bugs and fixed them.'];
  const cmd = document.getElementById('cm-detail');
  const cmDefault = cmd ? cmd.innerHTML : '';
  function pickMember(m) {
    const was = document.querySelector('.credit-matrix th.sel');
    document.querySelectorAll('.credit-matrix .sel').forEach(x => x.classList.remove('sel'));
    if (was && was.dataset.m === m) { cmd.innerHTML = cmDefault; return; }
    document.querySelectorAll(`.credit-matrix [data-m="${m}"]`).forEach(x => x.classList.add('sel'));
    cmd.textContent = BUILT[+m];
  }
  document.querySelectorAll('.credit-matrix th[data-m]').forEach(th => {
    th.addEventListener('click', () => pickMember(th.dataset.m));
    th.addEventListener('keydown', e => { if (e.key === 'Enter') { e.stopPropagation(); pickMember(th.dataset.m); } });
  });

  // testing: reveal fixes
  document.querySelectorAll('.catch.ix').forEach(c => c.addEventListener('click', () => c.classList.toggle('open')));

  // lightbox
  const lb = document.getElementById('lightbox');
  document.querySelectorAll('.zoomable').forEach(img => img.addEventListener('click', () => {
    lb.querySelector('img').src = img.src; lb.querySelector('img').alt = img.alt; lb.classList.add('show');
  }));
  lb.addEventListener('click', () => lb.classList.remove('show'));

  // overview grid
  const ov = document.getElementById('overview');
  function buildOverview() {
    ov.innerHTML = '';
    slides.forEach((s, k) => {
      const item = document.createElement('div'); item.className = 'ov-item' + (k === i ? ' cur' : '');
      const th = document.createElement('div'); th.className = 'ov-thumb';
      const clone = s.cloneNode(true); clone.removeAttribute('id'); clone.classList.add('active');
      th.appendChild(clone);
      const cap = document.createElement('div'); cap.className = 'ov-cap';
      cap.textContent = (k + 1) + ' · ' + ((s.querySelector('h1,h2')?.textContent) || s.id);
      item.append(th, cap);
      item.addEventListener('click', ev => { ev.stopPropagation(); ov.classList.remove('show'); show(k); });
      ov.appendChild(item);
    });
    requestAnimationFrame(() => ov.querySelectorAll('.ov-thumb').forEach(th => {
      th.firstChild.style.transform = `scale(${th.clientWidth / 1920})`;
    }));
  }
  window.toggleOverview = () => { if (ov.classList.toggle('show')) buildOverview(); };

  // hook into slide changes
  window.onSlide = (sec, k) => {
    document.getElementById('progress').style.width = ((k + 1) / slides.length * 100) + '%';
    countUp(sec);
    if (sec.id === 'pipeline') resetSim();
  };

  addEventListener('keydown', e => {
    if (e.key === 'Escape') { lb.classList.remove('show'); ov.classList.remove('show'); }
    if ((e.key === 'o' || e.key === 'O') && !e.metaKey && !e.ctrlKey) toggleOverview();
  }, true);
})();
'''


def js():
    import json
    return JS.replace('__TIMELINE__', json.dumps(TIMELINE, ensure_ascii=False))
