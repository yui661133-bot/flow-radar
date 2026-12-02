import json, urllib.request, os, urllib.parse
UA={'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36'}
out={}
try:
    with urllib.request.urlopen(urllib.request.Request('https://api.spdrgoldshares.com/api/v1/historical-archive?product=gld&exchange=NYSE&lang=en',headers=UA),timeout=60) as r:
        b=r.read();out['ct']=r.headers.get('Content-Type');out['len']=len(b);out['head']=b[:1500].decode('utf-8','ignore');open('data/gld_raw.bin','wb').write(b[:3_000_000])
except Exception as e: out['err']=str(e)
K=os.environ.get('FRED_API_KEY','')
for s in ['WRMFNS','WIMFNS','MMMFFAQ027S','CBBTCUSD','CBETHUSD','WALCL','RRPONTSYD','WTREGEN','WRESBAL','BAMLC0A0CM','GOLDAMGBD228NLBM']:
    try:
        u='https://api.stlouisfed.org/fred/series/observations?'+urllib.parse.urlencode({'series_id':s,'api_key':K,'file_type':'json','observation_start':'2026-09-01'})
        o=json.loads(urllib.request.urlopen(u,timeout=30).read())['observations'];out[s]=[len(o),o[-1] if o else None]
    except Exception as e: out[s]=str(e)[:80]
json.dump(out,open('data/probe.json','w'),ensure_ascii=False,indent=1)
