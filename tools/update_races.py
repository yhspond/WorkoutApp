#!/usr/bin/env python3
"""대회 목록(index.html의 RACES) 업데이트 스크립트 — 마라톤GO(marathongo.co.kr) 기준

사용법 (저장소 최상위에서):
  python3 tools/update_races.py            # 바뀔 내용만 보여 줌 (파일은 그대로)
  python3 tools/update_races.py --apply    # index.html에 반영 + RACES_AT을 오늘 날짜로

규칙 (CLAUDE.md와 같음):
  - 기존 대회의 날짜·이름은 절대 바꾸지 않는다. 대회 id가 '날짜+이름'이라 바꾸면 관심·접수 표시가 떨어진다.
  - 기존 대회는 접수 메모, 집결지, 공식 홈페이지, 접수 마감일만 갱신한다.
  - 마라톤GO의 접수 기간이 이상하면(끝 < 시작, 끝 > 대회일) 기존 값을 그대로 둔다.
  - 같은 날·같은 장소의 중복 등록, 전국 단위 온라인 대회, SKIP 목록은 새로 넣지 않는다.
  - 홈페이지 주소가 대회와 무관해 보이면(BAD_URL) 비운다.
사이트는 robots.txt에서 수집을 허용한다. 요청 사이에 0.5초씩 쉬고, 받은 페이지는 캐시 폴더에 둔다.
네트워크: 클라우드 세션에서는 환경 허용 목록에 marathongo.co.kr이 있어야 한다.
"""
import json, os, re, subprocess, sys, time, datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HTML = os.path.join(ROOT, 'index.html')
SITE = 'https://marathongo.co.kr'
CACHE = os.environ.get('RACE_CACHE') or '/tmp/marathongo-cache'

# 새로 넣지 않을 대회 (이름에 포함되면 제외) / 정확한 이름이 같으면 제외
SKIP_NAMES = ('네버스탑', '제40회UTMBINDEX/ITRA 지리산 종주', '제39회UTMB INDEX/ITRA지리산트레킹', '온라인')
SKIP_EXACT = {'전북특별자치도 3.1절 마라톤'}
# 원본 사이트 오타 바로잡기
FIX_PLACE = {'화엄사주차징': '화엄사 주차장', '화엄사,중산리,중산리': '화엄사·중산리',
             '장충단공원 (장충단 야구장 앞': '장충단공원(장충단 야구장 앞)'}
BAD_URL = ('chatgpt.site',)
# 홈페이지가 여러 대회에 공통인 곳 (짝 맞출 때 홈페이지 일치를 근거로 쓰지 않음)
SHARED_URL = ('mara1080', 'koreatrail', 'rocknrun', 'mtrailrun', 'hope-young', 'myrunup')

ROW = re.compile(r"\['(\d{4}-\d\d-\d\d)', '([^']*)', '([^']*)', '([^']*)', '([^']*)'(?:, '([^']*)', '([^']*)'(?:, '([^']*)')?)?\]")


def get(url, path):
    if not os.path.exists(path):
        subprocess.run(['curl', '-s', '-m', '20', '-o', path, url], check=False)
        time.sleep(0.5)
    with open(path, encoding='utf-8', errors='replace') as f:
        return f.read()


def fetch_races(today):
    os.makedirs(os.path.join(CACHE, 'd'), exist_ok=True)
    sm_path = os.path.join(CACHE, f'sitemap-{today}.xml')
    sm = get(SITE + '/sitemap.xml', sm_path)
    slugs = sorted(set(re.findall(r'raceDetail/domestic/([^<]+)', sm)))
    if not slugs:
        sys.exit('사이트맵을 읽지 못했어요. 네트워크 허용 목록에 marathongo.co.kr이 있는지 확인하세요.')
    year, nxt = today[:4], str(int(today[:4]) + 1)
    # 주소에 연도가 있는 페이지는 앞으로 열릴 해만 읽어요 (11~12월에는 올해 대회가 거의 끝나서 다음 해만)
    years = (nxt,) if today[5:7] >= '11' else (year, nxt)
    targets = [s for s in slugs if any(y in s for y in years) or not re.search(r'20\d\d', s)]
    print(f'읽을 페이지 {len(targets)}개 (0.5초 간격, 캐시: {CACHE})', flush=True)
    out = []
    for slug in targets:
        t = get(f'{SITE}/raceDetail/domestic/{slug}', os.path.join(CACHE, 'd', f'{today}-{slug}.html'))
        m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', t, re.S)
        if not m:
            continue
        d = json.loads(m.group(1))['props']['pageProps'].get('raceDetail') or {}
        if d.get('raceDate'):
            out.append(d)
    return [o for o in out if o['raceDate'] >= today and not o.get('isCancelled')]


