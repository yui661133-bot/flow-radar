import urllib.request, json, datetime as dt
UA={'User-Agent':'Mozilla/5.0'}
d=dt.date(2026,12,1); roc=f'{d.year-1911}/{d:%m/%d}'
U=[f'https://www.tpex.org.tw/www/zh-tw/insti/dailyTrade?type=Daily&sect=EW&date={d:%Y/%m/%d}&response=json',
 f'https://www.tpex.org.tw/web/stock/3insti/daily_trade/3itrade_hedge_result.php?l=zh-tw&o=json&se=EW&t=D&d={roc}',
 f'https://www.tpex.org.tw/www/zh-tw/afterTrading/otc?date={d:%Y/%m/%d}&type=EW&response=json',
 f'https://www.tpex.org.tw/web/stock/aftertrading/otc_quotes_no1430/stk_wn1430_result.php?l=zh-tw&o=json&se=EW&d={roc}',
 'https://www.tpex.org.tw/openapi/v1/tpex_mainboard_daily_close_quotes',
 'https://www.tpex.org.tw/openapi/v1/tpex_3insti_daily_trading',
 'https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap03_O',
 f'https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX?date={d:%Y%m%d}&type=ALLBUT0999&response=json']
for u in U:
    try:
        b=urllib.request.urlopen(urllib.request.Request(u,headers=UA),timeout=40).read().decode('utf-8','ignore')
        print('==',u,len(b)); 
        try:
            j=json.loads(b)
            if isinstance(j,list): print('list',len(j),json.dumps(j[:2],ensure_ascii=False)[:600])
            else:
                print('keys',list(j)[:15])
                for t in (j.get('tables') or [])[:12]:
                    print(' table',t.get('title'),t.get('fields'),json.dumps((t.get('data') or [])[:1],ensure_ascii=False)[:300])
                for k in ('aaData','data','fields'):
                    if k in j: print(k,json.dumps(j[k][:2] if isinstance(j[k],list) else j[k],ensure_ascii=False)[:500])
        except Exception as e: print('notjson',b[:300])
    except Exception as e: print('ERR',u,e)
