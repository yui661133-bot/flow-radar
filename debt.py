"""各國債務風險
更新方式：IMF 會擋 GitHub Actions，改為手動，每年 4 月、10 月 WEO 發布後：
  curl -o /tmp/imf/<指標>.json https://www.imf.org/external/datamapper/api/v1/<指標>（三個指標）
  python3 debt.py --src /tmp/imf
（首頁地球「債務風險」模式）

來源：IMF DataMapper API（國際貨幣基金，免費公開，A 級；WEO 當年度以後為 IMF 估計／預測）
  GGXWDG_NGDP  政府總債務 ÷ GDP（%）
  GGXCNL_NGDP  政府財政收支 ÷ GDP（%，負值＝赤字）
  PVD_LS       民間債務（企業＋家庭貸款與債券）÷ GDP（%，全球債務資料庫，通常晚 1～2 年）
風險分數（0～100，越高越危險，研究假設）：
  政府債務 50%（40% → 0 分、160% → 100 分）＋財政赤字 20%（0 → 0、赤字 8% → 100）＋民間債務 30%（80% → 0、250% → 100）
  缺民間債務時，只用前兩項按比例計算，並標示。
"""
import json, ssl, sys, time, urllib.request, datetime as dt
SRC = sys.argv[sys.argv.index('--src') + 1] if '--src' in sys.argv else None

OUT = 'data/debt.json'
# 地球上加標籤的國家：名稱 → (ISO3, 緯度, 經度, 標籤位置)；其餘國家只上色
R = {'美國': ('USA', 40.7, -74, 't'), '加拿大': ('CAN', 43.65, -79.4, 'l'), '巴西': ('BRA', -23.5, -46.6, 'b'), '英國': ('GBR', 51.5, -.1, 'l'),
     '德國': ('DEU', 52.5, 13.4, 't'), '法國': ('FRA', 48.85, 2.35, 'b'), '瑞士': ('CHE', 46.9, 7.4, 'r'), '俄羅斯': ('RUS', 55.75, 37.6, 't'),
     '土耳其': ('TUR', 39.9, 32.9, 'b'), '伊朗': ('IRN', 35.7, 51.4, 'b'), '印度': ('IND', 19, 72.8, 'b'), '尼泊爾': ('NPL', 27.7, 85.3, 't'),
     '中國': ('CHN', 39.9, 116.4, 'l'), '韓國': ('KOR', 37.5, 127, 't'), '日本': ('JPN', 35.7, 139.7, 'r'), '台灣': ('TWN', 25.03, 121.56, 'r'),
     '香港': ('HKG', 22.3, 114.2, 'l'), '菲律賓': ('PHL', 14.6, 121, 'r'), '越南': ('VNM', 10.8, 106.7, 'l'), '新加坡': ('SGP', 1.3, 103.8, 'r'),
     '印尼': ('IDN', -6.2, 106.8, 'b'), '澳洲': ('AUS', -33.9, 151.2, 'b'), '紐西蘭': ('NZL', -41.3, 174.8, 'r')}
IND = {'gov': 'GGXWDG_NGDP', 'bal': 'GGXCNL_NGDP', 'pvt': 'PVD_LS'}


def get(ind):
    if SRC:  # 本機已下載的 IMF 原始 JSON（GitHub Actions 連 IMF 會被擋，改為手動更新）
        return json.load(open(f'{SRC}/{ind}.json'))['values'].get(ind, {})
    url = f'https://www.imf.org/external/datamapper/api/v1/{ind}'
    for i in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'}), timeout=60, context=ssl.create_default_context()) as r:
                return json.loads(r.read())['values'].get(ind, {})
        except Exception as e:
            last = e; time.sleep(4 + 4 * i)
    raise last


def lin(v, lo, hi):
    return None if v is None else max(0.0, min(100.0, (v - lo) / (hi - lo) * 100))


def main():
    now = dt.datetime.now(dt.timezone(dt.timedelta(hours=8))); target = now.year - 1; st = []; V = {}
    for k, ind in IND.items():
        try: V[k] = get(ind); st.append(f'{ind}：{len(V[k])} 個地區')
        except Exception as e: V[k] = {}; st.append(f'{ind} 失敗：{e}')
    if not any(V.values()):
        print('\n'.join(st)); raise SystemExit('IMF 全部失敗：保留舊檔，不寫入空值')
    geo = set(json.load(open('data/geo.json'))['c'])  # 只輸出地圖上有形狀的國家（排除 IMF 的區域加總）
    out = {}
    for code in sorted(geo):
        row = {}
        for k in IND:
            ser = V[k].get(code) or {}
            ys = sorted(int(y) for y, v in ser.items() if v is not None and int(y) <= target)
            if ys:
                y = ys[-1]; row[k] = round(float(ser[str(y)]), 1); row[k + '_y'] = y
                if k == 'gov':
                    p5 = [int(x) for x in ser if ser[x] is not None and int(x) <= target - 5]
                    if p5: row['gov_5y'] = round(float(ser[str(max(p5))]), 1)
        if row.get('gov') is None: continue
        parts = [(lin(row.get('gov'), 40, 160), .5), (lin(-row['bal'], 0, 8) if row.get('bal') is not None else None, .2), (lin(row.get('pvt'), 80, 250), .3)]
        ok = [(sc, w) for sc, w in parts if sc is not None]
        row['score'] = round(sum(sc * w for sc, w in ok) / sum(w for _, w in ok))
        if row.get('pvt') is None: row['partial'] = True
        out[code] = row
    labels = {n: {'code': c, 'lat': la, 'lon': lo, 'a': an} for n, (c, la, lo, an) in R.items()}
    json.dump({'generated_at': now.isoformat(timespec='minutes'), 'grade': 'A', 'source': 'IMF DataMapper（WEO 政府債務、財政收支；Global Debt Database 民間債務）',
               'url': 'https://www.imf.org/external/datamapper/', 'method': '政府債務 50%（40%→0、160%→100）＋財政赤字 20%（0→0、8%→100）＋民間債務 30%（80%→0、250%→100）',
               'note': f'取 {target} 年以前最新一年；IMF 當年度數字可能為估計值', 'status': st, 'countries': out, 'labels': labels},
              open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print('\n'.join(st))
    print(len(out), '國有分數')
    for n, l in labels.items(): print(n, out.get(l['code']))


if __name__ == '__main__':
    main()
