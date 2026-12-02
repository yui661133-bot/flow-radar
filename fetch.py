"""資金流向雷達：免費官方資料擷取（每日由 GitHub Actions 執行）

輸出：
  data/snapshot.json            最新快照（網站貼入或由排程寫回）
  data/history/YYYY-MM-DD.json  每日研究快照，只新增、不覆蓋
每筆資料都帶 status（A 官方/H 資料不足）、source、url、period、fetched_at。
抓取失敗時寫 status="H" 與錯誤訊息，不補零、不沿用舊值冒充最新。
注意：本檔在 Claude 工作環境中無法連外，以下端點尚未實測，首次執行請檢查 log。
"""
import csv, io, json, os, datetime as dt, urllib.request, urllib.parse

UA = {"User-Agent": "flow-radar/1.0 (research; contact: you@example.com)"}
NOW = dt.datetime.now(dt.timezone(dt.timedelta(hours=8)))
FRED_KEY = os.environ.get("FRED_API_KEY", "")  # 免費申請：https://fred.stlouisfed.org/docs/api/api_key.html


def get(url, timeout=30):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8-sig")


def rec(key, name, value, period, source, url, unit="", prev=None, status="A", note=""):
    return {"key": key, "name": name, "value": value, "prev": prev, "unit": unit, "period": period,
            "source": source, "url": url, "fetched_at": NOW.isoformat(timespec="seconds"),
            "status": status, "note": note}


def missing(key, name, source, url, err):
    return rec(key, name, None, None, source, url, status="H", note=f"擷取失敗：{err}"[:200])


# ---------- 美國 ----------
def fred(series, name, unit="%"):
    url = ("https://api.stlouisfed.org/fred/series/observations?" + urllib.parse.urlencode(
        {"series_id": series, "api_key": FRED_KEY, "file_type": "json", "sort_order": "desc", "limit": 2}))
    if not FRED_KEY:
        return missing(series, name, "FRED", "https://fred.stlouisfed.org/series/" + series, "未設定 FRED_API_KEY")
    try:
        obs = [o for o in json.loads(get(url))["observations"] if o["value"] != "."]
        return rec(series, name, float(obs[0]["value"]), obs[0]["date"], "FRED／" + series,
                   "https://fred.stlouisfed.org/series/" + series, unit, float(obs[1]["value"]) if len(obs) > 1 else None)
    except Exception as e:
        return missing(series, name, "FRED", "https://fred.stlouisfed.org/series/" + series, e)


def treasury_curve():
    """美國公債殖利率：財政部 CSV 網址已改版（舊路徑 404），改用 FRED 轉載之財政部 H.15 序列"""
    out = []
    for key, sid, name, unit in (('UST10Y', 'DGS10', '美國 10 年期公債殖利率', '%'), ('UST2Y', 'DGS2', '美國 2 年期公債殖利率', '%'),
                                 ('T10Y2Y', 'T10Y2Y', '10Y−2Y 利差', 'pp'), ('T10Y3M', 'T10Y3M', '10Y−3M 利差', 'pp')):
        r = fred(sid, name, unit); r['key'] = key; out.append(r)
    return out


# ---------- 台灣 ----------
def twse_institutional():
    url = "https://www.twse.com.tw/rwd/zh/fund/BFI82U?response=json"
    try:
        j = json.loads(get(url))
        out = []
        for row in j.get("data", []):
            name, net = row[0], float(row[3].replace(",", "")) / 1e8
            out.append(rec("BFI82U:" + name, f"{name} 買賣超（現貨，億元）", round(net, 2), j.get("date"), "TWSE 三大法人買賣金額統計", url, "億元"))
        return out or [missing("BFI82U", "三大法人買賣超", "TWSE", url, "無資料（可能為非交易日）")]
    except Exception as e:
        return [missing("BFI82U", "三大法人買賣超", "TWSE", url, e)]


