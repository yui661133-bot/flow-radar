#!/usr/bin/env python3
"""產生 Claude 版（claude.ai artifact）單檔快照：dist/artifact.html

claude.ai 版讀不到 data/ 目錄，因此把網頁會用到的資料 JSON 嵌入
<script type="application/json" id="EMB">，由 index.html 內既有的
fetch 攔截器（「claude.ai 版：讀不到 data/ 時…」）改從嵌入資料讀取。

不修改 index.html 或 data/，只讀取並輸出到 dist/。

用法：python3 build_artifact.py [--out dist/artifact.html] [--chip-months 14]
"""
import argparse, datetime as dt, glob, json, os, re, sys

ROOT = os.path.dirname(os.path.abspath(__file__))
TPE = dt.timezone(dt.timedelta(hours=8))

# 網頁會 fetch 的固定檔案（見 index.html：files=[...]、cycles、ndc、news、chips/index）
CORE = ['vendor_fin', 'cb_hikes', 'taiex_hist', 'ndc', 'cycles', 'valuation', 'flows', 'series', 'snapshot',
        'market', 'longrun', 'news', 'chips/index', 'xasset', 'regions',
        'breadth', 'twhist', 'bfi82u_hist', 'tdcc/index', 'verify', 'calendar', 'world_idx', 'checks', 'industry_ai', 'picks', 'macro_ip', 'revenue', 'twx', 'rotation', 'risk', 'social', 'fund', 'px', 'debt', 'geo', 'retail_money', 'health', 'qfii', 'five', 'daily_report', 'ops', 'margin_hist', 'daily_research', 'houseview', 'etf', 'ai_mood', 'twvix', 'ma_breadth']  # v34：崩盤預警（台股）、外資事件研究、集保週資料
MARKER = '<script>\n/* claude.ai 版：讀不到 data/ 時，改用發佈時嵌入的資料快照 */'
HEAD_ICONS = re.compile(r'<link rel="apple-touch-icon".*?(?=</head>)', re.S)


def load(rel):
    with open(os.path.join(ROOT, 'data', rel), encoding='utf-8') as f:
        return json.load(f)


def month_keys(n, now):
    y, m = now.year, now.month
    out = []
    for _ in range(n):
        out.append(f'{y:04d}-{m:02d}')
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    return sorted(out)


def build(chip_months):
    now = dt.datetime.now(TPE)
    emb, missing = {}, []
    for k in CORE:
        try:
            emb[f'data/{k}.json'] = load(f'{k}.json')
        except FileNotFoundError:
            missing.append(f'data/{k}.json')
    th = emb.get('data/taiex_hist.json')
    if isinstance(th, dict):  # 擷取用的內部紀錄，網頁不讀，省約 75KB
        for k in ('log', 'months'):
            th.pop(k, None)
    for k in ('data/bfi82u_hist.json', 'data/breadth.json'):  # 回補用的嘗試紀錄，網頁不讀
        if isinstance(emb.get(k), dict):
            emb[k].pop('tried', None)
    for k in month_keys(chip_months, now):
        p = f'chips/{k}.json'
        if os.path.exists(os.path.join(ROOT, 'data', p)):
            emb[f'data/{p}'] = load(p)
    # 新聞存檔：只嵌入最新一個月（單檔較大）
    arch = sorted(glob.glob(os.path.join(ROOT, 'data', 'news_archive', '*.json')))
    if arch:
        rel = os.path.relpath(arch[-1], os.path.join(ROOT, 'data')).replace(os.sep, '/')
        emb[f'data/{rel}'] = load(rel)
    emb['__at'] = now.strftime('%Y/%m/%d %H:%M')

    html = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
    if MARKER not in html:
        sys.exit('找不到 index.html 內的 claude.ai 攔截器標記，停止產生。')
    html = HEAD_ICONS.sub('', html, count=1)  # 圖示與 manifest 在 artifact 內無法載入
    blob = json.dumps(emb, ensure_ascii=False, separators=(',', ':')).replace('</', '<\\/')
    html = html.replace(MARKER, f'<script type="application/json" id="EMB">{blob}</script>\n' + MARKER, 1)
    return html, emb, missing


def summary(emb):
    g = lambda k: emb.get(f'data/{k}.json') or {}
    try:
        t = g('market').get('taiex') or []
        return {
            'flows': (g('flows').get('foreign') or {}).get('dates', [None])[0],
            'market': t[-1][0] if t else None,
            'chips': max((g('chips/index').get('latest') or {None: 0}).keys(), default=None),
            'taiex_hist': (g('taiex_hist').get('range') or [None, None])[1],
            'valuation': (g('valuation').get('range') or [None, None])[1],
            'news': g('news').get('generated_at'),
        }
    except Exception as e:  # 摘要失敗不影響輸出
        return {'error': str(e)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default=os.path.join(ROOT, 'dist', 'artifact.html'))
    ap.add_argument('--chip-months', type=int, default=150)  # 全部月份都嵌入，claude.ai 版才能回看任一月（12/12）
    a = ap.parse_args()
    html, emb, missing = build(a.chip_months)
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    with open(a.out, 'w', encoding='utf-8') as f:
        f.write(html)
    size = len(html.encode('utf-8'))
    print(json.dumps({'out': a.out, 'bytes': size, 'files': len(emb) - 1, 'at': emb['__at'],
                      'missing': missing, 'latest': summary(emb)}, ensure_ascii=False))
    if size > 15 * 1024 * 1024:
        sys.exit('輸出超過 15MB，artifact 上限 16MB，請減少 --chip-months。')


if __name__ == '__main__':
    main()
