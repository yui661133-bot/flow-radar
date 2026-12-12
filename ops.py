"""團隊作業狀態 → data/ops.json（排程頁「目前作業狀態」與日報使用）

內容：
  partners  每位夥伴：待辦／已完成數、下一項、今天是否有動作（commit 訊息或 BACKLOG 勾選）、狀態（工作中／排隊中／閒置）
  jobs      主要 GitHub Actions 的最近一次執行時間與結果、下一次排程（台北時間）
  data      主要資料檔的資料日與更新時間
  tasks     Claude 排程任務（固定清單，與 docs/team 一致）
需在 GitHub Actions 內執行（使用 GH_TOKEN 讀取工作流程紀錄）；本機執行時 jobs 會是空的。
"""
import json, os, re, subprocess, datetime as dt

TZ = dt.timezone(dt.timedelta(hours=8))
NOW = dt.datetime.now(TZ)
TODAY = NOW.date().isoformat()
REPO = os.environ.get('GITHUB_REPOSITORY', 'yui661133-bot/flow-radar')

# 角色登錄檔：docs/team/roles.json（主控可新增角色）
REG = json.load(open('docs/team/roles.json', encoding='utf-8'))
ROLES = [r['name'] for r in sorted(REG['roles'], key=lambda r: r['tier'])]
ALIAS = {a: r['name'] for r in REG['roles'] for a in r.get('aliases', [])}
TIER = {r['name']: r['tier'] for r in REG['roles']}

# Claude 排程任務（雲端，Actions 看不到，固定列出；時間為台北）
TASKS = [
    {'name': '主控（接續處理下一個問題）', 'when': '每小時 :17', 'role': '研究主管／團隊總控'},
    {'name': '研究週會紀要', 'when': '每週一 09:37', 'role': '研究主管／團隊總控'},
    {'name': '分頁規劃報告（每日一份）', 'when': '每天 10:37', 'role': '輪值（依 BACKLOG）'},
    {'name': '每日新增數據功能', 'when': '每天 15:43', 'role': '資料工程師／AI 應用與自動化工程師'},
    {'name': '每週新功能開發', 'when': '每週三 14:23', 'role': '全端工程師'},
    {'name': '星盤日報', 'when': '每天 20:47', 'role': '日報編輯'},
    {'name': '星盤週報', 'when': '每週六', 'role': '研究助理／內容編輯'},
    {'name': '資安站長（網站）', 'when': '每天 07:13', 'role': '獨立稽核與 QA'},
    {'name': '資安站長（電腦，只回報）', 'when': '每天 20:47', 'role': '獨立稽核與 QA'},
]
JOBS = [('fetch.yml', '市場資料（收盤後）', '平日 17:50 起，18:35／19:35／20:35 補跑；早上 05:50～07:50 再檢查'),
        ('news.yml', '新聞', '每 2 小時'), ('social.yml', 'PTT 社群情緒', '08:20、13:50、21:20'),
        ('assist.yml', '基本面與價格歷史', '平日 18:53'), ('health.yml', '盤勢體檢與五條件回測', '平日 19:23'),
        ('retailmoney.yml', '散戶資金流向（官方月資料）', '每天 09:17'), ('revenue.yml', 'AI 供應鏈月營收', '每月 1～15 日 10:17、每週一'),
        ('bfi82u.yml', '外資買賣超歷史回補', '手動／自動接續'), ('marginfill.yml', '融資餘額歷史回補', '手動／自動接續')]


def role_of(text, default):
    m = re.search(r'（負責：([^）]+)）', text)
    if m:
        r = re.split(r'[；;，,]', m.group(1).strip())[0].strip()  # 「總經研究員；規格 …」只取第一段
        if r in ROLES: return r
        for x in ROLES:
            if r.startswith(x): return x
        for k, v in ALIAS.items():
            if k in r: return v
        return r if r in ROLES else default
    for r in ROLES:
        if text.lstrip('- []x').startswith(r.split('／')[0]): return r
    for k, v in ALIAS.items():
        if text.lstrip('- []x').startswith(k): return v
    return default


