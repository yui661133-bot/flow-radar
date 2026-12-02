import urllib.request, json, os, urllib.parse
UA={'User-Agent':'Mozilla/5.0'}
K=os.environ.get('FRED_API_KEY','')
def g(u):
    try:
        b=urllib.request.urlopen(urllib.request.Request(u,headers=UA),timeout=40).read().decode('utf-8','ignore'); return b
    except Exception as e: return 'ERR '+str(e)
for ds,geo in [('prc_hicp_manr','EA'),('prc_hicp_manr','EA20'),('prc_hicp_minr','EA'),('prc_hicp_minr','EA20'),('prc_hicp_manr','EU27_2020')]:
    u=f'https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/{ds}?geo={geo}&coicop=CP00&sinceTimePeriod=2025-06&format=JSON&lang=en'
    b=g(u)
    try:
        j=json.loads(b); idx=j['dimension']['time']['category']['index']; print(ds,geo,'times',sorted(idx)[-4:],'vals',len(j.get('value',{})), j.get('updated'))
    except Exception: print(ds,geo,b[:200])
u='https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/prc_hicp_minr?geo=EA&sinceTimePeriod=2026-06&format=JSON&lang=en'
b=g(u)
try:
    j=json.loads(b); print('minr dims',{k:list(v['category']['index'])[:8] for k,v in j['dimension'].items()})
except Exception: print('minr',b[:300])
for y in (2026,):
    for u in [f'https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/{y}/all?type=daily_treasury_yield_curve&field_tdr_date_value={y}&page&_format=csv',
              f'https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/all/{y}12?type=daily_treasury_yield_curve&field_tdr_date_value_month={y}12&page&_format=csv',
              f'https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/{y}/all?type=daily_treasury_yield_curve&field_tdr_date_value={y}&_format=csv']:
        print('UST',u[:140],g(u)[:200].replace('\n',' | '))
for q in ['euro area HICP all items annual rate','harmonized index consumer prices euro area']:
    b=g('https://api.stlouisfed.org/fred/series/search?'+urllib.parse.urlencode({'search_text':q,'api_key':K,'file_type':'json','limit':8,'order_by':'popularity'}))
    try:
        for s in json.loads(b)['seriess']: print('FRED',s['id'],s['title'][:70],s['frequency_short'],s['observation_end'])
    except Exception: print(b[:200])
