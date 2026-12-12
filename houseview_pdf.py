"""星盤觀點一頁 PDF（研究主管，BACKLOG 12/13）：沿用 daily_pdf.py 版型。
用法：python3 houseview_pdf.py → docs/houseview/<週>.pdf 與 docs/houseview/latest.pdf
內容只讀 data/houseview.json（研究主管每週更新）與 data/risk.json（本站風險分數），不另加數字；缺的寫「資料不足」。"""
import json, os, shutil
from playwright.sync_api import sync_playwright
from daily_pdf import CSS, E, J, NOW, md, risk_block

OUT = 'docs/houseview'
HV = J('houseview.json'); RK = J('risk.json')

EXTRA = """.st{display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin-top:6px}.sc{border:1px solid #e6e2f2;border-radius:6px;padding:8px 10px}
.sc h3{margin:0;font-size:9.5pt;color:#1c2a6e}.sc b{display:inline-block;margin:4px 0;padding:1px 8px;border-radius:99px;font-size:9pt}
.el b{background:#fde4ea;color:#c8324d}.md b{background:#ece8fb;color:#6b55c9}.lo b{background:#e3eefc;color:#2f6fd6}.sc p{margin:2px 0 0;font-size:8.8pt}
ul.c{margin:4px 0;padding-left:18px}ul.c li{margin:2px 0}.tg{border:1px solid #e6e2f2;border-radius:6px;padding:6px 10px}.tg h3{margin:0 0 2px;font-size:9.5pt;color:#1c2a6e}"""


def build():
    if not HV:
        body = '<p class="na">資料不足：data/houseview.json 尚未產生</p>'
    else:
        st = ''.join(f'<div class="sc {E(s.get("c"))}"><h3>{E(s["h"])}</h3><b>{E(s["view"])}</b><p>{E(s["t"])}</p></div>' for s in HV.get('stance', []))
        ch = ''.join(f'<li>{E(x)}</li>' for x in HV.get('changes', [])) or '<li class="na">資料不足</li>'
        tg = ''.join(f'<div class="tg"><h3>{E(t["t"])}</h3><ul class="c">{"".join(f"<li>{E(i)}</li>" for i in t["items"])}</ul></div>' for t in HV.get('triggers', []))
        cards, _ = risk_block()
        body = (f'<div class="lead">{E(HV.get("headline"))}</div>'
                f'<h2>短中長期立場</h2><div class="st">{st}</div>'
                f'<h2>本週變化</h2><ul class="c">{ch}</ul>'
                f'<h2>本站風險分數<small>0～100，越高越危險；資料日 {md(RK.get("as_of"))}</small></h2><div class="rks">{cards or "<p class=na>資料不足</p>"}</div>'
                f'<h2>什麼會讓我們改變判斷</h2><div class="g2">{tg}</div>')
    return (f'<style>{CSS}{EXTRA}</style><body><div class="hd"><div class="t"><small>FLOW RADAR・HOUSE VIEW</small><h1>星盤觀點 {E(HV.get("week", ""))}</h1></div>'
            f'<div class="m"><b>更新 {E(HV.get("as_of", "—"))}</b>{E(HV.get("by", ""))}<br>產出 {NOW.strftime("%Y-%m-%d %H:%M")}（台北）</div></div>{body}'
            f'<div class="ft">{E(HV.get("note", ""))} 每條觀點的來源與「股價是否已反映」見網站星盤觀點頁與每日研究稿（data/daily_research.json）。'
            '本報告由資金星盤研究團隊整理，只描述研究判斷與條件，不構成任何投資建議或買賣推薦。</div></body>')


def main():
    os.makedirs(OUT, exist_ok=True)
    wk = HV.get('week') or NOW.strftime('%G-W%V')
    with sync_playwright() as p:
        b = p.chromium.launch(); pg = b.new_page(); pg.set_content(build(), wait_until='load')
        pg.pdf(path=f'{OUT}/{wk}.pdf', format='A4', print_background=True)
        b.close()
    shutil.copyfile(f'{OUT}/{wk}.pdf', f'{OUT}/latest.pdf')
    json.dump({'week': wk, 'file': f'{wk}.pdf', 'generated_at': NOW.isoformat(timespec='minutes')}, open(f'{OUT}/latest.json', 'w'), ensure_ascii=False)
    print('OK', f'{OUT}/{wk}.pdf')


if __name__ == '__main__':
    main()
