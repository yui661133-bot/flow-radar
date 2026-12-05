"""排程判斷（v35）：依「最近一次成功的擷取」與「資料實際日期」決定要不要執行 fetch。
- 台股應有日期：交易日 18:00（台北）之後＝今天，否則＝前一個交易日（交易日曆 data/calendar.json；沒有日曆時用週一至週五）。
- 資料日期：data/taiex_hist.json 的最後一日（證交所 FMTQIK）。
- 執行條件（任一）：資料日期 < 應有日期，且最近一次成功擷取超過 50 分鐘（避免剛跑完、官方尚未公布時重複觸發）；
  或最近一次成功擷取超過 12 小時（美股／FRED 也要更新）；或手動觸發。
- 已有 fetch 正在執行就不重複派送。
輸出到 stdout 一行 RUN=1／RUN=0 與原因，供工作流程讀取。"""
import json, os, sys, datetime as dt

TPE = dt.timezone(dt.timedelta(hours=8))


def holidays():
    try:
        c = json.load(open('data/calendar.json', encoding='utf-8'))
        return set(c.get('holidays', [])), c.get('source')
    except Exception:
        return set(), None


def is_trading(d, hol):
    return d.weekday() < 5 and d.isoformat() not in hol


def expected(now, hol):
    d = now.date()
    if not (is_trading(d, hol) and now.hour >= 18):
        d -= dt.timedelta(days=1)
        while not is_trading(d, hol): d -= dt.timedelta(days=1)
    return d


def decide(now, data_date, last_ok, running, manual, hol):
    exp = expected(now, hol)
    age_min = None if last_ok is None else (now - last_ok).total_seconds() / 60
    if running: return 0, f'已有擷取執行中，略過（應有 {exp}，資料 {data_date}）'
    if manual: return 1, '手動觸發'
    if data_date is None or data_date < exp:
        if age_min is not None and age_min < 50:
            return 0, f'資料 {data_date} 落後應有日 {exp}，但 {age_min:.0f} 分鐘前才成功擷取，等下一個時段'
        return 1, f'資料 {data_date} 落後應有日 {exp}'
    if age_min is None or age_min >= 12 * 60:
        return 1, f'台股已是 {data_date}，但距上次成功擷取 {age_min if age_min is None else round(age_min / 60, 1)} 小時（更新美股與總經）'
    return 0, f'資料已是最新（{data_date}，應有 {exp}），上次成功擷取 {age_min:.0f} 分鐘前'


def main():
    now = dt.datetime.now(TPE)
    hol, src = holidays()
    try: dd = dt.date.fromisoformat(json.load(open('data/taiex_hist.json', encoding='utf-8'))['range'][1])
    except Exception: dd = None
    lo = os.environ.get('LAST_OK', '').strip()
    last_ok = dt.datetime.fromisoformat(lo.replace('Z', '+00:00')).astimezone(TPE) if lo else None
    run, why = decide(now, dd, last_ok, os.environ.get('RUNNING', '') in ('in_progress', 'queued'), os.environ.get('MANUAL') == '1', hol)
    print(f'RUN={run}')
    print(f'原因：{why}；交易日曆：{src or "週一至週五（未取得證交所休市表）"}', file=sys.stderr)


if __name__ == '__main__':
    main()