def twse_margin():
    url = "https://www.twse.com.tw/rwd/zh/marginTrading/MI_MARGN?response=json&selectType=MS"
    try:
        j = json.loads(get(url))
        t = j["tables"][0]["data"]
        row = next(r for r in t if "融資金額" in r[0])
        today, prev = float(row[5].replace(",", "")) / 1e5, float(row[4].replace(",", "")) / 1e5  # 仟元→億元
        return [rec("MARGIN_BAL", "上市融資餘額（億元）", round(today, 1), j.get("date"), "TWSE 信用交易統計", url, "億元", round(prev, 1),
                    note="融資餘額增減 ≠ 現貨買超")]
    except Exception as e:
        return [missing("MARGIN_BAL", "上市融資餘額", "TWSE", url, e)]


def tdcc_holders():
    url = "https://opendata.tdcc.com.tw/getOD.ashx?id=1-5"
    try:
        rows = list(csv.reader(io.StringIO(get(url))))
        return [rec("TDCC_1-5", "集保股權分散表（原始檔列數）", len(rows) - 1, rows[1][0] if len(rows) > 1 else None,
                    "集保結算所開放資料", url, "列", note="需再依證券代號彙總千張大戶比例")]
    except Exception as e:
        return [missing("TDCC_1-5", "集保股權分散表", "TDCC", url, e)]


# ---------- 歐元區 ----------
def eurostat_hicp():
    # Eurostat 2026 起改用 ECOICOP 2（prc_hicp_minr，coicop18=TOTAL，unit=RCH_A 年增率）；舊表 prc_hicp_manr 停在 2025-12
    url = ("https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/prc_hicp_minr"
           f"?geo=EA&coicop18=TOTAL&unit=RCH_A&sinceTimePeriod={NOW.year-1}-{NOW.month:02d}&format=JSON&lang=en")
    try:
        j = json.loads(get(url))
        idx = j["dimension"]["time"]["category"]["index"]
        val = {int(k): v for k, v in j["value"].items()}
        per = sorted(p for p in idx if idx[p] in val)  # 只取有數值的期間，依時間排序
        if not per:
            return [missing("EA_HICP", "歐元區 HICP", "Eurostat", url, "回傳無數值")]
        last, prev = per[-1], (per[-2] if len(per) > 1 else None)
        age = (NOW.year * 12 + NOW.month) - (int(last[:4]) * 12 + int(last[5:7]))
        return [rec("EA_HICP", "歐元區 HICP 年增率", val[idx[last]], last, "Eurostat prc_hicp_minr", url, "%",
                    val[idx[prev]] if prev else None, status="A" if age <= 3 else "G",
                    note="" if age <= 3 else f"最新期間落後 {age} 個月，標為過期")]
    except Exception as e:
        return [missing("EA_HICP", "歐元區 HICP", "Eurostat", url, e)]


# 固定應有資料序列與時效要求（日曆天）：coverage = 有效且符合時效的項目數 ÷ 應有項目數
EXPECTED = {
    'UST10Y': 5, 'UST2Y': 5, 'T10Y2Y': 5, 'T10Y3M': 5,
    'FEDFUNDS': 70, 'CPIAUCSL': 75, 'BAMLH0A0HYM2': 5, 'VIXCLS': 5, 'STLFSI4': 12, 'ICSA': 12,
    'BFI82U:外資': 5, 'BFI82U:投信': 5, 'BFI82U:自營商': 5, 'BFI82U:合計': 5,
    'MARGIN_BAL': 5, 'TDCC_1-5': 12, 'EA_HICP': 100,
}

def period_date(p):
    p = str(p or '').strip()
    for fmt in ('%Y-%m-%d', '%Y%m%d', '%Y-%m', '%Y/%m/%d'):
        try:
            d = dt.datetime.strptime(p[:len(dt.date.today().strftime(fmt))] if fmt != '%Y-%m' else p[:7], fmt).date()
            if fmt == '%Y-%m':  # 月資料以該月月底計算時效
                d = (dt.date(d.year + (d.month == 12), d.month % 12 + 1, 1) - dt.timedelta(days=1))
            return d
        except Exception: continue
    return None