def why(t):
    m = re.search(r'（期限原因：([^）]+)）', t)
    return m.group(1).strip() if m else None


def clean(t, sec):
    t = re.sub(r'（期限原因：[^）]+）', '', t)
    t = re.sub(r'\s*→\s*[^（]*', '', t)          # 去掉「→ docs/…」路徑
    t = re.sub(r'（\d{1,2}/\d{1,2}）', '', t).strip()
    if sec.startswith('分頁規劃書') and not t.startswith('分頁規劃'): t = '分頁規劃書：' + t
    return t


def due(t):
    m = re.findall(r'（(\d{1,2})/(\d{1,2})）', t)
    if not m: return None
    mo, d = int(m[-1][0]), int(m[-1][1]); y = NOW.year + (1 if mo < NOW.month - 3 else 0)
    return f'{y}-{mo:02d}-{d:02d}'


HOLD = re.compile(r'先放著|暫緩|延後到 ?20\d\d|需產品負責人拍板|等你拍板|產品負責人拍板；')
CAP = 2  # 每角色每天排定上限（AGENTS.md 5.0.3：每人每天 1～2 件）


def schedule(todo):
    """#29 產品負責人 12/12：未執行工作由主控自動排定執行日期、逾期自動順延（不改 BACKLOG 原期限）。
    規則：有期限且未逾期 → 排在期限日（若當天已滿則提前到最近空檔）；逾期 → 從今天起最近空檔，標「順延自」；
    沒期限 → 依 BACKLOG 順序從今天起填空檔；等拍板／暫緩／延後者不排日，標原因。每角色每天最多 CAP 件。"""
    t0 = NOW.date(); used = {}
    def slot(start, latest=None):
        d = max(start, t0)
        while used.get(d.isoformat(), 0) >= CAP: d += dt.timedelta(days=1)
        if latest and d > latest:  # 期限日已滿：往前找空檔
            d = latest
            while d > t0 and used.get(d.isoformat(), 0) >= CAP: d -= dt.timedelta(days=1)
        used[d.isoformat()] = used.get(d.isoformat(), 0) + 1; return d.isoformat()
    out = {}
    hold = [x for x in todo if HOLD.search(x['text'])]
    rest = [x for x in todo if x not in hold]
    WKD = {'一': 0, '二': 1, '三': 2, '四': 3, '五': 4, '六': 5, '日': 6}
    for x in rest:  # 例行工作（每週一／每週五）排在下一個該星期幾；「（12/18 首次）」視同期限
        m = re.search(r'每週([一二三四五六日])', x['text']); f = re.search(r'（(\d{1,2})/(\d{1,2}) 首次）', x['text'])
        if m:
            k = (WKD[m.group(1)] - t0.weekday()) % 7
            x['_d'] = (t0 + dt.timedelta(days=k)).isoformat()
        elif f and not due(x['text']):
            x['_d'] = f'{NOW.year}-{int(f.group(1)):02d}-{int(f.group(2)):02d}'
    _m = {id(x['text']): x.get('_d') for x in rest}
    dd_ = lambda t: _m.get(id(t)) or due(t)
    od = [x for x in rest if dd_(x['text']) and dd_(x['text']) < TODAY]
    fx = sorted([x for x in rest if dd_(x['text']) and dd_(x['text']) >= TODAY], key=lambda x: dd_(x['text']))
    nd = [x for x in rest if not dd_(x['text'])]
    for x in od: out[id(x)] = {'plan': slot(t0), 'moved': dd_(x['text'])}
    for x in fx:
        dd = dt.date.fromisoformat(dd_(x['text'])); out[id(x)] = {'plan': slot(dd, dd), 'moved': None}
    for x in nd: out[id(x)] = {'plan': slot(t0), 'moved': None}
    for x in hold: out[id(x)] = {'plan': None, 'moved': None, 'hold': (HOLD.search(x['text']).group(0).rstrip('；'))}
    return out


