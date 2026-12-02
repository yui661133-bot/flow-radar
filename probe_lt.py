import urllib.request, urllib.parse, csv, io
p={'queryStartDate':'2026/12/01','queryEndDate':'2026/12/01'}
b=urllib.request.urlopen(urllib.request.Request('https://www.taifex.com.tw/cht/3/largeTraderFutDown',data=urllib.parse.urlencode(p).encode(),headers={'User-Agent':'Mozilla/5.0'}),timeout=60).read()
t=b.decode('cp950','ignore');rows=list(csv.reader(io.StringIO(t)));print(rows[0])
for r in rows[1:]:
    if len(r)>3 and r[1].strip()=='TX': print(r)
