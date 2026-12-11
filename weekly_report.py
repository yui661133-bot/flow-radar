"""各角色週報 PDF（產品負責人 12/12：週六、週日休市時產出當週週報，依角色身分各一份）。

用法：python3 weekly_report.py [--week 2026-12-07]   （預設：本週，週一～週日，台北時間）
輸出：docs/weekly/<YYYY>-W<ww>/<角色>.pdf 與 README.md（目錄）
內容只取自 repo 內紀錄：data/master_log.json（主控紀錄、每日排程）、docs/BACKLOG.md、本週 git 提交、
docs/RESEARCH_DIRECTION.md（研究題目）、docs/weekly/<週>/notes/<角色>.md（角色本人寫的本週結論，選填）。
沒有紀錄的欄位寫「本週沒有紀錄」，不補估計內容。
"""
import datetime as dt, html, json, os, re, subprocess, sys
from playwright.sync_api import sync_playwright

TZ = dt.timezone(dt.timedelta(hours=8))
NOW = dt.datetime.now(TZ)
REG = json.load(open('docs/team/roles.json', encoding='utf-8'))
ROLES = [r['name'] for r in REG['roles']]
ALIASES = {r['name']: [r['name'], r['name'].split('／')[0], r['name'].split('／')[-1]] + r.get('aliases', []) for r in REG['roles']}
TIER = {r['name']: r['tier'] for r in REG['roles']}
DUTY = {r['name']: r.get('duty', '') for r in REG['roles']}
TCOL = {int(k): v['color'] for k, v in REG['tiers'].items()}
TNAME = {int(k): v['name'] for k, v in REG['tiers'].items()}

if '--week' in sys.argv:
    d0 = dt.date.fromisoformat(sys.argv[sys.argv.index('--week') + 1])
else:
    d0 = NOW.date()
d0 = d0 - dt.timedelta(days=d0.weekday())
DAYS = [(d0 + dt.timedelta(days=i)).isoformat() for i in range(7)]
ISO = d0.isocalendar()
WK = f'{ISO[0]}-W{ISO[1]:02d}'
OUT = f'docs/weekly/{WK}'
inw = lambda d: bool(d) and DAYS[0] <= d[:10] <= DAYS[-1]
md = lambda d: f'{int(d[5:7])}/{int(d[8:10])}' if d else '—'
E = lambda s: html.escape(str(s or ''))


def mine(text, r):
    m = re.search(r'（負責：([^）]+)）', text or '')
    if m: return any(a in m.group(1) for a in ALIASES[r])
    return any(a and a in (text or '') for a in ALIASES[r][:3])


def due(t):
    m = re.findall(r'（(\d{1,2})/(\d{1,2})）', t)
    if not m: return None
    mo, d = int(m[-1][0]), int(m[-1][1]); y = d0.year + (1 if mo < d0.month - 3 else 0)
    return f'{y}-{mo:02d}-{d:02d}'


def backlog():
    sec, out = '', []
    for ln in open('docs/BACKLOG.md', encoding='utf-8').read().splitlines():
        if ln.startswith('## '): sec = ln[3:].strip(); continue
        m = re.match(r'^- \[( |x)\] (.+)$', ln.strip())
        if m: out.append({'done': m.group(1) == 'x', 'text': m.group(2), 'sec': sec})
    return out


def commits():
    a = subprocess.run(['git', 'log', f'--since={DAYS[0]}T00:00:00+08:00', f'--until={DAYS[-1]}T23:59:59+08:00', '--format=%aI|%s'],
                       capture_output=True, text=True).stdout.splitlines()
    skip = re.compile(r'^(ops|margin|bfi82u|revenue|news|data|chore|fetch|auto)\b|自動更新|^Merge', re.I)
    return [(x.split('|', 1)[0], x.split('|', 1)[1]) for x in a if '|' in x and not skip.search(x.split('|', 1)[1])]


def topics():
    T = []
    for ln in open('docs/RESEARCH_DIRECTION.md', encoding='utf-8').read().splitlines():
        m = re.match(r'^\| (R\d) \| \*\*(.+?)\*\*[^|]*\| ([^|]+)\| ([^|]+)\| ([^|]+)\| ([^|]+)\|', ln)
        if m: T.append({'id': m.group(1), 'name': m.group(2), 'q': m.group(3).strip(), 'own': m.group(4).strip(), 'help': m.group(5).strip(), 'deliver': m.group(6).strip().replace('**', '')})
    return T


def clean(t):
    t = re.sub(r'（負責：[^）]+）', '', t); t = re.sub(r'\s*→\s*[^（—]*', ' ', t)
    return re.sub(r'\s+', ' ', t).strip()


