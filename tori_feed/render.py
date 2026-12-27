"""Tori feed render job (runs in GitHub Actions, see .github/workflows/tori_feed.yml).

1. Asks Make for work (MAKE_TORI_CLAIM_URL). Make answers with one job:
     {"type": "render",  "rowNumber": 5, "row": {<sheet row by header>}}
     {"type": "publish", "rowNumber": 5, "row": {...}}      (row was set to Goedgekeurd by M)
     {"type": "none"}
2. render: downloads the HeyGen clips (tutor) or the Kling clip (scene), builds the
   Tori-style overlay with HyperFrames, assembles teaser + full video with ffmpeg,
   uploads full video (private), teaser + poster (public) to Supabase storage and saves
   the feed row as a DRAFT. Nothing is published here.
   publish: sets the feed row to published (only after M approved it in the sheet).
3. Reports back to Make (MAKE_TORI_DONE_URL), which updates the sheet, mails M and,
   after publishing, posts the teaser via Metricool.

Local test: TORI_TEST_JSON=tori_feed/tests/<file>.json python tori_feed/render.py
(writes to out/, uploads nothing).
"""
import json, os, re, shutil, subprocess, sys, time, traceback, urllib.error, urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import overlay  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.abspath('work')
OUT = os.path.abspath('out')
SUPA = os.environ.get('SUPABASE_URL', 'https://weblmytwdhpjoajwbfzt.supabase.co').rstrip('/')
KEY = os.environ.get('SUPABASE_SERVICE_ROLE_KEY', '')
ASSETS_TAG = 'tori-feed-assets'
COUNTDOWN = 3.0     # seconds of countdown after the tutor asks the question
TAIL = 1.0          # pause after the tutor's answer


def sh(*cmd, **kw):
    print('+', ' '.join(str(c) for c in cmd)[:300], flush=True)
    return subprocess.run([str(c) for c in cmd], check=True, **kw)


def http(url, data=None, headers=None, method=None, timeout=120):
    body = None
    h = dict(headers or {})
    if data is not None:
        if isinstance(data, (bytes, bytearray)):
            body = data
        else:
            body = json.dumps(data).encode()
            h.setdefault('Content-Type', 'application/json')
    req = urllib.request.Request(url, data=body, headers=h, method=method or ('POST' if body is not None else 'GET'))
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
    try:
        return json.loads(raw.decode() or 'null')
    except ValueError:
        return raw.decode(errors='replace')


def download(url, path):
    req = urllib.request.Request(url, headers={'User-Agent': 'tori-feed-render'})
    with urllib.request.urlopen(req, timeout=300) as r, open(path, 'wb') as f:
        shutil.copyfileobj(r, f)
    print('downloaded', path, os.path.getsize(path), flush=True)
    return path


def duration(path):
    out = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', path],
                         capture_output=True, text=True, check=True).stdout.strip()
    return float(out)


def asset(name):
    """Fixed assets (jingle, tutor CTA clip) live in the GitHub release tori-feed-assets."""
    p = os.path.join(WORK, name)
    if not os.path.exists(p):
        local = os.path.join(HERE, 'assets', name)
        if os.path.exists(local):
            shutil.copy(local, p)
        else:
            sh('gh', 'release', 'download', ASSETS_TAG, '-p', name, '-D', WORK, '--clobber')
    return p


# ---------- timings from the ElevenLabs alignment (written by Make into column "Timings") ----------

def _align(obj):
    if not obj:
        return None
    if isinstance(obj, str):
        try:
            obj = json.loads(obj)
        except ValueError:
            return None
    for k in ('alignment', 'normalized_alignment'):
        if isinstance(obj, dict) and k in obj and obj[k]:
            obj = obj[k]
            break
    if not isinstance(obj, dict) or 'characters' not in obj:
        return None
    return obj


def find_time(al, needle, nth=1, after=0):
    """Start time of the nth occurrence of needle (case-insensitive) in the spoken text."""
    if not al:
        return None
    text = ''.join(al['characters']).lower()
    i = after - 1
    for _ in range(nth):
        i = text.find(needle.lower(), i + 1)
        if i < 0:
            return None
    return float(al['character_start_times_seconds'][i]), i


