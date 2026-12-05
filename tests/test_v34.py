"""v34：BFI82U 歷史解析、集保級距驗證與週存檔"""
import json, os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import bfi82u_hist
import flows


def test_bfi_parse_new_format():
    rows = [["自營商(自行買賣)", "", "", "-2745860765"], ["自營商(避險)", "", "", "-2175417321"], ["投信", "", "", "4992624084"],
            ["外資及陸資(不含外資自營商)", "", "", "-41218359239"], ["外資自營商", "", "", "0"], ["合計", "", "", "-41147013241"]]
    assert bfi82u_hist.parse(rows) == [-412.18, 49.93, -49.21, -411.47]


def test_bfi_parse_old_format_and_missing():
    rows = [["自營商", "", "", "1,000,000,000"], ["投信", "", "", "500,000,000"], ["外資及陸資", "", "", "-2,000,000,000"], ["合計", "", "", "--"]]
    assert bfi82u_hist.parse(rows) == [-20.0, 5.0, 10.0, None]   # 缺值不補 0


def _csv(date, big, ppl, bad=False):
    out = ["資料日期,證券代號,持股分級,人數,股數,占集保庫存數比例%"]
    tot = 100_000_000; rest = 100 - big
    pcts = [big if lv == 15 else rest / 14 for lv in range(1, 16)]
    shares = [int(tot * p / 100) for p in pcts]
    for lv in range(1, 16): out.append(f"{date},2330,{lv},{ppl},{shares[lv - 1]},{pcts[lv - 1]:.2f}")
    adj = tot - sum(shares) + (5000 if bad else 0)
    out.append(f"{date},2330,16,,{adj},0")
    out.append(f"{date},2330,17,{ppl * 15},{tot},100.00")
    return "\n".join(out)


def test_tdcc_verify_and_weekly_change():
    cwd = os.getcwd(); tmp = tempfile.mkdtemp(); os.chdir(tmp)
    try:
        flows.get = lambda url, **k: _csv('20261127', 70, 100)
        flows.tdcc({'2330': 1000}, {'2330': '台積電'})
        flows.get = lambda url, **k: _csv('20261204', 71, 90)
        flows.tdcc({'2330': 1000}, {'2330': '台積電'})
        idx = json.load(open('data/tdcc/index.json', encoding='utf-8'))
        w = idx['weeks']['20261204']
        assert w['verify']['n'] == 1 and w['verify']['ok_shares'] == 1 and w['verify']['ok_pct'] == 1
        assert w['chg']['top_up'][0][:4] == ['2330', '台積電', 71.0, 1.0] and w['chg']['top_dn'] == []
        assert w['chg']['concentrate'] == 1
        flows.get = lambda url, **k: _csv('20261211', 71, 90, bad=True)
        flows.tdcc({'2330': 1000}, {})
        v = json.load(open('data/tdcc/index.json', encoding='utf-8'))['weeks']['20261211']['verify']
        assert v['ok_shares'] == 0 and v['bad'][0]['c'] == '2330'
    finally:
        os.chdir(cwd)