CSS = """
@page{size:A4;margin:16mm 15mm 16mm}
*{box-sizing:border-box}body{font-family:'Noto Sans CJK TC','Noto Sans TC',sans-serif;color:#2a2640;font-size:10.5pt;line-height:1.65;margin:0}
.hd{border-radius:10px;padding:14px 18px;background:linear-gradient(135deg,#2b2350,#4a3a7a);color:#f6f2ff}
.hd .k{color:#f3d38c;font-size:9pt;letter-spacing:.08em}.hd h1{margin:2px 0 4px;font-size:18pt}.hd p{margin:0;color:#d9d2f2;font-size:9.5pt}
.tag{display:inline-block;padding:1px 9px;border-radius:999px;font-size:8.5pt;font-weight:700;color:#2a2640;background:var(--c)}
h2{font-size:12.5pt;margin:16px 0 6px;padding-left:8px;border-left:4px solid var(--c)}
.kp{display:flex;gap:10px;margin-top:12px}.kp div{flex:1;border:1px solid #e2ddf0;border-radius:8px;padding:8px 10px}.kp b{font-size:16pt;display:block}.kp small{color:#6d6787}
.bar{width:100%;height:8px;border-radius:4px;background:#ece8f6;overflow:hidden;margin-top:4px}.bar i{display:block;height:100%;background:var(--c)}
.days{display:flex;gap:6px;align-items:flex-end;height:60px;margin-top:6px}.days div{flex:1;text-align:center;font-size:8.5pt;color:#6d6787}.days i{display:block;margin:0 auto 2px;width:70%;background:var(--c);border-radius:3px 3px 0 0;min-height:2px}
table{width:100%;border-collapse:collapse;font-size:9.5pt}th,td{text-align:left;padding:5px 6px;border-bottom:1px solid #ece8f6;vertical-align:top}th{color:#6d6787;font-weight:500;font-size:8.5pt}
td.d{white-space:nowrap;color:#8a5a00;font-weight:700;width:48px}.why{color:#3d63a8;font-size:8.5pt}
.ok{color:#1d7a55;font-weight:700}.ng{color:#b23a5a;font-weight:700}
.none{color:#8a84a3;padding:4px 0}.note{border:1px solid #e2ddf0;border-radius:8px;padding:8px 12px;background:#faf8ff}
.ft{margin-top:18px;font-size:8pt;color:#8a84a3;border-top:1px solid #ece8f6;padding-top:6px}
"""


