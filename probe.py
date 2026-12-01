"""一次性探測：TAIFEX 下載端點與 OpenAPI 欄位（結果寫入 data/probe.json，確認後刪除）"""
import json, urllib.request, urllib.parse
UA={'User-Agent':'Mozilla/5.0 (compatible; flow-radar/1.0)'}
def req(url, data=None):
    r=urllib.request.Request(url, data=urllib.parse.urlencode(data).encode() if data else None, headers=UA)
    with urllib.request.urlopen(r, timeout=40) as f: b=f.read()
    for enc in ('utf-8','big5','cp950'):
        try: return b.decode(enc)
        except Exception: pass
    return b.decode('utf-8','ignore')
out={}
d={'queryStartDate':'2026/11/24','queryEndDate':'2026/11/28'}
T=[('fut_inst','https://www.taifex.com.tw/cht/3/futContractsDateDown',dict(d,commodityId='')),
   ('fut_inst_tx','https://www.taifex.com.tw/cht/3/futContractsDateDown',dict(d,commodityId='TXF')),
   ('opt_inst','https://www.taifex.com.tw/cht/3/callsAndPutsDateDown',dict(d,commodityId='TXO')),
   ('pc','https://www.taifex.com.tw/cht/3/pcRatioDown',d),
   ('large','https://www.taifex.com.tw/cht/3/largeTraderFutDown',d),
   ('futdata_mtx','https://www.taifex.com.tw/cht/3/futDataDown',dict(d,down_type='1',commodity_id='MTX')),
   ('futdata_tmf','https://www.taifex.com.tw/cht/3/futDataDown',dict(d,down_type='1',commodity_id='TMF'))]
for k,u,p in T:
    try: t=req(u,p); out[k]={'len':len(t),'head':t[:900]}
    except Exception as e: out[k]={'err':str(e)}
for ep in ['PutCallRatio','OpenInterestOfLargeTradersFutures','MarketDataOfMajorInstitutionalTradersDetailsOfCallsAndPutsBytheDate','DailyMarketReportFut','MarketDataOfMajorInstitutionalTradersDetailsOfFuturesContractsBytheDate']:
    try: j=json.loads(req('https://openapi.taifex.com.tw/v1/'+ep)); out['api_'+ep]={'n':len(j),'first':j[:3]}
    except Exception as e: out['api_'+ep]={'err':str(e)}
json.dump(out,open('data/probe.json','w',encoding='utf-8'),ensure_ascii=False,indent=1)
