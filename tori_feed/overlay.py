"""Tori feed overlay: builds the HyperFrames composition (transparent graphics layer)
for a tutor quiz or a scene quiz, in the Tori app style, with the Spang Torie logo
in the upper right corner for the whole video.

Heights of the cards are measured in Chrome (Playwright) first, so long questions or
answers never overlap; then everything is placed with absolute tops.
"""
import base64, html, json, os, re

HERE = os.path.dirname(os.path.abspath(__file__))
FONTS = [('Roboto', 400, 'roboto-latin-400-normal.woff2'), ('Roboto', 500, 'roboto-latin-500-normal.woff2'),
         ('Roboto', 700, 'roboto-latin-700-normal.woff2'), ('Roboto', 900, 'roboto-latin-900-normal.woff2'),
         ('Literata', 500, 'literata-latin-500-normal.woff2'), ('Literata', 600, 'literata-latin-600-normal.woff2')]

SAFE_BOTTOM = 1800   # keep cards clear of the social-media caption area
GAP = 22


def _b64(path):
    with open(path, 'rb') as f:
        return base64.b64encode(f.read()).decode()


def font_css():
    out = []
    for fam, w, fn in FONTS:
        out.append("@font-face{font-family:'%s';font-weight:%d;font-style:normal;font-display:block;"
                   "src:url(data:font/woff2;base64,%s) format('woff2')}" % (fam, w, _b64(os.path.join(HERE, 'fonts', fn))))
    return ''.join(out)


CSS = """
*{margin:0;padding:0;box-sizing:border-box}
html,body{width:1080px;height:1920px;overflow:hidden;background:transparent}
#root{position:relative;width:1080px;height:1920px;font-family:'Roboto',system-ui,sans-serif;color:#1d1b19}
.el{position:absolute;left:50%;transform:translateX(-50%)}
.logo{position:absolute;left:860px;top:40px;width:180px;filter:drop-shadow(0 2px 6px rgba(0,0,0,.55))}
.pill{position:absolute;left:40px;top:62px;background:rgba(29,27,25,.85);color:#fff;font:700 30px/1 'Roboto';letter-spacing:.5px;padding:14px 26px;border-radius:999px}
.card{width:920px;background:#fff;border-radius:24px;padding:28px 34px;box-shadow:0 10px 30px rgba(0,0,0,.25);font:700 46px/1.2 'Roboto';letter-spacing:-.5px}
.card.center{text-align:center}
.eyebrow{display:block;font:600 28px/1.3 'Roboto';letter-spacing:0;color:#b3202a;margin-bottom:8px}
.opt{width:920px;display:flex;align-items:center;gap:24px;background:#fff;border-radius:22px;padding:20px 28px;box-shadow:0 10px 30px rgba(0,0,0,.25)}
.dot{flex:none;width:68px;height:68px;border-radius:50%;display:flex;align-items:center;justify-content:center;background:#f2b134;color:#1d1b19;font:700 36px/1 'Roboto'}
.sr{flex:1;font:600 44px/1.25 'Literata',Georgia,serif;color:#1d1b19}
.mark{flex:none;font:900 48px/1 'Roboto'}
.good{background:#13703d}.good .sr,.good .mark{color:#fff}.good .dot{background:#fff;color:#13703d}
.bad{background:#b3202a}.bad .sr,.bad .mark{color:#fff}.bad .dot{background:#fff;color:#b3202a}
.fb{display:flex;align-items:center;gap:18px;background:#e3f3e8;color:#0d3d22;font:700 54px/1 'Roboto';padding:16px 40px 16px 18px;border-radius:999px;box-shadow:0 10px 30px rgba(0,0,0,.25)}
.fb i{font-style:normal;width:64px;height:64px;border-radius:50%;background:#13703d;color:#fff;display:flex;align-items:center;justify-content:center;font:900 38px/1 'Roboto'}
.count{width:210px;height:210px;border-radius:50%;background:rgba(29,27,25,.88);border:8px solid #f2b134;display:flex;align-items:center;justify-content:center;color:#fff;font:900 120px/1 'Roboto'}
.kies{background:rgba(29,27,25,.88);color:#fff;border-radius:999px;padding:14px 40px;font:700 40px/1 'Roboto';white-space:nowrap}
.rule .eyebrow{font-size:30px}
.rule p{font:500 36px/1.35 'Roboto';letter-spacing:0;color:#1d1b19}
.rule .s{font:600 48px/1.3 'Literata',Georgia,serif;margin-top:12px}
.rule .hl{background:#f2b134;border-radius:8px;padding:0 10px}
.note{width:920px;background:#fff;border-radius:18px;padding:18px 28px;box-shadow:0 10px 30px rgba(0,0,0,.25);font:500 34px/1.3 'Roboto';text-align:center}
.cta{width:920px;background:rgba(29,27,25,.95);color:#f4efe9;border-radius:28px;padding:40px 40px 36px;box-shadow:0 14px 40px rgba(0,0,0,.35)}
.cta h3{font:700 56px/1.15 'Roboto';letter-spacing:-.5px;color:#fff;margin-bottom:22px}
.cta p{display:flex;align-items:center;gap:20px;font:500 38px/1.3 'Roboto';margin:14px 0}
.cta .n{flex:none;width:54px;height:54px;border-radius:50%;background:#f2b134;color:#1d1b19;display:flex;align-items:center;justify-content:center;font:700 30px/1 'Roboto'}
.cta .btn{margin-top:28px;background:#f2b134;color:#1d1b19;border-radius:999px;padding:24px;text-align:center;font:700 42px/1 'Roboto'}
"""