def spoken_end(al):
    return float(al['character_end_times_seconds'][-1]) if al else None


def tutor_times(row, q_len, a_len, cta_len):
    tm = {}
    try:
        tm = json.loads(row.get('Timings') or '{}')
    except ValueError:
        pass
    qa, aa = _align(tm.get('vraag')), _align(tm.get('antwoord'))
    # the voice changer keeps the rhythm; scale TTS times to the real clip length
    qs = q_len / spoken_end(qa) if qa and spoken_end(qa) else 1.0
    as_ = a_len / spoken_end(aa) if aa and spoken_end(aa) else 1.0
    fa = find_time(qa, 'antwoord a') or find_time(qa, 'antwoord', 1)
    fb = find_time(qa, 'antwoord b') or find_time(qa, 'antwoord', 2)
    a_t = fa[0] * qs if fa else 0.40 * q_len
    b_t = fb[0] * qs if fb else 0.70 * q_len
    ans = q_len + COUNTDOWN
    rule_rel, niet_rel = 0.30 * a_len, 0.58 * a_len
    kort = tm.get('kort') if isinstance(tm, dict) else None
    if kort:  # compact timings: v = [A, B, end of the question clip], n = [rule, second half, end of the answer clip]
        (va, vb, ve), (nr, nn, ne) = kort['v'], kort['n']
        a_t, b_t = va * q_len / ve, vb * q_len / ve
        rule_rel, niet_rel = nr * a_len / ne, nn * a_len / ne
    elif aa:
        text = ''.join(aa['characters'])
        m = re.search(r'!', text)
        start = m.end() if m else 0
        dot = text.find('.', start)
        if dot > 0:
            j = dot + 1
            while j < len(text) and text[j] in ' .':
                j += 1
            if j < len(text):
                rule_rel = float(aa['character_start_times_seconds'][j]) * as_
        fd = find_time(aa, 'dus')
        niet_rel = fd[0] * as_ if fd else rule_rel + 2.7
    full_end = ans + a_len + TAIL
    return dict(a=round(a_t, 2), b=round(b_t, 2), q_end=round(q_len, 2), ans=round(ans, 2),
                rule=round(ans + rule_rel, 2), niet=round(ans + max(niet_rel, rule_rel + 1.5), 2),
                full_end=round(full_end, 2), cta_len=round(cta_len, 2))


SCENE_T = dict(card=5.0, a=6.5, b=8.0, count=10.0, ans=15.0, rule=17.0, full_end=23.0, cta_len=6.0)


# ---------- rendering ----------

def render_overlay(spec, name):
    proj = os.path.join(WORK, f'hf_{name}')
    shutil.rmtree(proj, ignore_errors=True)
    sh('npx', 'hyperframes', 'init', proj, '--example', 'blank', '--non-interactive', '--skip-skills')
    overlay.write_composition(spec, os.path.join(proj, 'index.html'), os.path.join(HERE, 'assets', 'spang_logo.png'))
    mov = os.path.join(WORK, f'ov_{name}.mov')
    sh('npx', 'hyperframes', 'render', '--format', 'mov', '--fps', '30', '-q', 'standard', '-o', mov, cwd=proj)
    return mov


VF = 'scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,fps=30,setsar=1,format=yuv420p'
ENC = ['-c:v', 'libx264', '-preset', 'medium', '-crf', '18', '-pix_fmt', 'yuv420p', '-r', '30',
       '-c:a', 'aac', '-b:a', '192k', '-ar', '48000', '-movflags', '+faststart']


def seg(i, length):
    """video input i, frozen on its last frame up to `length` seconds."""
    return f'[{i}:v]{VF},tpad=stop_mode=clone:stop_duration=30,trim=duration={length:.3f},setpts=PTS-STARTPTS'


def aseg(i, length):
    return f'[{i}:a]aresample=48000,aformat=channel_layouts=stereo,apad,atrim=duration={length:.3f},asetpts=PTS-STARTPTS'


MUSIC_SPEECH, MUSIC_COUNTDOWN, RAMP = 0.06, 0.25, 0.35  # music gain while the tutor talks / during the countdown


