import json, urllib.request, re
UA={'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36'}
def get(u):
    with urllib.request.urlopen(urllib.request.Request(u,headers=UA),timeout=60) as r: return r.read().decode('utf-8','ignore')
out={}
t=get('https://www.fpi.nsdl.co.in/web/Reports/Latest.aspx');i=t.find('id="rpt"')
out['nsdl']=re.sub(r'\s+',' ',re.sub('<[^>]+>','|',t[i:i+9000]))
t=get('https://ticdata.treasury.gov/Publish/s1_globl.txt');L=t.split('\n')
out['tic_head']=L[:40];out['tic_tail']=L[-30:];out['tic_n']=len(L)
out['tic_grand']=[l for l in L if 'Grand' in l or 'Total' in l][:10]
out['tic_2026']=[l for l in L if '2026-09' in l or '2026-10' in l][:20]
json.dump(out,open('data/probe.json','w'),ensure_ascii=False,indent=1)
