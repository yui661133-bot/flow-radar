"""星盤每日市場報告 PDF（產品負責人 12/12：仿銀行／券商每日報告，整理成一份 PDF 方便閱讀）。

用法：python3 daily_pdf.py            輸出 docs/daily/pdf/<資料日>.pdf 與 docs/daily/pdf/latest.pdf（只保留最近 90 份；完整存檔在產品負責人電腦：文件\資金星盤報告）
內容只讀 repo 內已驗證或標明狀態的資料：
  data/daily_report.json（日報編輯文字）、data/world_idx.json（全球股市）、data/xasset.json（債匯商品，FRED／TWSE）、
  data/taiex_hist.json（加權指數）、data/risk.json（風險分數）、data/news.json（新聞標題）、data/r6_screen.json（選填）。
缺資料的欄位寫「資料不足」；日報文字資料日與最新交易日不同時，標明日期，不當成今天。
"""
import datetime as dt, glob, html, json, os, re
from playwright.sync_api import sync_playwright

TZ = dt.timezone(dt.timedelta(hours=8))
NOW = dt.datetime.now(TZ)
E = lambda s: html.escape(str(s if s is not None else ''))
J = lambda f: json.load(open(f'data/{f}', encoding='utf-8')) if os.path.exists(f'data/{f}') else {}
md = lambda d: f'{int(d[5:7])}/{int(d[8:10])}' if d else '—'
OUT = 'docs/daily/pdf'

TX = J('taiex_hist.json'); ROWS = TX.get('rows', []); DATE = ROWS[-1][0] if ROWS else NOW.date().isoformat()
DR = J('daily_report.json'); WI = J('world_idx.json').get('markets', {}); XA = J('xasset.json').get('daily', {})
RK = J('risk.json'); NW = J('news.json').get('items', []); RS = J('daily_research.json'); MG = J('margin_hist.json')


def sign(v, d=2, suf='%'):
    if v is None: return '<span class="na">資料不足</span>'
    c = 'up' if v > 0 else 'dn' if v < 0 else ''
    return f'<span class="{c}">{"+" if v > 0 else ""}{v:,.{d}f}{suf}</span>'


def chg(obs, k, days):
    """xasset 序列：最新值與 N 個觀測前比較；pct 用 %，bp 用基點，pt 用點。"""
    if not obs or len(obs) <= days: return None
    a, b = obs[-1][1], obs[-1 - days][1]
    if a is None or b is None: return None
    return (a - b) * 100 if k == 'bp' else (a - b) if k == 'pt' else (a / b - 1) * 100