esc = html.escape


def opt(letter, text, state=''):
    mark = {'good': '&#10003;', 'bad': '&#10007;'}.get(state, '')
    return (f'<div class="opt {state}"><span class="dot">{letter}</span>'
            f'<span class="sr">{esc(text)}</span><span class="mark">{mark}</span></div>')


def question(kop, text):
    return f'<div class="card center"><span class="eyebrow">{esc(kop)}</span>{esc(text)}</div>'


def feedback(letter):
    return f'<div class="fb"><i>&#10003;</i>Het is {esc(letter)}!</div>'


def _hl(s):
    """'A boi [no] e nyan aleisi.' -> highlighted word in brackets."""
    return re.sub(r'\[([^\]]+)\]', r'<span class="hl">\1</span>', esc(s))


def rule_card(rule_text, example=''):
    lines = []
    for part in [p.strip() for p in (rule_text or '').split('|') if p.strip()]:
        if '=' in part:
            a, b = part.split('=', 1)
            lines.append(f'<p><b>{esc(a.strip())}</b> = {esc(b.strip())}</p>')
        else:
            lines.append(f'<p>{esc(part)}</p>')
    ex = f'<div class="s">{_hl(example)}</div>' if example else ''
    return f'<div class="card rule"><span class="eyebrow">Regel</span>{"".join(lines)}{ex}</div>'


def note(text):
    return f'<div class="note">{esc(text)}</div>'


CTA = ('<div class="cta"><h3>Wil je het antwoord weten?</h3>'
       '<p><span class="n">1</span>Download de Tori-app</p>'
       '<p><span class="n">2</span>Maak een gratis account</p>'
       '<p><span class="n">3</span>Bekijk de hele video in Tori</p>'
       '<div class="btn">Tori &middot; gratis</div></div>')
QUIZ = '<div class="pill">QUIZ</div>'
COUNT = '<div class="count">3</div>'
KIES = '<div class="kies">Kies A of B!</div>'


def measure(blocks):
    """blocks: {name: html} -> {name: height_px}, measured in Chrome with the real fonts."""
    from playwright.sync_api import sync_playwright
    body = ''.join(f'<div class="m" id="m_{k}" style="position:relative;width:1080px;display:flex;justify-content:center;margin-bottom:10px">{v}</div>'
                   for k, v in blocks.items())
    doc = f'<!doctype html><html><head><meta charset="UTF-8"/><style>{font_css()}{CSS} html,body{{height:auto;overflow:visible}}</style></head><body>{body}</body></html>'
    with sync_playwright() as p:
        kw = {}
        if os.environ.get('CHROME_PATH'):
            kw['executable_path'] = os.environ['CHROME_PATH']
        b = p.chromium.launch(**kw)
        pg = b.new_page(viewport={'width': 1080, 'height': 1920})
        pg.set_content(doc)
        pg.evaluate('document.fonts.ready.then(()=>1)')
        hs = pg.evaluate('''() => { const r = {}; document.querySelectorAll('.m').forEach(d => {
              r[d.id.slice(2)] = Math.ceil(d.firstElementChild.getBoundingClientRect().height); }); return r; }''')
        b.close()
    return hs


