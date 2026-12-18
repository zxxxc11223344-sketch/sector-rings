"""Build the public page from two aligned, dated market tables. Standard library only."""
import datetime as dt, json, math, re, sys, urllib.request, time
from html.parser import HTMLParser
from pathlib import Path
from zoneinfo import ZoneInfo
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
DAY=dt.timedelta(days=1)
ROOT=Path(__file__).resolve().parent
PAGE=ROOT/'index.html'
def verify(test,message):
    if not test: raise ValueError(message)
def dump(x):
    return json.dumps(x,ensure_ascii=False,separators=(',',':')).replace('<',r'\u003c')
def month_url(m): return 'https://lianban.net/mainline/'+m+'.html'
def wk_url(w): return 'https://junquant.com/dashboard/weekly?week='+w
def week(d): return d.strftime('%G-W%V')
def quarter(d): return str(d.year)+str((d.month-1)//3+1)
def monday(d): return d-DAY*d.weekday()
class Tables(HTMLParser):
    def __init__(self):
        super().__init__();self.tables=[];self.row=None;self.cell=None
    def handle_starttag(self,tag,attrs):
        if tag=='table': self.tables.append([])
        elif tag=='tr': self.row=[]
        elif tag in ('th','td'):self.cell=[]
    def handle_data(self,data):
        if self.cell is not None:self.cell.append(data)
    def handle_endtag(self,tag):
        if tag in ('th','td') and self.cell is not None and self.row is not None:
            self.row.append(''.join(''.join(self.cell).split()).replace('−','-'));self.cell=None
        if tag=='tr' and self.row and self.tables:
            self.tables[-1].append(self.row);self.row=None
def download(key):
    weekly='-W' in key
    url=wk_url(key) if weekly else month_url(key)
    for attempt in range(3):
        try:
            req=urllib.request.Request(url,headers={'User-Agent':'SectorRings/1.0 (weekly market summaries)'})
            with urllib.request.urlopen(req,timeout=16) as response:
                body=response.read(3500000).decode('utf-8')
            verify(key in body or (not weekly and key.replace('-','年').replace('年0','年')+'月' in body),'unexpected period '+key)
            p=Tables();p.feed(body)
            for table in p.tables:
                for i,row in enumerate(table):
                    if weekly and row[0]=='行业' and '周涨跌' in row:return key,table[i:]
                    if not weekly and row[0]=='当日涨停' and i>0:return key,table[i-1:]
            raise ValueError('table unavailable '+key)
        except Exception as e:
            if attempt==2: print(key,str(e)[:130],file=sys.stderr);return key,None
            time.sleep(2+attempt)
def weekly_rows(w,table):
    mon=dt.date.fromisocalendar(int(w[:4]),int(w[-2:]),1)
    lookup={(mon+DAY*i).strftime('%m-%d'):(mon+DAY*i).isoformat() for i in range(5)}
    header=table[0];cols={}
    for i,v in enumerate(header):
        match=re.search(r'(\d\d-\d\d)',v)
        if match and match[1] in lookup:cols[i]=lookup[match[1]]
    verify(cols and len(set(cols.values()))==len(cols),'week mismatch '+w)
    result={day:{} for day in cols.values()}
    for row in table[1:]:
        if not re.fullmatch('[一-龥]{1,10}',row[0]):continue
        for i,day in cols.items():
            if i>=len(row) or row[i] in ('','—','--','-'):continue
            value=float(row[i].strip('%'))
            verify(-30<=value<=30,'invalid return')
            result[day][row[0]]=value
    return {d:values for d,values in result.items() if len(values)==31}
def topics(m,table):
    head=table[0];days=[dt.date.fromisoformat(m+'-'+v.zfill(2)).isoformat() for v in head[1:]]
    verify(days and days==sorted(set(days)) and all(dt.date.fromisoformat(d).weekday()<5 for d in days),'bad date')
    values={d:{} for d in days}
    for row in table[2:]:
        name=row[0]
        if re.search('ST|中报|业绩|摘帽|其他|公告|季报|年报|次新|超跌|高送转|股权转让|复牌|预增|新股|半年报|重组|实控人|高分红|控制权|低价股|风险警示|回购|股权变更',name):continue
        if not re.fullmatch(r'[一-龥A-Za-z0-9·（）()/+\-\.]{1,24}',name):continue
        verify(len(row)==len(head),'shifted columns')
        for d,v in zip(days,row[1:]):
            n=int(v or 0);verify(0<=n<=6000,'invalid count');values[d][name]=n
    verify(all(len(a)>=5 for a in values.values()),'too few topics')
    return values
def rank_returns(days,allreturns):
    verify(days and all(set(allreturns[d])==set(allreturns[days[0]]) for d in days),'incomplete sectors')
    verify(len(allreturns[days[0]])==31,'expected 31 industries')
    ret={k:100*(math.prod(1+allreturns[d][k]/100 for d in days)-1) for k in allreturns[days[0]]}
    return [[k,format(ret[k],'.2f')]for k in sorted(ret,key=ret.get,reverse=True)[:5]]
def make(days,allreturns,counts,stocks):
    a=rank_returns(days,allreturns)
    return pack(a,days,counts,stocks,[wk_url(w) for w in sorted(set(week(dt.date.fromisoformat(d)) for d in days))],'申万一级 · 估算')
def pack(a,days,counts,stocks,links,kind):
    sums=defaultdict(int)
    for d in days:
        for k,v in counts[d].items():sums[k]+=v
    b=[[k,sums[k]] for k in sorted(sums,key=sums.get,reverse=True)[:5] if sums[k]>0]
    verify(b,'no topic observations')
    sm={}
    for k,v in a+b:
        key=next((kk for kk in [k+'26',k+'25',k+'24',k+'23',k] if kk in stocks),None)
        if key:sm[k]=key
    return dict(a=a,b=b,stock=sm,kind=kind,l=links,srcB=[month_url(m) for m in sorted(set(d[:7] for d in days))],start=days[0],end=days[-1])
def step(db,stocks,tables,ym,cut):
    day1=dt.date.fromisoformat(ym+'-01');q=quarter(day1)
    cnt=topics(ym,tables[ym]);ret={}
    for key,table in tables.items():
        if '-W' in key and table and any(week(dt.date.fromisoformat(d))==key for d in cnt):
            ret.update(weekly_rows(key,table))
    active=[d for d in sorted(cnt) if d in ret and d<=cut]
    if not active:return None
    end=active[-1]
    verify(active==[d for d in sorted(cnt) if d<=end]==sorted(d for d in ret if d.startswith(ym) and d<=end),'gaps in '+ym)
    if end < list(db.values())[-1]['end']:return None
    prior=db.get('M'+str(day1.month),{})
    if prior.get('end','').startswith(ym):
        verify(set(prior.get('daily',{}))<=set(active),'previously verified dates missing')
    verify(all(any(cnt[d].values()) for d in active),'empty theme day')
    history={k:v for k,v in db.items() if k.isdigit()}
    months={k:v for k,v in db.items() if k.startswith('M') and k!='M'+str(day1.month) and quarter(dt.date.fromisoformat(v['end']))==q}
    cur=make(active,ret,cnt,stocks)
    cur['daily']={d:ret[d] for d in active}
    cur['counts']={d:cnt[d] for d in active}
    if prior.get('end','').startswith(ym) and 'closes' in prior:
        cur['closes']=prior['closes']
        apply_closes(cur,stocks)
    months['M'+str(day1.month)]=cur
    verify(len(months)==(day1.month-1)%3+1,'missing prior month')
    weeks=defaultdict(list)
    for d in active:weeks[week(dt.date.fromisoformat(d))].append(d)
    wdb={'W'+str(i):make(group,ret,cnt,stocks) for i,group in enumerate(weeks.values(),1)}
    history[q]=build_quarter(months,stocks)
    return {**history,**months,**wdb}
SW_URL='https://www.swsresearch.com/institute_sw/allIndex/releasedIndex'
def month_factors(r):
    dates=sorted(r['counts'])
    daily=r.get('daily',{})
    if daily:verify(sorted(daily)==dates,'incomplete month')
    if 'closes' not in r:
        verify(daily,'missing industry returns')
        return daily
    # Use exact levels through the dated close, then only compound newer daily rows.
    ref=r['closes'];end=ref['through'];opening,closing=ref['opening'],ref['closing']
    verify(end in dates and ref['base']<dates[0] and set(opening)==set(closing) and
           all(math.isfinite(x) and x>0 for x in [*opening.values(),*closing.values()]),'invalid index close')
    verify(end==dates[-1] or daily,'missing days after index close')
    result={end:{k:100*(closing[k]/opening[k]-1) for k in closing}}
    result.update({d:daily[d] for d in dates if d>end})
    return result
def apply_closes(r,stocks):
    factors=month_factors(r)
    a=rank_returns(sorted(factors),factors)
    kind='申万一级' if len(factors)==1 else '申万一级 · 估算'
    r.update(pack(a,sorted(r['counts']),r['counts'],stocks,list(dict.fromkeys([SW_URL]+r['l'])),kind))
    r['exactThrough']=r['closes']['through']
def build_quarter(months,stocks):
    # A completed month can use provider closes when daily history is unavailable.
    periods=sorted(months.values(),key=lambda r:r['start'])
    start=dt.date.fromisoformat(periods[0]['start'])
    counts={};returns={};links=[]
    for i,r in enumerate(periods):
        dates=sorted(r['counts'])
        m=f'{start.year}-{start.month+i:02}'
        verify((start.month-1)%3==0 and dates and all(d.startswith(m+'-') for d in dates)
               and dates[0]==r['start'] and dates[-1]==r['end'],'invalid quarter month '+m)
        counts.update(r['counts'])
        if i and 'closes' in r:
            verify(r['closes']['base']==periods[i-1]['end'],'mismatched base date')
        returns.update(month_factors(r))
        links.extend(r['l'])
    a=rank_returns(sorted(returns),returns)
    through=None
    for r in periods:
        if not r.get('exactThrough'):break
        through=r['exactThrough']
        if through!=r['end']:break
    kind='申万一级' if through==max(counts) else '申万一级 · 估算'
    result=pack(a,sorted(counts),counts,stocks,list(dict.fromkeys(links)),kind)
    if through:result['exactThrough']=through
    return result
def render(html,db,stocks):
    latest=list(db.values())[-1]['end']
    html=re.sub(r'数据截至 \d{4}\.\d\d\.\d\d','数据截至 '+latest.replace('-','.'),html)
    return re.sub(r'^const data=.*?;\n',lambda m:'const data='+dump(db)+',stocks='+dump(stocks)+';\n',html,count=1,flags=re.M)
def read(html):
    a,b=html.split('const data=',1)[1].split(';\n',1)[0].split(',stocks=')
    return json.loads(a),json.loads(b)
def run():
    html=PAGE.read_text();db,stocks=read(html)
    today=dt.datetime.now(ZoneInfo('Asia/Shanghai'))
    cut=(today.date() if today.hour>=16 else today.date()-DAY)
    old=list(db.values())[-1]['end']
    start=dt.date.fromisoformat(old).replace(day=1)
    if cut.isoformat()<old:return
    verify((cut-start).days<125,'refresh backlog exceeds four months')
    keys=set();months=[];day=start
    while day<=cut:
        if day.weekday()<5:keys.add(week(day))
        if day.day==1:months.append(day.strftime('%Y-%m'))
        day+=DAY
    with ThreadPoolExecutor(max_workers=3) as pool:tables=dict(pool.map(download,sorted(keys)+months))
    for m in months:
        if not tables.get(m): break
        try:nextdb=step(db,stocks,tables,m,cut.isoformat())
        except Exception as e:
            print('Incomplete period',m,str(e));break
        if not nextdb:break
        db=nextdb
        print('Verified both sources through',list(db.values())[-1]['end'])
    latest=list(db.values())[-1]['end']
    # A source can revise an already-published close. Compare the actual
    # observations instead of using the date alone as a version number.
    original,_=read(html)
    if latest>=old and db!=original:
        new=render(html,db,stocks)
        verify(read(new)[0]==db,'roundtrip failed')
        verify(all(len(r['a'])==5 and 0<len(r['b'])<=5 for r in db.values()),'invalid board length')
        verify(all(db[k]==v for k,v in original.items() if k.isdigit() and k<quarter(dt.date.fromisoformat(old))),'historical change')
        PAGE.write_text(new)
        print('Updated' if latest>old else 'Revised close',old,latest)
    else:
        print('Keeping verified snapshot',old)
        if not tables.get(start.strftime('%Y-%m')) or (cut-dt.date.fromisoformat(old)).days>4:raise RuntimeError('Data not updated. Inspect source tables and holiday calendar.')
    print('Latest week',list(db.values())[-1]['a'],list(db.values())[-1]['b'])
if __name__=='__main__':run()
