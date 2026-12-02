import json, urllib.request, re
UA={'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36'}
def get(u):
    with urllib.request.urlopen(urllib.request.Request(u,headers=UA),timeout=40) as r: b=r.read();return b,r.status,r.geturl(),r.headers.get('Content-Type')
out={}
for k,u in [('mof_en','https://www.mof.go.jp/english/policy/international_policy/reference/itn_transactions_in_securities/week.csv'),
 ('mof_jp','https://www.mof.go.jp/policy/international_policy/reference/itn_transactions_in_securities/week.csv'),
 ('mof_page','https://www.mof.go.jp/english/policy/international_policy/reference/itn_transactions_in_securities/index.htm'),
 ('nsdl','https://www.fpi.nsdl.co.in/web/Reports/Latest.aspx'),
 ('nsdl_y','https://www.fpi.nsdl.co.in/web/Reports/Yearwise.aspx?RptType=6'),
 ('tic_s1','https://ticdata.treasury.gov/Publish/s1_globl.txt'),
 ('tic_mfh','https://ticdata.treasury.gov/Publish/mfh.txt'),
 ('tic_page','https://home.treasury.gov/data/treasury-international-capital-tic-system-home-page/tic-forms-instructions/securities-b-portfolio-holdings-of-us-and-foreign-securities'),
 ('twse_bfi','https://www.twse.com.tw/rwd/zh/fund/BFI82U?type=day&dayDate=20261125&response=json')]:
    try:
        b,s,url,ct=get(u);t=b.decode('utf-8','ignore') if 'csv' not in u else b.decode('shift_jis','ignore') if 'mof_jp' in k else b.decode('utf-8','ignore')
        out[k]={'s':s,'url':url,'ct':ct,'len':len(b),'head':re.sub(r'\s+',' ',t[:1200]),'links':sorted(set(re.findall(r'href="([^"]+\.(?:csv|txt|xls|xlsx)[^"]*)"',t)))[:25]}
        if 'nsdl' in k:
            i=t.find('<table');out[k]['table']=re.sub(r'\s+',' ',re.sub('<[^>]+>','|',t[i:i+4000]))
    except Exception as e: out[k]={'err':str(e)}
json.dump(out,open('data/probe.json','w'),ensure_ascii=False,indent=1)
