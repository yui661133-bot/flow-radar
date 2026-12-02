import json, urllib.request, re
UA={'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36'}
def get(u):
    with urllib.request.urlopen(urllib.request.Request(u,headers=UA),timeout=40) as r: return r.read().decode('utf-8','ignore')
out={}
t=get('https://www.spdrgoldshares.com/usa/gld/')
out['api_urls']=sorted(set(re.findall(r'https?://api\.spdrgoldshares\.com[^"\'\s<>]*',t)))[:30]
out['js']=sorted(set(re.findall(r'src="([^"]+\.js[^"]*)"',t)))[:20]
for m in re.finditer(r'(?i)tonnes',t):
    out.setdefault('tonnes',[]).append(re.sub(r'\s+',' ',re.sub('<[^>]+>',' ',t[max(0,m.start()-300):m.start()+200])))
    if len(out['tonnes'])>4: break
for u in ['https://api.spdrgoldshares.com/api/v1/historical-archive','https://api.spdrgoldshares.com/api/v1/funds/gld','https://api.spdrgoldshares.com/api/v1/fund-data?underlying=gld']:
    try: out[u]=get(u)[:600]
    except Exception as e: out[u]=str(e)
json.dump(out,open('data/probe.json','w'),ensure_ascii=False,indent=1)