def backlog():
    try: L = open('docs/BACKLOG.md', encoding='utf-8').read().splitlines()
    except Exception: return []
    sec, items = '', []
    for ln in L:
        if ln.startswith('## '): sec = ln[3:].strip(); continue
        m = re.match(r'^- \[( |x)\] (.+)$', ln.strip())
        if not m: continue
        default = '資料工程師' if '每日' in sec else '全端工程師' if '每週' in sec else '研究主管／團隊總控'
        items.append({'done': m.group(1) == 'x', 'text': m.group(2), 'sec': sec, 'role': role_of(m.group(2), default)})
    return items


def commits_today():
    try:
        out = subprocess.run(['git', 'log', '--since', f'{TODAY}T00:00:00+08:00', '--format=%ad\t%s', '--date=iso-strict'], capture_output=True, text=True, timeout=30).stdout
        return [l.split('\t', 1) for l in out.splitlines() if '\t' in l]
    except Exception: return []


def daily_log(ML, days=14):
    """每日進度紀錄（產品負責人 12/12）：近 14 天每天完成了什麼——關閉的需求、主控完成紀錄、當日排程完成項、上線的程式修改（排除資料機器人）。"""
    since = (NOW.date() - dt.timedelta(days=days - 1)).isoformat(); D = {}
    add = lambda d, t, k, tm='': D.setdefault(d, []).append({'t': t, 'k': k, 'tm': tm})
    seen = set()
    cl = gh(f'repos/{REPO}/issues?state=closed&since={since}T00:00:00Z&per_page=100&sort=updated') or []
    for x in cl:
        if 'pull_request' in x or not x.get('closed_at'): continue
        c = dt.datetime.fromisoformat(x['closed_at'].replace('Z', '+00:00')).astimezone(dt.timezone(dt.timedelta(hours=8)))
        if c.date().isoformat() < since: continue
        add(c.date().isoformat(), f"#{x['number']} {x['title']}", '需求', c.strftime('%H:%M')); seen.add(f"#{x['number']}")
    for r in ML.get('runs', []):
        a = r.get('at') or ''
        if a[:10] < since: continue
        t = (f"#{r['issue']} " if r.get('issue') else '') + (r.get('summary') or '')
        if r.get('issue') and f"#{r['issue']}" in seen: continue
        add(a[:10], t, '主控' if r.get('ok') is not False else '未通過', a[11:16])
    for x in ML.get('plan', []):
        if x.get('done') and (x.get('date') or '') >= since and not x.get('issue'): add(x['date'], x.get('t', ''), '排程')
    try:
        out = subprocess.run(['git', 'log', f'--since={since}T00:00:00+08:00', '--format=%ad\t%an\t%s', '--date=iso-strict'], capture_output=True, text=True, timeout=30).stdout
        for l in out.splitlines():
            a, au, sj = (l.split('\t', 2) + ['', ''])[:3]
            if 'bot' in au.lower() or re.match(r'^(data|ops|news|health|twvix|mabreadth|chips|margin|bfi82u|breadth|retail|r6|fetch)\b', sj, re.I) or sj.startswith('主控：'): continue
            add(a[:10], sj.split('\n')[0][:120], '上線', a[11:16])
    except Exception: pass
    from collections import Counter
    return [{'d': d, 'n': len(v), 'ks': dict(Counter(z['k'] for z in v)), 'items': sorted(v, key=lambda z: z['tm'], reverse=True)[:40]} for d, v in sorted(D.items(), reverse=True)]


def gh(path):
    try:
        out = subprocess.run(['gh', 'api', path], capture_output=True, text=True, timeout=60)
        return json.loads(out.stdout) if out.returncode == 0 else None
    except Exception: return None


def tpe(s):
    try: return dt.datetime.fromisoformat(s.replace('Z', '+00:00')).astimezone(TZ).strftime('%m/%d %H:%M')
    except Exception: return None