def core(n):
    n = re.sub(r'\(.*?\)', '', n)
    n = re.sub(r'^(\d{4}\s*)?(제\s*\d+\s*회\s*)?(\d{4}\s*)?', '', n)
    return re.sub(r'(전국|국제|대회|마라톤|하프|런|레이스|특별자치도|\s|-)', '', n).lower()


def nurl(u):
    return re.sub(r'^https?://(www\.)?', '', (u or '').strip().lower()).rstrip('/')


def place(o):
    p = (o.get('place') or '').strip()
    return FIX_PLACE.get(p, p).replace("'", '’')


def url(o):
    u = (o.get('homepageUrl') or '').strip().replace('http://https://', 'https://').replace("'", '%27')
    return '' if any(b in u for b in BAD_URL) else u


def dd(a, b):
    return abs((datetime.date.fromisoformat(a) - datetime.date.fromisoformat(b)).days)


def md(x):
    return f'{int(x[5:7])}.{int(x[8:10])}'


def valid_period(o, race_d):
    st, en = o.get('applicationStartDate') or '', o.get('applicationEndDate') or ''
    return (st, en) if st and en and st <= en <= race_d else (None, None)


def new_reg(old, o, race_d, today):
    if '국내' in old or '출처' in old:
        return old
    if o.get('isSoldOut'):
        return '접수 마감'
    st, en = valid_period(o, race_d)
    if not st:
        return old
    pre = '선착순 · ' if '선착순' in old else ''
    if en < today:
        return '접수 마감'
    if st > today:
        return f'{pre}{md(st)} 접수 시작 · {md(en)} 마감'
    return f'{pre}{md(en)} 마감'


def memo_end(memo, race_d):
    """'1.31 마감' 같은 메모에서 마감일을 추정 (마라톤GO에 기간이 없을 때만)"""
    m = re.search(r'(\d{1,2})\.(\d{1,2}) 마감', memo)
    if not m:
        return ''
    mo, da = int(m.group(1)), int(m.group(2))
    y = int(race_d[:4]) - (1 if mo > int(race_d[5:7]) else 0)
    try:
        return datetime.date(y, mo, da).isoformat()
    except ValueError:
        return ''


def kinds(o):
    out, n = [], o['raceName']
    if '울트라' in n:
        out.append('울트라')
    elif any(x in n for x in ('트레일', 'UTMB', '지리산', '종주')):
        out.append('트레일')
    for t in (o.get('raceTypeList') or '').split(','):
        t = t.strip()
        m = re.match(r'^(\d+(?:\.\d+)?)\s*(km|k|K)\b', t) or re.match(r'^[A-Z]+\s*(\d+)$', t)
        if t == '풀':
            out.append('F')
        elif t == '하프':
            out.append('H')
        elif m and float(m.group(1)) >= 3:
            v = float(m.group(1))
            out.append(f'{int(v) if v == int(v) else v}K')
    r = []
    for x in out:
        if x not in r:
            r.append(x)
    return '|'.join(r)


def q(x):
    return "'" + str(x).replace("'", '’') + "'"