def role_html(r, ctx):
    c = TCOL.get(TIER.get(r, 4), '#c8c1e0'); B, ML, CM, TP = ctx['B'], ctx['ML'], ctx['C'], ctx['T']
    plan = [x for x in ML.get('plan', []) if inw(x.get('date')) and any(a in (x.get('role') or '') for a in ALIASES[r][:3])]
    runs = [x for x in ML.get('runs', []) if inw(x.get('at')) and any(a in (x.get('role') or '') for a in ALIASES[r][:3])]
    bl = [x for x in B if mine(x['text'], r)]
    bl_w = [x for x in bl if inw(due(x['text']))]
    cms = [x for x in CM if not x[1].startswith('主控：') and any(a in x[1] for a in ALIASES[r][:3])]
    tot = len(plan) + len(bl_w) + (0 if plan else len(runs)); dn = sum(1 for x in plan if x.get('done')) + sum(1 for x in bl_w if x['done']) + (0 if plan else sum(1 for x in runs if x.get('ok') is not False))
    pc = round(dn / tot * 100) if tot else 0
    per = {d: 0 for d in DAYS}
    for x in runs:
        if x.get('ok') is not False: per[x['at'][:10]] += 1
    for x in plan:
        if x.get('done') and x.get('date') in per: per[x['date']] += 1
    mx = max([1] + list(per.values()))
    done_rows = [(x['at'][:10], (f"#{x['issue']} " if x.get('issue') else '') + (x.get('summary') or ''), x.get('result') or '', x.get('ok') is not False) for x in runs]
    seen = ' '.join(s for _, s, _, _ in done_rows)
    done_rows += [(a[:10], s, '', True) for a, s in cms if s[:40] not in seen]
    done_rows += [(due(x['text']), clean(x['text']), '', True) for x in bl_w if x['done']]
    done_rows.sort(key=lambda z: z[0] or '')
    todo = sorted([x for x in bl if not x['done']], key=lambda x: due(x['text']) or '9999')[:10]
    myT = [t for t in TP if any(a in t['own'] for a in ALIASES[r][:3]) or any(a in t['help'] for a in ALIASES[r][:3])]
    note_p = f"{OUT}/notes/{r.replace('／', '-').replace('/', '-')}.md"
    note = open(note_p, encoding='utf-8').read().strip() if os.path.exists(note_p) else None
    h = [f'<style>{CSS}</style><body style="--c:{c}">',
         f'<div class="hd"><div class="k">資金星盤・角色週報　{WK}（{md(DAYS[0])}–{md(DAYS[-1])}）</div><h1>{E(r)}</h1>'
         f'<p><span class="tag" style="--c:{c}">第 {TIER.get(r, 4)} 層・{E(TNAME.get(TIER.get(r, 4), ""))}</span>　職責：{E(DUTY.get(r))}</p></div>',
         f'<div class="kp"><div><small>本週完成／排定</small><b>{dn}／{tot}</b><div class="bar"><i style="width:{pc}%"></i></div></div>'
         f'<div><small>主控完成紀錄</small><b>{len(runs)}</b><small>件</small></div><div><small>待辦（未完成）</small><b>{sum(1 for x in bl if not x["done"])}</b><small>件</small></div></div>',
         '<div class="days">' + ''.join(f'<div><i style="height:{round(per[d] / mx * 40)}px"></i>{"一二三四五六日"[i]} {per[d] or ""}</div>' for i, d in enumerate(DAYS)) + '</div>']
    h.append('<h2>本週結論（角色本人撰寫）</h2>' + (f'<div class="note">{"".join(f"<p>{E(p)}</p>" for p in note.split(chr(10)) if p.strip())}</div>' if note else '<div class="none">本週沒有撰寫結論（主控週末會補上 notes/）。</div>'))
    h.append('<h2>本週完成</h2>' + ('<table><tr><th>日期</th><th>內容</th><th>驗收</th></tr>' + ''.join(
        f'<tr><td class="d">{md(d)}</td><td>{E(s)}</td><td class="{"ok" if ok else "ng"}">{E(res)[:60] or ("完成" if ok else "未通過")}</td></tr>' for d, s, res, ok in done_rows) + '</table>' if done_rows else '<div class="none">本週沒有紀錄。</div>'))
    if myT:
        h.append('<h2>負責／協助的研究題目</h2><table><tr><th style="width:52%">題目</th><th style="width:44px">角色</th><th>交付</th></tr>' + ''.join(
            f'<tr><td><b>{t["id"]}</b> {E(t["name"])}<br><span class="why">{E(t["q"])}</span></td><td style="white-space:nowrap">{"主責" if any(a in t["own"] for a in ALIASES[r][:3]) else "協助"}</td><td>{E(t["deliver"])}</td></tr>' for t in myT) + '</table>')
    h.append('<h2>下週與之後的工作</h2>' + ('<table><tr><th>期限</th><th>工作</th></tr>' + ''.join(
        f'<tr><td class="d">{md(due(x["text"]))}</td><td>{E(clean(x["text"]))}{"<br><span class=why>期限原因：" + E(m.group(1)) + "</span>" if (m := re.search(r"（期限原因：([^）]+)）", x["text"])) else ""}</td></tr>' for x in todo) + '</table>' if todo else '<div class="none">沒有待辦，主控會排新工作。</div>'))
    h.append(f'<div class="ft">產出時間 {NOW.strftime("%Y-%m-%d %H:%M")}（台北）｜來源：data/master_log.json、docs/BACKLOG.md、本週 git 提交、docs/RESEARCH_DIRECTION.md。只整理紀錄，不是買賣建議。</div></body>')
    return ''.join(h), dn, tot


def main():
    ML = {}
    try: ML = json.load(open('data/master_log.json', encoding='utf-8'))
    except Exception: pass
    ctx = {'B': backlog(), 'ML': ML, 'C': commits(), 'T': topics()}
    os.makedirs(OUT, exist_ok=True); rows = []
    with sync_playwright() as p:
        b = p.chromium.launch(); pg = b.new_page()
        for r in sorted(ROLES, key=lambda x: TIER.get(x, 4)):
            ht, dn, tot = role_html(r, ctx); fn = r.replace('／', '-').replace('/', '-') + '.pdf'
            pg.set_content(ht, wait_until='load'); pg.pdf(path=f'{OUT}/{fn}', format='A4', print_background=True)
            rows.append((r, fn, dn, tot)); print(r, f'{dn}/{tot}')
        b.close()
    open(f'{OUT}/README.md', 'w', encoding='utf-8').write(
        f'# 角色週報 {WK}（{DAYS[0]} ～ {DAYS[-1]}）\n\n產出時間：{NOW.strftime("%Y-%m-%d %H:%M")}（台北）\n\n| 角色 | 本週完成／排定 | 檔案 |\n|---|---|---|\n'
        + ''.join(f'| {r} | {dn}／{tot} | [{fn}]({fn.replace(" ", "%20")}) |\n' for r, fn, dn, tot in rows))


if __name__ == '__main__':
    main()