def week_block(items, ML):
    """本週（週一～週日，台北時間）進度：主控每日排程 plan＋BACKLOG 期限在本週的項目＋主控紀錄 runs。"""
    d0 = NOW.date() - dt.timedelta(days=NOW.weekday()); days = [(d0 + dt.timedelta(days=i)).isoformat() for i in range(7)]
    inw = lambda d: bool(d) and days[0] <= d[:10] <= days[-1]
    plan = [x for x in ML.get('plan', []) if inw(x.get('date'))]; runs = [x for x in ML.get('runs', []) if inw(x.get('at'))]
    key = lambda r: r.split('／')[0]
    R = []
    for r in ROLES:
        pl = [x for x in plan if key(r) in (x.get('role') or '')]
        bl = [x for x in items if x['role'] == r and inw(due(x['text']))]
        rn = [] if pl else [x for x in runs if key(r) in (x.get('role') or '')]
        tot = len(pl) + len(bl) + len(rn); dn = sum(1 for x in pl if x.get('done')) + sum(1 for x in bl if x['done']) + sum(1 for x in rn if x.get('ok') is not False)
        R.append({'role': r, 'tier': TIER.get(r, 4), 'done': dn, 'total': tot,
                  'today': [{'t': x.get('t'), 'done': bool(x.get('done')), 'due': x.get('due') or x.get('date'), 'why': x.get('why')} for x in pl if x.get('date') == TODAY]})
    D = [{'d': d, 'done': sum(1 for x in runs if x['at'][:10] == d and x.get('ok') is not False) + sum(1 for x in plan if x.get('date') == d and x.get('done')),
          'plan': sum(1 for x in plan if x.get('date') == d)} for d in days]
    return {'from': days[0], 'to': days[-1], 'days': D, 'roles': R, 'done': sum(x['done'] for x in R), 'total': sum(x['total'] for x in R)}