def score(data):
    rows = []
    for key, max_age in EXPECTED.items():
        hit = [d for d in data if d['key'] == key or (key.startswith('BFI82U:') and d['key'].startswith(key))]
        d = hit[0] if hit else None
        pd = period_date(d and d.get('period'))
        age = (NOW.date() - pd).days if pd else None
        ok = bool(d and d['status'] in ('A', 'C') and d.get('value') is not None and age is not None and age <= max_age)
        if d:
            d['age_days'] = age; d['fresh'] = ok
            if d['status'] in ('A', 'C') and not ok and age is not None:
                d['status'] = 'G'; d['note'] = (d.get('note') or '') + f'（資料日期落後 {age} 天，超過時效 {max_age} 天）'
        rows.append({'key': key, 'max_age_days': max_age, 'present': bool(d), 'age_days': age, 'ok': ok})
    return round(sum(r['ok'] for r in rows) / len(rows), 3), rows

# 網站版本（前端介面，見 index.html SITE_VERSION）與資料模型版本（擷取欄位與計算規則）分開管理
VERSIONS = {"data_model": "flow-radar-0.17", "site_min": "v23",
            "note": "data_model 變更代表欄位或計算規則改變；網站版本 vNN 只代表介面版本，兩者不是同一版本號"}

def dump(obj, path):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f: json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)

def main():
    data = []
    data += treasury_curve()
    data += [fred("FEDFUNDS", "聯邦基金有效利率"), fred("CPIAUCSL", "美國 CPI 指數", "index"),
             fred("BAMLH0A0HYM2", "美國高收益債利差", "pp"), fred("VIXCLS", "VIX", "pt"),
             fred("STLFSI4", "聖路易金融壓力指數", "pt"), fred("ICSA", "初領失業金人數", "人")]
    data += twse_institutional() + twse_margin() + tdcc_holders() + eurostat_hicp()
    snap = {"generated_at": NOW.isoformat(timespec="seconds"), "model_version": "flow-radar-0.17",
            "items": data}
    # 日期欄位分離：period＝資料所屬期間（官方資料日期）；fetched_at／generated_at＝本站擷取時間，兩者不得混用
    for d in data:
        d["data_date"] = d.get("period"); d["fetched_at"] = snap["generated_at"]
        if d["status"] in ("A", "C") and d.get("value") is None:
            d["status"] = "H"; d["note"] = (d.get("note") or "") + "（來源回應成功但數值缺失，列為異常）"
    snap["coverage"], snap["expected"] = score(data)
    snap["anomalies"] = [d["key"] for d in data if d["status"] in ("G", "H")]
    snap["versions"] = VERSIONS
    os.makedirs("data/history", exist_ok=True)
    # 1) 每日原始快照：當日第一次擷取，只新增不覆蓋
    hist = f"data/history/{NOW:%Y-%m-%d}.json"
    if not os.path.exists(hist):
        dump(snap, hist)
    # 2) 修訂紀錄：同一指標、同一資料期間的數值與先前不同 → 記錄為官方修訂
    lv_path = "data/latest_valid.json"
    try: lv = json.load(open(lv_path, encoding="utf-8"))
    except Exception: lv = {"items": {}}
    try: rv = json.load(open("data/revisions.json", encoding="utf-8"))
    except Exception: rv = {"log": []}
    for d in data:
        old = lv["items"].get(d["key"])
        if d["status"] in ("A", "C") and d.get("value") is not None:
            if old and old.get("period") == d.get("period") and old.get("value") != d["value"]:
                rv["log"].append({"key": d["key"], "period": d.get("period"), "old": old.get("value"), "new": d["value"],
                                  "first_seen": old.get("fetched_at"), "revised_at": snap["generated_at"]})
            # 3) 最新有效版本：只以有效值更新；本次失敗時保留上次有效值與其資料日期
            lv["items"][d["key"]] = {"value": d["value"], "period": d.get("period"), "unit": d.get("unit"), "src": d.get("src"),
                                     "fetched_at": snap["generated_at"] if not (old and old.get("period") == d.get("period") and old.get("value") == d["value"]) else old.get("fetched_at")}
        elif old:
            d["last_valid"] = old  # 前端可顯示「最近有效值（資料日期）」並標示過期，不冒充最新
    lv["generated_at"] = snap["generated_at"]; rv["log"] = rv["log"][-500:]
    dump(lv, lv_path); dump(rv, "data/revisions.json")
    dump(snap, "data/snapshot.json")
    bad = [d["key"] for d in data if d["status"] == "H"]
    print(f"items={len(data)} coverage={snap['coverage']:.0%} missing={bad}")


if __name__ == "__main__":
    main()
