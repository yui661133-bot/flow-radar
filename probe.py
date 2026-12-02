import json, urllib.request, re
UA={'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36'}
def get(u):
    with urllib.request.urlopen(urllib.request.Request(u,headers=UA),timeout=40) as r: return r.read().decode('utf-8','ignore'), r.status, r.geturl()
out={}
for k,u in [('ici_flows','https://www.ici.org/research/stats/flows'),('ici_combined','https://www.ici.org/research/stats/combined_flows'),('ici_mmf','https://www.ici.org/research/stats/mmf'),
            ('gld_csv','https://www.spdrgoldshares.com/assets/dynamic/GLD/GLD_US_archive_EN.csv'),('gld_page','https://www.spdrgoldshares.com/usa/historical-data/'),
            ('iau','https://www.ishares.com/us/products/239561/ishares-gold-trust-fund')]:
    try:
        t,s,url=get(u); links=re.findall(r'href="([^"]+\.(?:xls|xlsx|csv)[^"]*)"',t)
        out[k]={'status':s,'url':url,'len':len(t),'head':t[:300],'files':links[:15],'tables':len(re.findall('<table',t)),'snip':re.sub(r'\s+',' ',re.sub('<[^>]+>',' ',t))[ :1]}
        i=t.find('<table');out[k]['table']=re.sub(r'\s+',' ',re.sub('<[^>]+>','|',t[i:i+3000])) if i>=0 else ''
    except Exception as e: out[k]={'err':str(e)}
json.dump(out,open('data/probe.json','w'),ensure_ascii=False,indent=1)