def main():
    items = backlog(); cms = commits_today(); P = []
    for r in ROLES:
        mine = [x for x in items if x['role'] == r]; todo = [x for x in mine if not x['done']]
        key = {'研究助理／內容編輯': '內容編輯', '研究主管／團隊總控': '團隊總控', '日報編輯': '日報'}.get(r, r)
        acts = [s for _, s in cms if key in s]
        done_today = [x for x in mine if x['done'] and TODAY in x['text']]
        state = '工作中' if acts or done_today else '排隊中' if todo else '閒置'
        S = schedule(todo)
        P.append({'role': r, 'tier': TIER.get(r, 4), 'state': state, 'todo': len(todo), 'done': len(mine) - len(todo), 'next': todo[0]['text'] if todo else None,
                  'today': (acts + [x['text'] for x in done_today])[:3],
                  'list': sorted([{'t': clean(re.sub(r'^(' + '|'.join(re.escape(z) for z in [r, r.split('／')[0], r.split('／')[-1]]) + r')[：:]\s*', '', re.sub(r'（負責：[^）]+）', '', x['text']).strip()), x['sec']), 'sec': x['sec'].split('（')[0].strip(), 'due': due(x['text']), 'why': why(x['text']), **S[id(x)]} for x in todo], key=lambda y: y.get('plan') or '9999')[:15],
                  'recent': [x['text'] for x in mine if x['done']][-3:][::-1]})
    J = []
    for wf, name, sched in JOBS:
        d = gh(f'repos/{REPO}/actions/workflows/{wf}/runs?per_page=1')
        r = (d or {}).get('workflow_runs') or [{}]
        r = r[0] if r else {}
        J.append({'wf': wf, 'name': name, 'schedule': sched, 'last': tpe(r.get('updated_at') or ''), 'status': r.get('status'), 'result': r.get('conclusion')})
    def j(p):
        try: return json.load(open(p, encoding='utf-8'))
        except Exception: return {}
    m = j('data/market.json'); bf = j('data/bfi82u_hist.json'); mg = j('data/margin_hist.json')
    DATA = [
        {'name': '加權指數收盤', 'date': (m.get('taiex') or [[None]])[-1][0], 'updated': (m.get('generated_at') or '')[:16].replace('T', ' ')},
        {'name': '新聞', 'date': None, 'updated': (j('data/news.json').get('generated_at') or '')[:16].replace('T', ' ')},
        {'name': '散戶資金流向（官方月資料）', 'date': ((j('data/retail_money.json').get('series') or {}).get('settle') or {}).get('obs', [[None]])[-1][0], 'updated': (j('data/retail_money.json').get('generated_at') or '')[:16].replace('T', ' ')},
        {'name': '盤勢體檢歷史驗證', 'date': j('data/health.json').get('as_of'), 'updated': (j('data/health.json').get('generated_at') or '')[:16].replace('T', ' ')},
        {'name': '外資買賣超歷史（回補）', 'date': (bf.get('range') or [None, None])[1], 'updated': f"{bf.get('n', 0)} 個交易日，自 {(bf.get('range') or ['—'])[0]}"},
        {'name': '融資餘額歷史（回補）', 'date': (mg.get('range') or [None, None])[1], 'updated': f"{mg.get('n', 0)} 個交易日，自 {(mg.get('range') or ['—'])[0]}"},
    ]
    # ---- 主控佇列：GitHub Issues（queue／in-progress／needs-decision）＋主控紀錄 ----
    def iss(q):
        d = gh(f'repos/{REPO}/issues?{q}&per_page=50') or []
        return [{'n': x['number'], 't': x['title'], 'labels': [l['name'] for l in x.get('labels', [])], 'created': tpe(x['created_at']), 'closed': tpe(x.get('closed_at') or ''),
                 'url': x['html_url']} for x in d if 'pull_request' not in x]
    opn = iss('state=open'); cls = iss('state=closed&labels=queue&sort=updated')
    pri = lambda x: (0 if 'in-progress' in x['labels'] else 1 if 'P1' in x['labels'] else 2, x['n'])
    Q = {'doing': [x for x in opn if 'in-progress' in x['labels']], 'queue': sorted([x for x in opn if 'queue' in x['labels'] and 'in-progress' not in x['labels'] and 'needs-decision' not in x['labels']], key=pri),
         'decide': [x for x in opn if 'needs-decision' in x['labels']], 'done': cls[:10]}
    try: ML = json.load(open('data/master_log.json', encoding='utf-8'))
    except Exception: ML = {'runs': []}
    import glob
    dec = [{'n': None, 't': os.path.basename(f)[:-3], 'labels': ['needs-decision'], 'created': '', 'url': f'https://github.com/{REPO}/blob/main/{f}'} for f in sorted(glob.glob('docs/decisions/*.md'))]
    Q['decide'] = Q['decide'] + [d for d in dec if not any(f"issue-{x['n']}" == d['t'] for x in Q['decide'])]
    cur = ML.get('current')
    if cur: Q['doing'] = [{'n': cur.get('issue'), 't': f"{cur.get('title', '')}（{cur.get('role', '')}）", 'labels': ['in-progress'], 'created': cur.get('since', ''), 'url': f"https://github.com/{REPO}/issues/{cur.get('issue')}" if cur.get('issue') else f'https://github.com/{REPO}/blob/main/docs/BACKLOG.md'}] + Q['doing']
    # 產品負責人提出的所有需求與狀態（不含 PR）
    allq = iss('state=all&sort=created&direction=desc')
    cur_n = (cur or {}).get('issue')
    def stat(x):
        if x['closed']: return '已修改'
        if x['n'] == cur_n or 'in-progress' in x['labels']: return '修改中'
        if 'needs-decision' in x['labels']: return '等你拍板'
        return '待修改'
    REQ = [dict(x, status=stat(x)) for x in allq]
    o_master = {'daily': daily_log(ML), 'requests': REQ, 'queue': Q, 'runs': ML.get('runs', [])[-15:], 'new_issue': f'https://github.com/{REPO}/issues/new?labels=queue'}
    WK = week_block(items, ML)
    for d in WK['days']:
        if d['d'] > TODAY: d['sched'] = sum(1 for p in P for x in p['list'] if x.get('plan') == d['d'])
    o = {'tiers': REG['tiers'], 'master': o_master, 'week': WK, 'generated_at': NOW.isoformat(timespec='minutes'), 'today': TODAY, 'partners': P, 'jobs': J, 'data': DATA, 'tasks': TASKS,
         'commits_today': [[tpe(a) or a, s[:120]] for a, s in cms[:30]]}
    json.dump(o, open('data/ops.json', 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    for p in P: print(p['role'], p['state'], p['todo'], p['next'])


if __name__ == '__main__':
    main()