def jingle_filter(i, total, loud_from=None, loud_to=None, base=MUSIC_SPEECH, loud=MUSIC_COUNTDOWN):
    if loud_from is None:
        vol = f'{base}'
    else:  # ducked under the voice, fades up for the countdown and back down before she speaks again
        up = f'clip((t-{loud_from:.2f})/{RAMP},0,1)'
        down = f'clip(({loud_to:.2f}-t)/{RAMP},0,1)'
        vol = f"'{base}+{loud - base:.4f}*min({up},{down})'"
    return (f'[{i}:a]aresample=48000,aformat=channel_layouts=stereo,atrim=duration={total:.3f},asetpts=PTS-STARTPTS,'
            f'volume={vol}:eval=frame,afade=t=in:d=0.4,afade=t=out:st={max(0, total - 1.5):.2f}:d=1.5')


# The voice is levelled on its own first; levelling the mix would pull the music up again in every pause.
VOICE_MIX = ('[voice]loudnorm=I=-15:TP=-2:LRA=11,aresample=48000[vn];'
             '[vn][mus]amix=inputs=2:normalize=0:duration=first,alimiter=limit=0.84:level=false[aout]')


def ov_inputs(mov, ranges, first):
    """Overlay cut into ranges, each its own seeked input (no frame buffering) -> [ov]."""
    args, parts, labels = [], [], []
    for k, (a, b) in enumerate(ranges):
        args += ['-ss', f'{a:.3f}', '-t', f'{b - a:.3f}', '-i', mov]
        parts.append(f'[{first + k}:v]setpts=PTS-STARTPTS[o{k}]')
        labels.append(f'[o{k}]')
    if len(ranges) == 1:
        return args, parts[0].replace('[o0]', '[ov]')
    return args, ';'.join(parts) + f';{"".join(labels)}concat=n={len(ranges)}:v=1:a=0[ov]'


def finish(filters, inputs, out):
    fc = ';'.join(filters)
    sh('ffmpeg', '-y', '-v', 'error', *inputs, '-filter_complex', fc, '-map', '[vout]', '-map', '[aout]', *ENC, out)


def build_tutor(row):
    q = download(row['Video vraag'], os.path.join(WORK, 'q.mp4'))
    a = download(row['Video antwoord'], os.path.join(WORK, 'a.mp4'))
    c = asset('cta_tutor.mp4')
    jingle = asset('jingle.mp3')
    ql, al, cl = duration(q), duration(a), duration(c)
    t = tutor_times(row, ql, al, cl)
    print('timings', json.dumps(t), flush=True)
    spec = overlay.tutor_spec(row, t)
    mov = render_overlay(spec, 'tutor')
    ans, end = t['ans'], t['full_end']
    a_len = end - ans
    J = ['-stream_loop', '-1', '-i', jingle]
    full, teaser = os.path.join(OUT, 'full.mp4'), os.path.join(OUT, 'teaser.mp4')
    # full: question (+ countdown freeze) -> answer
    oa, of = ov_inputs(mov, [(0, end)], 3)
    finish([seg(0, ans) + '[v0]', seg(1, a_len) + '[v1]', '[v0][v1]concat=n=2:v=1:a=0[bg]',
            of, '[bg][ov]overlay=0:0:format=auto,format=yuv420p[vout]',
            aseg(0, ans) + '[a0]', aseg(1, a_len) + '[a1]', '[a0][a1]concat=n=2:v=0:a=1[voice]',
            jingle_filter(2, end, t['q_end'], ans) + '[mus]',
            VOICE_MIX],
           ['-i', q, '-i', a, *J, *oa], full)
    # teaser: question (+ countdown) -> "download the Tori app" clip
    tl = ans + cl
    oa, of = ov_inputs(mov, [(0, ans), (end, end + cl)], 3)
    finish([seg(0, ans) + '[v0]', seg(1, cl) + '[v1]', '[v0][v1]concat=n=2:v=1:a=0[bg]',
            of, '[bg][ov]overlay=0:0:format=auto,format=yuv420p[vout]',
            aseg(0, ans) + '[a0]', aseg(1, cl) + '[a1]', '[a0][a1]concat=n=2:v=0:a=1[voice]',
            jingle_filter(2, tl, t['q_end'], ans) + '[mus]',
            VOICE_MIX],
           ['-i', q, '-i', c, *J, *oa], teaser)
    poster_t = min(t['b'] + 1.2, ans - 0.5)
    return full, teaser, poster_t, end


