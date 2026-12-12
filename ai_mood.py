"""AI 樂悲觀（issue #13 第 3 步，研究中）：AI 供應鏈 25 家（data/revenue.json 名單）相對全市場的價格與法人資金。
只讀既有 data/t86（證交所 T86＋MI_INDEX、櫃買三大法人＋收盤，官方 A 級），不另抓。
- 價格：AI 籃子等權日報酬 vs 全市場普通股（4 位數代號）等權日報酬，累積相對強弱（計算衍生）
- 資金：外資＋投信買賣超金額＝買賣超股數 × 當日收盤（計算衍生，億元）；自營商含避險不納入
缺值不補 0：某檔前後兩日任一收盤缺值即不計入當日報酬。輸出 data/ai_mood.json"""
import glob, json, os, datetime as dt

TZ = dt.timezone(dt.timedelta(hours=8))
NOW = dt.datetime.now(TZ)

def main():
    rv = json.load(open('data/revenue.json', encoding='utf-8'))
    ai = {r['code']: r.get('name') for r in rv['rows']}
    days = []
    for f in sorted(glob.glob('data/t86/*.json')):
        try: d = json.load(open(f, encoding='utf-8'))
        except Exception: continue
        if d.get('closed') or not (d.get('twse') or d.get('tpex')): continue
        m = {}
        for k in ('twse', 'tpex'): m.update(d.get(k) or {})
        days.append((os.path.basename(f)[:10], m))
    days = days[-60:]
    ser = []
    for i in range(1, len(days)):
        (d0, A), (d1, B) = days[i - 1], days[i]
        ra, rm = [], []
        fa = ft = 0.0; na = 0
        for c, r in B.items():
            if len(c) != 4 or not c.isdigit(): continue
            p0 = (A.get(c) or [None] * 5)[4]; p1 = r[4]
            if p0 and p1:
                x = p1 / p0 - 1
                if abs(x) < 0.5: rm.append(x); (ra.append(x) if c in ai else None)
            if p1 and r[1] is not None and r[2] is not None:
                v = (r[1] + r[2]) * p1 / 1e8
                ft += v
                if c in ai: fa += v; na += 1
        if not rm or len(ra) < 15: continue
        ser.append([d1, round(sum(ra) / len(ra) * 100, 3), round(sum(rm) / len(rm) * 100, 3), round(fa, 2), round(ft, 2), len(ra), na])
    def win(n):
        s = ser[-n:]
        if len(s) < n: return None
        ca = cm = 1.0
        for x in s: ca *= 1 + x[1] / 100; cm *= 1 + x[2] / 100
        return {'n': n, 'ai_ret': round((ca - 1) * 100, 2), 'mkt_ret': round((cm - 1) * 100, 2), 'rel': round((ca / cm - 1) * 100, 2),
                'ai_flow': round(sum(x[3] for x in s), 1), 'mkt_flow': round(sum(x[4] for x in s), 1)}
    rs, acc = [], 1.0
    for x in ser: acc *= (1 + x[1] / 100) / (1 + x[2] / 100); rs.append([x[0], round((acc - 1) * 100, 2)])
    out = {'generated_at': NOW.isoformat(timespec='seconds'), 'as_of': ser[-1][0] if ser else None, 'grade': 'C', 'stage': '研究中',
           'basket': ai, 'fields': ['date', 'ai_ret%', 'mkt_ret%', 'ai_flow_億', 'mkt_flow_億', 'n_ai_price', 'n_ai_flow'],
           'series': ser, 'rel_cum': rs, 'win': {k: win(n) for k, n in (('w5', 5), ('w20', 20), ('w_all', len(ser)))},
           'source': '證交所 T86／MI_INDEX、櫃買中心三大法人與收盤行情（data/t86）；名單 data/revenue.json（25 家）',
           'method': '計算衍生：AI 籃子與全市場普通股各自等權日報酬（單日漲跌逾 50% 視為除權或資料異常剔除）；資金＝（外資＋投信買賣超股數）× 收盤 ÷ 1 億',
           'note': f'研究中：只有 {len(ser)} 個交易日，未做歷史紀錄卡，不進任何分數；法說逐字稿 AI 用詞尚無免費官方來源，未納入',
           'status': [f't86 {len(days)} 日', f'有效 {len(ser)} 日']}
    json.dump(out, open('data/ai_mood.json', 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print(out['as_of'], len(ser), out['win'])

if __name__ == '__main__': main()
