import json, urllib.request, urllib.parse, os
K=os.environ['FRED_API_KEY'];out={}
for q in ['Foreign Net Transactions of U.S. Equity','Foreign Net Transactions of All U.S. Long-Term Securities']:
    res=[];off=0
    while off<3000:
        u='https://api.stlouisfed.org/fred/series/search?'+urllib.parse.urlencode({'search_text':q,'api_key':K,'file_type':'json','limit':1000,'offset':off})
        j=json.loads(urllib.request.urlopen(u,timeout=60).read());s=j.get('seriess',[]);res+= [[x['id'],x['title'],x['observation_end']] for x in s]
        if len(s)<1000:break
        off+=1000
    out[q]=res
json.dump(out,open('data/probe.json','w'),ensure_ascii=False,indent=0)