def taiex_svg(n=60, W=560, H=120):
    r = ROWS[-n:]
    if len(r) < 10: return ''
    cl = [x[4] for x in r]; lo, hi = min(cl), max(cl); pad = (hi - lo) * .08 or 1; lo -= pad; hi += pad
    X = lambda i: 34 + i * (W - 44) / (len(r) - 1); Y = lambda v: 10 + (hi - v) / (hi - lo) * (H - 34)
    pts = ' '.join(f'{X(i):.1f},{Y(v):.1f}' for i, v in enumerate(cl))
    ma = [sum(cl[max(0, i - 19):i + 1]) / len(cl[max(0, i - 19):i + 1]) for i in range(len(cl))]
    mpts = ' '.join(f'{X(i):.1f},{Y(v):.1f}' for i, v in enumerate(ma))
    g = ''.join(f'<line x1="34" x2="{W - 10}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" stroke="#e6e2f2"/><text x="30" y="{Y(v) + 3:.1f}" text-anchor="end" font-size="8" fill="#8a84a3">{v / 1000:.0f}k</text>'
                for v in [lo + (hi - lo) * k / 4 for k in range(1, 4)])
    xl = ''.join(f'<text x="{X(i):.1f}" y="{H - 8}" text-anchor="middle" font-size="8" fill="#8a84a3">{md(r[i][0])}</text>' for i in range(0, len(r), max(1, len(r) // 5)))
    return (f'<svg viewBox="0 0 {W} {H}" width="100%">{g}{xl}<polyline points="{mpts}" fill="none" stroke="#c9a54e" stroke-width="1.2" stroke-dasharray="3 2"/>'
            f'<polyline points="{pts}" fill="none" stroke="#2f4aa8" stroke-width="1.8"/><circle cx="{X(len(r) - 1):.1f}" cy="{Y(cl[-1]):.1f}" r="2.6" fill="#2f4aa8"/></svg>'
            '<div class="lg"><i style="background:#2f4aa8"></i>加權指數收盤　<i style="background:#c9a54e"></i>20 日均線（虛線）</div>')


def world_rows():
    order = ['台灣', '美國', '小那斯達克', '日本', '韓國', '中國', '香港', '印度', '新加坡', '歐洲', '德國', '英國']
    out = []
    for k in order:
        m = WI.get(k)
        if not m: continue
        nm = m['idx'] if len(m['idx']) <= 12 else m['idx'].split('（')[0][:12]
        out.append(f'<tr><td>{E(k)}</td><td class="m">{E(nm)}</td><td class="r">{m["close"]:,.2f}</td><td class="r">{sign(m.get("pct"))}</td><td class="r d">{md(m.get("date"))}</td></tr>')
    return ''.join(out)


def xasset_rows():
    keys = ['DGS10', 'DGS2', 'DTWEXBGS', 'DEXTAUS', 'DCOILWTICO', 'CBBTCUSD', 'VIXCLS', 'BAMLH0A0HYM2']
    out = []
    for k in keys:
        s = XA.get(k)
        if not s or not s.get('obs'): continue
        o = s['obs']; kd = s['kind']; v = o[-1][1]
        su, dg = ('bp', 0) if kd == 'bp' else ('', 2) if kd == 'pt' else ('%', 2)
        val = f'{v:.2f}%' if kd == 'bp' else f'{v:,.2f}'
        out.append(f'<tr><td>{E(s["name"])}</td><td class="r">{val}</td><td class="r">{sign(chg(o, kd, 1), dg, su)}</td><td class="r">{sign(chg(o, kd, 5), dg, su)}</td><td class="r d">{md(o[-1][0])}</td></tr>')
    return ''.join(out)


def risk_block():
    sc = RK.get('score', {})
    lab = lambda v: '高' if v >= 70 else '偏高' if v >= 50 else '中性' if v >= 30 else '低'
    col = lambda v: '#c8324d' if v >= 70 else '#c97a12' if v >= 50 else '#6b55c9' if v >= 30 else '#2f6fd6'
    cards = ''.join(f'<div class="rk"><small>{n}</small><b style="color:{col(sc[h]["v"])}">{sc[h]["v"]}</b><em style="color:{col(sc[h]["v"])}">{lab(sc[h]["v"])}</em></div>'
                    for h, n in [('short', '短期（1 個月）'), ('mid', '中期（半年）已驗證'), ('long', '長期（1 年）')] if h in sc)
    parts = sorted(RK.get('parts', []), key=lambda p: -(p.get('risk') or 0))[:6]
    pr = ''.join(f'<tr><td>{E(p["name"])}</td><td class="r">{E(p.get("value"))}{E(p.get("unit") or "")}</td><td class="r">{p.get("risk")}</td><td class="r d">{md(p.get("date"))}</td><td class="m">{E(p.get("why"))}</td></tr>' for p in parts)
    return cards, pr


def news_rows(n=5):
    pick = [x for x in NW if x.get('topic') in ('總經', '台股', '產業', '政策')]
    pick.sort(key=lambda x: ({'系統': 0, '結構': 1}.get(x.get('k'), 2), x.get('time', '')[::-1]))
    pick = sorted(pick[:n], key=lambda x: x.get('time', ''), reverse=True)
    return ''.join(f'<li><b>{E(x["t"])}</b><span>{E(x.get("src"))}・{E((x.get("time") or "")[5:16].replace("T", " "))}・{E(x.get("topic"))}</span></li>' for x in pick)


REFS = ''


def research_block():
    if not RS or not RS.get('date'):
        return '<h2>研究員觀點</h2><p class="na">今日研究稿尚未產出（總經研究員、產業研究員每日 20:30 前撰寫）。</p>'
    stale = '' if RS.get('date') == DATE else f'<small style="color:#c97a12">研究稿日期 {E(RS["date"])}，非本日</small>'
    ty = lambda t: f'<span class="ty {"inf" if "推論" in t else "fact"}">{E(t)}</span>'
    src = lambda x: f'<span class="src">{E(x.get("src"))}・{md(x.get("d"))}</span>'
    PC = {'已反映': 'p-in', '部分反映': 'p-part', '尚未反映': 'p-not', '無法判斷': 'p-na'}
    pr = lambda x: (f'<span class="pr {PC.get(x["priced"], "p-na")}">股價：{E(x["priced"])}</span><span class="pb2">{E(x.get("pbasis"))}</span>') if x.get('priced') else ''
    M = RS.get('macro', {})
    col = lambda k, n: f'<div class="rc"><h3>{n}</h3>' + ''.join(f'<p>{ty(x.get("type", ""))}{E(x["t"])} {src(x)}<br>{pr(x)}</p>' for x in M.get(k, [])) + '</div>'
    h = f'<h2>總經研究員：短・中・長期觀點<small>{stale or "公開來源重點改寫，標明事實／推論與股價是否已反映"}</small></h2><div class="g3">' + col('short', '短期（1～3 個月）') + col('mid', '中期（半年～1 年）') + col('long', '長期（1～3 年）') + '</div>'
    I = RS.get('industry', {}).get('items', [])
    h += '<h2>產業研究員：產業動態與未來可能性<small>可能性為研究推論，不是買賣建議</small></h2><table class="ind"><tr><th style="width:16%">產業</th><th style="width:40%">目前狀況</th><th>未來可能性</th></tr>' + ''.join(
        f'<tr><td><b>{E(x["sector"])}</b><br>{ty(x.get("type", ""))}</td><td>{E(x["now"])}</td><td>{E(x["future"])}<br>{src(x)}<br>{pr(x)}</td></tr>' for x in I) + '</table>'
    links = [x for x in M.get('short', []) + M.get('mid', []) + M.get('long', []) + I if x.get('url')]
    seen = []
    for x in links:
        if x['url'] not in [y['url'] for y in seen]: seen.append(x)
    global REFS
    REFS = '<div class="refs">研究來源：' + '；'.join(f'{E(x["src"])} {E(x["url"])}' for x in seen) + '</div>'
    return h


def margin_line():
    k = [k for k in MG if isinstance(MG[k], list) and MG[k] and isinstance(MG[k][0], list)]
    if not k: return ''
    d, pv, v = MG[k[0]][-1]
    if v is None: return ''
    tag = '' if d == DATE else f'（非本日，最新為 {md(d)}）'
    return f'<p class="mg">上市融資餘額 <b>{v:,.1f} 億</b>，較前一日 {sign(v - pv, 1, " 億") if pv is not None else "資料不足"}（證交所，資料日 {md(d)}）{tag}</p>'


def dr_section(h):
    for s in DR.get('sections', []):
        if s.get('h') == h: return [re.sub(r'（[^（）]*\.(?:json|py)[^（）]*）', '', t) for t in s.get('items', [])]
    return []


CSS = """
@page{size:A4;margin:13mm 13mm 14mm}
*{box-sizing:border-box}body{font-family:'Noto Sans CJK TC','Noto Sans TC',sans-serif;color:#24213a;font-size:9.6pt;line-height:1.6;margin:0}
.hd{display:flex;justify-content:space-between;align-items:flex-end;padding:12px 16px;border-radius:8px;background:linear-gradient(120deg,#0d1747,#26388f 60%,#5a4aa6);color:#fff}
.hd .t small{display:block;color:#ecd496;letter-spacing:.12em;font-size:8pt}.hd h1{margin:0;font-size:17pt;font-weight:700}.hd .m{text-align:right;font-size:8.5pt;color:#dfe3ff}.hd .m b{display:block;font-size:12pt;color:#fff}
.lead{margin:10px 0 4px;padding:9px 12px;border-left:4px solid #c9a54e;background:#f7f5ee;font-size:10.2pt}
h2{font-size:11pt;margin:12px 0 5px;color:#1c2a6e;display:flex;align-items:center;gap:6px}h2::before{content:'';width:4px;height:13px;background:#2f4aa8;border-radius:2px}
h2 small{color:#8a84a3;font-weight:400;font-size:8pt;margin-left:auto}
.g2{display:grid;grid-template-columns:1fr 1fr;gap:14px}
table{width:100%;border-collapse:collapse;font-size:8.8pt}th{font-weight:500;color:#6d6787;text-align:left;border-bottom:1.5px solid #1c2a6e;padding:3px 5px}td{padding:3px 5px;border-bottom:1px solid #ebe8f3}
td.r,th.r{text-align:right;font-variant-numeric:tabular-nums}td.d{color:#8a84a3}td.m{color:#5c5776}
.up{color:#c8324d}.dn{color:#2f6fd6}.na{color:#8a84a3}
ul{margin:0;padding-left:16px}li{margin:2px 0}
.lg{font-size:7.5pt;color:#6d6787}.lg i{display:inline-block;width:10px;height:3px;margin:0 4px 2px 0;vertical-align:middle}
.rks{display:flex;gap:8px;margin-bottom:6px}.rk{flex:1;border:1px solid #e6e2f2;border-radius:6px;padding:6px 10px;display:flex;align-items:baseline;gap:8px}.rk small{color:#6d6787;flex:1}.rk b{font-size:16pt}.rk em{font-style:normal;font-weight:700}
.news{list-style:none;padding:0}.news li{padding:4px 0;border-bottom:1px solid #ebe8f3}.news li b{font-weight:500;display:block}.news li span{color:#8a84a3;font-size:8pt}
.ft{margin-top:12px;font-size:7.5pt;color:#8a84a3;border-top:1px solid #ebe8f3;padding-top:6px;line-height:1.5}
.pb{break-before:page}
.mg{margin:0 0 4px;padding:4px 8px;background:#f4f2fa;border-radius:4px;font-size:8.8pt}
.g3{display:grid;grid-template-columns:repeat(3,1fr);gap:10px}.rc{border:1px solid #e6e2f2;border-radius:6px;padding:6px 9px}.rc h3{margin:0 0 4px;font-size:9.5pt;color:#1c2a6e}.rc p{margin:0 0 5px;font-size:8.6pt;line-height:1.55}
.ty{display:inline-block;font-size:7pt;padding:0 5px;border-radius:3px;margin-right:4px;vertical-align:1px}.ty.fact{background:#e7eefc;color:#2f4aa8}.ty.inf{background:#fbefd9;color:#9a5a00}
.pr{display:inline-block;font-size:7pt;font-weight:700;padding:0 5px;border-radius:3px;margin:2px 4px 0 0}.p-in{background:#e9e7ef;color:#5c5776}.p-part{background:#fbefd9;color:#9a5a00}.p-not{background:#dcf3ea;color:#16704f}.p-na{background:#f1f0f5;color:#9a95ad}.pb2{font-size:7.4pt;color:#5c5776}
.src{color:#8a84a3;font-size:7.4pt;white-space:nowrap}.ind td{font-size:8.6pt;vertical-align:top}.refs{font-size:7pt;color:#8a84a3;margin-top:5px;word-break:break-all;line-height:1.45}
"""


def build():
    last = ROWS[-1] if ROWS else None; prev = ROWS[-2] if len(ROWS) > 1 else None
    tw = f'{last[4]:,.2f}' if last else '資料不足'; twp = (last[4] / prev[4] - 1) * 100 if last and prev else None
    dr_ok = DR.get('date') == DATE
    lead = DR.get('lead') if dr_ok else None
    cards, pr = risk_block()
    dr_note = '' if dr_ok else f'<p class="na">日報編輯本日文字尚未產出（最新為 {E(DR.get("date") or "無")}），以下文字段落沿用該日。</p>'
    blk = lambda h: (f'<ul>{"".join(f"<li>{E(t)}</li>" for t in dr_section(h))}</ul>' if dr_section(h) else '<p class="na">資料不足</p>')
    h = [f'<style>{CSS}</style><body>',
         f'<div class="hd"><div class="t"><small>FLOW RADAR・DAILY MARKET REPORT</small><h1>資金星盤 每日市場報告</h1></div>'
         f'<div class="m"><b>{DATE}</b>加權指數 {tw}　{sign(twp).replace("class=\"up\"", "style=\"color:#ffb3c8\"").replace("class=\"dn\"", "style=\"color:#a9cbff\"")}<br>產出 {NOW.strftime("%Y-%m-%d %H:%M")}（台北）</div></div>',
         f'<div class="lead">{E(lead) if lead else "本日重點：日報編輯文字尚未產出，請先看下方數據表。"}</div>',
         '<h2>加權指數近 60 個交易日<small>證交所</small></h2>' + taiex_svg(),
         '<div class="g2"><div><h2>全球股市<small>收盤漲跌</small></h2><table><tr><th>市場</th><th>指數</th><th class="r">收盤</th><th class="r">漲跌</th><th class="r">日期</th></tr>' + world_rows() + '</table></div>'
         '<div><h2>債券・匯率・商品<small>FRED／證交所</small></h2><table><tr><th>項目</th><th class="r">最新</th><th class="r">1 日</th><th class="r">1 週</th><th class="r">日期</th></tr>' + xasset_rows() + '</table></div></div>',
         '<h2>新聞焦點<small>標題與來源，詳細內容請見原文</small></h2><ul class="news">' + news_rows() + '</ul>',
         '<div class="pb"></div>',
         research_block(),
         '<div class="pb"></div>',
         dr_note,
         '<div class="g2"><div><h2>台股盤勢</h2>' + blk('今日盤勢') + '</div><div><h2>資金與籌碼</h2>' + margin_line() + blk('資金與籌碼') + '</div></div>',
         f'<h2>風險指標<small>本站風險分數（0～100，越高越危險），資料日 {md(RK.get("as_of"))}</small></h2><div class="rks">{cards}</div>'
         '<table><tr><th>風險最高的分項</th><th class="r">數值</th><th class="r">風險分</th><th class="r">日期</th><th>意義</th></tr>' + pr + '</table>',
         '<div class="g2"><div><h2>散戶與情緒</h2>' + blk('散戶與情緒') + '</div><div><h2>明日觀察</h2>' + blk('明日觀察') + '</div></div>',
         REFS,
         f'<div class="ft">研究員觀點引用公開機構與媒體資料並改寫，標明事實與推論。資料來源：證交所、期交所、FRED（美國聯準會經濟資料庫）、各國交易所收盤（Yahoo Finance 彙整，B 級）、本站計算之風險分數；新聞為各媒體標題。'
         f'各數據旁標示資料日；週末、休市與各國時差可能使日期不同。本報告由資金星盤自動整理，只描述市場數據與歷史位置，不構成任何投資建議或買賣推薦。</div></body>']
    return ''.join(h)


def main():
    os.makedirs(OUT, exist_ok=True)
    with sync_playwright() as p:
        b = p.chromium.launch(); pg = b.new_page(); pg.set_content(build(), wait_until='load')
        pg.pdf(path=f'{OUT}/{DATE}.pdf', format='A4', print_background=True,
               display_header_footer=True, header_template='<span></span>',
               footer_template=f'<div style="font-size:7px;color:#8a84a3;width:100%;text-align:center;font-family:Noto Sans CJK TC">資金星盤 每日市場報告 {DATE}　<span class="pageNumber"></span>／<span class="totalPages"></span></div>')
        b.close()
    import shutil; shutil.copyfile(f'{OUT}/{DATE}.pdf', f'{OUT}/latest.pdf')
    for f in sorted(glob.glob(f'{OUT}/20*.pdf'))[:-90]: os.remove(f)
    json.dump({'date': DATE, 'file': f'{DATE}.pdf', 'generated_at': NOW.isoformat(timespec='minutes')}, open(f'{OUT}/latest.json', 'w'), ensure_ascii=False)
    print('OK', f'{OUT}/{DATE}.pdf')


if __name__ == '__main__':
    main()