def tutor_spec(row, t):
    """t: dict with a, b, q_end, ans, rule, niet, full_end, cta_len (seconds)."""
    A, B, good = row['Optie A'], row['Optie B'], row['Juist'].strip().upper()
    bad = 'A' if good == 'B' else 'B'
    blocks = {'q': question(row['Vraag kop'], row['Vraag tekst']), 'a': opt('A', A), 'b': opt('B', B),
              'count': COUNT, 'kies': KIES, 'fb': feedback(good),
              'rule': rule_card(row.get('Regel tekst', ''), row.get('Regel voorbeeld', '')),
              'note': note(row['Niet-regel']) if row.get('Niet-regel') else '<div></div>', 'cta': CTA}
    h = measure(blocks)
    top0 = 930
    y = {'q': top0}
    y['a'] = y['q'] + h['q'] + 24
    y['b'] = y['a'] + h['a'] + GAP
    y['count'] = y['b'] + h['b'] + 40
    y['kies'] = y['count'] + h['count'] + 30
    y['fb'] = top0 + max(0, (h['q'] - h['fb']) // 2)
    y['rule'] = y['b'] + h['b'] + 30
    y['note'] = y['rule'] + h['rule'] + 20
    bottom = max(y['kies'] + h['kies'], (y['note'] + h['note']) if row.get('Niet-regel') else y['rule'] + h['rule'])
    shift = max(0, bottom - SAFE_BOTTOM)
    shift = min(shift, top0 - 640)          # never climb over the tutor's face
    for k in y:
        y[k] -= shift
    y['cta'] = min(1020, SAFE_BOTTOM - h['cta'])
    ans, end = t['ans'], t['full_end']
    els = [dict(start=0, end=end, raw=True, html=QUIZ),
           dict(start=0, end=ans, y=y['q'], html=blocks['q']),
           dict(start=t['a'], end=ans, y=y['a'], html=blocks['a']),
           dict(start=t['b'], end=ans, y=y['b'], html=blocks['b'])]
    els += countdown(t['q_end'], round(ans - t['q_end']), y['count'], y['kies'])
    els += [dict(start=ans, end=end, y=y['fb'], html=blocks['fb']),
            dict(start=ans, end=t['rule'], y=y[bad.lower()], html=opt(bad, A if bad == 'A' else B, 'bad'), pop=False),
            dict(start=ans, end=end, y=y[good.lower()], html=opt(good, A if good == 'A' else B, 'good'), pop=False),
            dict(start=t['rule'], end=end, y=y['rule'], html=blocks['rule'])]
    if row.get('Niet-regel'):
        els.append(dict(start=t['niet'], end=end, y=y['note'], html=blocks['note']))
    els.append(dict(start=end, end=end + t['cta_len'], y=y['cta'], html=CTA))
    return dict(duration=round(end + t['cta_len'], 3), els=els)


def scene_spec(row, t):
    """t: card, a, b, count, ans, rule, full_end, cta_len."""
    A, B, good = row['Optie A'], row['Optie B'], row['Juist'].strip().upper()
    bad = 'A' if good == 'B' else 'B'
    blocks = {'q': question(row['Vraag kop'], row['Vraag tekst']), 'a': opt('A', A), 'b': opt('B', B),
              'count': COUNT, 'kies': KIES, 'fb': feedback(good),
              'rule': rule_card(row.get('Regel tekst', ''), row.get('Regel voorbeeld', '')), 'cta': CTA}
    h = measure(blocks)
    y = {'q': 200, 'a': 1390}
    y['b'] = y['a'] + h['a'] + GAP
    # the rule card takes the place of the wrong answer once that has been shown red
    if bad == 'B':
        need = max(y['b'] + h['b'], y['b'] + h['rule'])
    else:                 # wrong answer on top: rule takes its place, right answer moves below the rule
        need = max(y['b'] + h['b'], y['a'] + h['rule'] + GAP + h['b'])
    if need > SAFE_BOTTOM:
        d = need - SAFE_BOTTOM
        y['a'] -= d; y['b'] -= d
    y['rule'] = y[bad.lower()]
    if bad == 'A':
        y['b_after'] = y['rule'] + h['rule'] + GAP
    y['fb'] = y['a'] - h['fb'] - 40
    y['kies'] = y['fb'] - 30 - h['kies']
    y['count'] = min(1060, y['kies'] - 30 - h['count'])
    y['kies'] = y['count'] + h['count'] + 30
    y['cta'] = min(1020, SAFE_BOTTOM - h['cta'])
    ans, end = t['ans'], t['full_end']
    els = [dict(start=0, end=end, raw=True, html=QUIZ),
           dict(start=t['card'], end=end, y=y['q'], html=blocks['q']),
           dict(start=t['a'], end=ans, y=y['a'], html=blocks['a']),
           dict(start=t['b'], end=ans, y=y['b'], html=blocks['b'])]
    els += countdown(t['count'], round(ans - t['count']), y['count'], y['kies'])
    els.append(dict(start=ans, end=end, y=y['fb'], html=blocks['fb']))
    good_html = opt(good, A if good == 'A' else B, 'good')
    bad_html = opt(bad, A if bad == 'A' else B, 'bad')
    if bad == 'B':
        els += [dict(start=ans, end=end, y=y['a'], html=good_html, pop=False),
                dict(start=ans, end=t['rule'], y=y['b'], html=bad_html, pop=False),
                dict(start=t['rule'], end=end, y=y['rule'], html=blocks['rule'])]
    else:
        els += [dict(start=ans, end=t['rule'], y=y['a'], html=bad_html, pop=False),
                dict(start=ans, end=t['rule'], y=y['b'], html=good_html, pop=False),
                dict(start=t['rule'], end=end, y=y['rule'], html=blocks['rule']),
                dict(start=t['rule'], end=end, y=y['b_after'], html=good_html, pop=False)]
    els.append(dict(start=end, end=end + t['cta_len'], y=y['cta'], html=CTA))
    return dict(duration=round(end + t['cta_len'], 3), els=els)


def countdown(start, n, y, y_kies):
    n = max(1, int(n))
    out = [dict(start=start + k, end=start + k + 1, y=y, html=f'<div class="count">{n - k}</div>', pop=(k == 0)) for k in range(n)]
    out.append(dict(start=start, end=start + n, y=y_kies, html=KIES))
    return out


def write_composition(spec, out_html, logo_path):
    dur = spec['duration']
    logo = _b64(logo_path)
    els, anims = [], []
    els.append(f'<img class="logo clip" data-start="0" data-duration="{dur}" src="data:image/png;base64,{logo}"/>')
    for i, e in enumerate(spec['els']):
        s, t = round(e['start'], 3), round(e['end'], 3)
        if t - s <= 0.01:
            continue
        eid = f'e{i}'
        cls = 'clip' if e.get('raw') else 'el clip'
        style = '' if e.get('raw') else f' style="top:{int(e["y"])}px"'
        els.append(f'<div id="{eid}" class="{cls}" data-start="{s}" data-duration="{round(t - s, 3)}"{style}>{e["html"]}</div>')
        if e.get('pop', True):
            anims.append(f'tl.fromTo("#{eid}",{{opacity:0,y:24}},{{opacity:1,y:0,duration:0.25,ease:"power2.out"}},{s});')
    gsap = open(os.path.join(HERE, 'assets', 'gsap.min.js')).read()
    doc = f'''<!doctype html><html lang="nl"><head><meta charset="UTF-8"/><meta name="viewport" content="width=1080, height=1920"/>
<script>{gsap}</script><style>{font_css()}{CSS}</style></head><body>
<div id="root" data-composition-id="main" data-start="0" data-duration="{dur}" data-width="1080" data-height="1920">
{"".join(els)}
</div><script>const tl=gsap.timeline({{paused:true}});{"".join(anims)}window.__timelines=window.__timelines||{{}};window.__timelines["main"]=tl;tl.seek(0);</script></body></html>'''
    with open(out_html, 'w') as f:
        f.write(doc)
    return dur