def build_scene(row):
    s = download(row['Scene video'], os.path.join(WORK, 'scene.mp4'))
    jingle = asset('jingle.mp3')
    t = dict(SCENE_T)
    spec = overlay.scene_spec(row, t)
    mov = render_overlay(spec, 'scene')
    ans, end, cl = t['ans'], t['full_end'], t['cta_len']
    J = ['-stream_loop', '-1', '-i', jingle]
    full, teaser = os.path.join(OUT, 'full.mp4'), os.path.join(OUT, 'teaser.mp4')
    oa, of = ov_inputs(mov, [(0, end)], 2)
    finish([seg(0, end) + '[bg]', of, '[bg][ov]overlay=0:0:format=auto,format=yuv420p[vout]',
            jingle_filter(1, end, base=0.5) + ',loudnorm=I=-14:TP=-1.5:LRA=11[aout]'],
           ['-i', s, *J, *oa], full)
    tl = ans + cl
    oa, of = ov_inputs(mov, [(0, ans), (end, end + cl)], 2)
    finish([seg(0, tl) + '[bg]', of, '[bg][ov]overlay=0:0:format=auto,format=yuv420p[vout]',
            jingle_filter(1, tl, base=0.5) + ',loudnorm=I=-14:TP=-1.5:LRA=11[aout]'],
           ['-i', s, *J, *oa], teaser)
    return full, teaser, 9.0, end


def poster(full, t):
    p = os.path.join(OUT, 'poster.jpg')
    sh('ffmpeg', '-y', '-v', 'error', '-ss', f'{t:.2f}', '-i', full, '-frames:v', '1', '-q:v', '3', p)
    return p


# ---------- Supabase ----------

def sb_headers(extra=None):
    h = {'apikey': KEY, 'Authorization': f'Bearer {KEY}'}
    h.update(extra or {})
    return h


def sb_upload(bucket, key, path, ctype):
    with open(path, 'rb') as f:
        data = f.read()
    for wait in (5, 20, 60, None):  # x-upsert makes a repeated upload safe
        try:
            http(f'{SUPA}/storage/v1/object/{bucket}/{key}', data=data, method='POST',
                 headers=sb_headers({'Content-Type': ctype, 'x-upsert': 'true', 'Cache-Control': '3600'}), timeout=600)
            return
        except urllib.error.URLError as e:
            if wait is None or (isinstance(e, urllib.error.HTTPError) and e.code < 500 and e.code != 429):
                raise
            print(f'upload failed ({e}), trying again in {wait} s', flush=True)
            time.sleep(wait)


def sb_rpc(fn, args):
    return http(f'{SUPA}/rest/v1/rpc/{fn}', data=args, headers=sb_headers())


def sb_sign(bucket, key, seconds=7 * 24 * 3600):
    r = http(f'{SUPA}/storage/v1/object/sign/{bucket}/{key}', data={'expiresIn': seconds}, headers=sb_headers())
    url = r.get('signedURL') or r.get('signedUrl')
    return f'{SUPA}/storage/v1{url}' if url and url.startswith('/') else url


def public_url(bucket, key):
    return f'{SUPA}/storage/v1/object/public/{bucket}/{key}'


# ---------- jobs ----------

FEED_ID = re.compile(r'^[a-z0-9][a-z0-9_-]{0,79}$')