def main():
    apply = '--apply' in sys.argv
    today = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=9)).date().isoformat()
    html = open(HTML, encoding='utf-8').read()
    fut = fetch_races(today)
    rows = ROW.findall(html)
    used, pairs = set(), {}
    for d, n, r, k, reg, v, u, e in rows:
        best, sc = None, -1
        for o in fut:
            if o['raceDetailUrl'] in used or dd(o['raceDate'], d) > 31:
                continue
            c1, c2 = core(n), core(o['raceName'])
            s = 0
            if c1 and c2 and (c1 in c2 or c2 in c1):
                s += 3
            if v and place(o) == v:
                s += 2
            if u and nurl(o.get('homepageUrl')) == nurl(u) and not any(x in nurl(u) for x in SHARED_URL):
                s += 2
            if o['raceDate'] == d:
                s += 1
            if s >= 3 and s > sc:
                best, sc = o, s
        if best:
            used.add(best['raceDetailUrl'])
            pairs[(d, n)] = best

    log = []

    def fix(m):
        d, n, r, k, reg, v, u, e = (x or '' for x in m.groups())
        o = pairs.get((d, n))
        nr, nv, nu, ne = reg, v, u, e
        if o:
            nr = new_reg(reg, o, d, today)
            nv = place(o) or v
            nu = url(o) or u
            ne = valid_period(o, d)[1] or e
            if o['raceDate'] != d:
                log.append(f'  ※ {d} {n}: 마라톤GO 날짜는 {o["raceDate"]} (날짜는 바꾸지 않음, 확인 필요)')
        if not ne:
            ne = memo_end(nr, d)
        ch = [f'{a} {b!r}→{c!r}' for a, b, c in (('접수', reg, nr), ('집결지', v, nv), ('홈피', u, nu), ('마감일', e, ne)) if b != c]
        if ch:
            log.append(f'  {d} {n}: ' + ' / '.join(ch))
        return '[' + ', '.join(q(x) for x in (d, n, r, k, nr, nv, nu, ne)) + ']'

    html = ROW.sub(fix, html)

    new, seen = [], []
    for o in sorted((o for o in fut if o['raceDetailUrl'] not in used), key=lambda o: o['raceDate']):
        if any(x in o['raceName'] for x in SKIP_NAMES) or o['raceName'] in SKIP_EXACT or o.get('region') == '전국' or '전국 어디서나' in (o.get('place') or ''):
            continue
        if any(x['raceDate'] == o['raceDate'] and place(x) == place(o) and (core(x['raceName']) in core(o['raceName']) or core(o['raceName']) in core(x['raceName']) or nurl(x.get('homepageUrl')) == nurl(o.get('homepageUrl'))) for x in seen):
            log.append(f'  (중복 제외) {o["raceDate"]} {o["raceName"]}')
            continue
        seen.append(o)
        name = re.sub(r'^20\d\d\s*', '', o['raceName']).strip()
        reg = new_reg('', o, o['raceDate'], today)
        new.append('  [' + ', '.join(q(x) for x in (o['raceDate'], name, o.get('region') or o.get('regionCategory') or '', kinds(o), reg, place(o), url(o), valid_period(o, o['raceDate'])[1] or '')) + ']')

    print(f'기준일 {today} · 마라톤GO 예정 대회 {len(fut)}개 · 앱 대회 {len(rows)}개 중 짝 {len(pairs)}개')
    print('바뀌는 기존 대회:')
    print('\n'.join(log) or '  없음')
    print(f'새 대회 {len(new)}개:')
    print('\n'.join(new) or '  없음')

    if apply:
        start = html.index('const RACES = [\n') + len('const RACES = [\n')
        end = html.index('\n].map(r => ({ id:', start)
        allr = [l.rstrip(',') for l in html[start:end].split('\n') if l.strip()] + new
        allr.sort(key=lambda l: re.search(r"'(\d{4}-\d\d-\d\d)'", l).group(1))
        html = html[:start] + ',\n'.join(allr) + html[end:]
        html = re.sub(r"const RACES_AT = '[0-9-]+';", f"const RACES_AT = '{today}';", html)
        before = {(d, n) for d, n, *_ in rows}
        after = {(d, n) for d, n, *_ in ROW.findall(html)}
        assert before <= after, f'기존 대회가 사라졌어요: {before - after}'
        open(HTML, 'w', encoding='utf-8').write(html)
        print(f'반영했어요. 대회 {len(after)}개, RACES_AT {today}. sw.js의 CACHE도 바꾸고 배포하세요.')


if __name__ == '__main__':
    main()