def do_render(job, test=False):
    row = job['row']
    fid = (row.get('ID') or '').strip().lower()
    if not FEED_ID.match(fid):
        raise ValueError(f'ID "{fid}" mag alleen kleine letters, cijfers, - en _ bevatten')
    fmt = row['Formaat'].strip()
    if fmt == 'tutor_quiz':
        full, teaser, pt, dur = build_tutor(row)
    elif fmt == 'scene_quiz':
        full, teaser, pt, dur = build_scene(row)
    else:
        raise ValueError(f'onbekend formaat {fmt}')
    post = poster(full, pt)
    full_len = round(duration(full), 2)
    if test:
        print('TEST: outputs in', OUT, flush=True)
        return None
    base = f'feed/{fid}'
    sb_upload('tori-private', f'{base}/video.mp4', full, 'video/mp4')
    sb_upload('tori-media', f'{base}/teaser.mp4', teaser, 'video/mp4')
    sb_upload('tori-media', f'{base}/poster.jpg', post, 'image/jpeg')
    poster_url = public_url('tori-media', f'{base}/poster.jpg')
    sb_rpc('tori_feed_save_draft', dict(p_id=fid, p_title=row['Titel'], p_caption=row.get('Caption') or None,
                                        p_format=fmt, p_level=(row.get('Niveau') or 'beginner').strip(),
                                        p_topic=row.get('Vraag tekst') or None, p_poster_url=poster_url,
                                        p_duration_secs=full_len, p_access_tier='free'))
    return dict(type='rendered', rowNumber=job.get('rowNumber'), id=fid,
                teaser_url=public_url('tori-media', f'{base}/teaser.mp4'),
                full_preview_url=sb_sign('tori-private', f'{base}/video.mp4'),
                poster_url=poster_url, duration=full_len,
                tori_link=f'https://cadence-chunk-reader.mcjstudio.chatgpt.site/v/{fid}')


def do_publish(job):
    row = job['row']
    fid = row['ID'].strip().lower()
    r = sb_rpc('tori_feed_publish', {'p_id': fid})
    return dict(type='published', rowNumber=job.get('rowNumber'), id=fid, published_at=(r or {}).get('published_at'),
                teaser_url=public_url('tori-media', f'feed/{fid}/teaser.mp4'),
                tori_link=f'https://cadence-chunk-reader.mcjstudio.chatgpt.site/v/{fid}',
                poster_url=public_url('tori-media', f'feed/{fid}/poster.jpg'),
                caption=row.get('Caption', ''), title=row.get('Titel', ''))


def claim():
    """Step 1 (no dependencies needed): ask Make for one job and store it in work/job.json."""
    url = os.environ.get('MAKE_TORI_CLAIM_URL')
    has = False
    if not url:
        print('MAKE_TORI_CLAIM_URL is not set yet: nothing to do', flush=True)
    else:
        job = http(url, data={'action': 'claim'})
        if isinstance(job, str):
            try:
                job = json.loads(job)
            except ValueError:
                job = None
        if job and job.get('type') in ('render', 'publish'):
            has = True
            with open(os.path.join(WORK, 'job.json'), 'w') as f:
                json.dump(job, f)
            print('job', job['type'], job.get('rowNumber'), (job.get('row') or {}).get('ID'), flush=True)
        else:
            print('no work', flush=True)
    if os.environ.get('GITHUB_OUTPUT'):
        with open(os.environ['GITHUB_OUTPUT'], 'a') as f:
            f.write(f'job={"yes" if has else "no"}\n')


def run():
    """Step 2: do the claimed job and report the result to Make."""
    with open(os.path.join(WORK, 'job.json')) as f:
        job = json.load(f)
    try:
        res = do_render(job) if job['type'] == 'render' else do_publish(job)
    except Exception as e:  # the sheet shows the error; M can set the row back to retry
        traceback.print_exc()
        res = dict(type='error', job=job.get('type'), rowNumber=job.get('rowNumber'),
                   id=(job.get('row') or {}).get('ID'), message=str(e)[:500])
    http(os.environ['MAKE_TORI_DONE_URL'], data=res)
    print('reported', json.dumps({k: v for k, v in res.items() if k != 'full_preview_url'}), flush=True)
    if res['type'] == 'error':
        sys.exit(1)


def main():
    os.makedirs(WORK, exist_ok=True)
    os.makedirs(OUT, exist_ok=True)
    if os.environ.get('TORI_TEST_JSON'):
        with open(os.environ['TORI_TEST_JSON']) as f:
            do_render(json.load(f), test=True)
    elif len(sys.argv) > 1 and sys.argv[1] == 'claim':
        claim()
    else:
        run()


if __name__ == '__main__':
    main()
