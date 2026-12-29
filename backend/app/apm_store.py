"""独立监控对象目录。只保存接入密钥摘要，按随机对象编号隔离数据。"""
import hashlib, json, sqlite3, time, os
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, build_opener, ProxyHandler

directory=Path(os.getenv('APM_STATE','/var/lib/myops-apm'))
@contextmanager
def connect():
    db=sqlite3.connect(directory/'objects.db',timeout=4)
    try:
        with db:
            yield db
    finally:
        db.close()

def init():
    with connect() as db:
        db.execute("CREATE TABLE IF NOT EXISTS objects(id TEXT PRIMARY KEY,name TEXT UNIQUE,config TEXT,signature TEXT,last REAL DEFAULT 0,info TEXT DEFAULT '{}')")
        db.execute("INSERT OR IGNORE INTO objects(id,name,config,signature) VALUES(?,?,?,?)",
                   ('MyOPS','MyOPS',json.dumps(dict(kind='local',enabled=True,host_id='',host='',ip='',alias='')),''))

def objects(key=None):
    with connect() as db:
        sql='SELECT id,name,config,last,info FROM objects'
        rows=db.execute(sql if key is None else sql+' WHERE signature=?',
                        () if key is None else (hashlib.sha256(key.encode()).hexdigest(),))
        return [dict(json.loads(c),id=i,name=n,last=t,info=json.loads(v)) for i,n,c,t,v in rows]

def update_info(i,info):
    with connect() as db:
        db.execute('UPDATE objects SET last=?,info=? WHERE id=?',(time.time(),json.dumps(info),i))

def ch(sql,body=b''):
    pw=Path('/run/app-password').read_text().strip()
    url='http://apm-db:8123/?'+urlencode(dict(query=sql,max_execution_time=5,output_format_json_quote_64bit_integers=0))
    req=Request(url,body,{'X-ClickHouse-User':'myops_app','X-ClickHouse-Key':pw})
    with build_opener(ProxyHandler({})).open(req,timeout=7) as r:
        return r.read()

def insert(rows):
    if rows:
        ch('INSERT INTO myops.calls FORMAT JSONEachRow',b'\n'.join(json.dumps(r).encode() for r in rows))

def evidence(host,hid,start,end):
    matches=[o for o in objects() if (hid and str(hid)==o['host_id']) or
             (not hid and host and host in (o['host'],o['alias'],o['ip']))]
    if not matches:
        return dict(rows=[],reason='未关联监控对象')
    names={o['id']:o['name'] for o in matches}
    keys=','.join("'"+k+"'" for k in names)
    sql=f"""SELECT source,kind,route,target,operation,count() AS n,sum(failed) AS errors,
        round(quantile(0.95)(ms),2) AS p95,round(max(ms),2) AS peak,
        argMax(trace,tuple(failed,ms)) AS trace,
        formatDateTime(argMax(ts,tuple(failed,ms)),'%F %T','Asia/Shanghai') AS sample
        FROM myops.calls WHERE ts>=toDateTime({int(start)}) AND ts<toDateTime({int(end)+1})
        AND source IN ({keys}) GROUP BY source,kind,route,target,operation
        ORDER BY errors DESC,p95 DESC LIMIT 15 FORMAT JSONEachRow"""
    rows=[json.loads(line) for line in ch(sql).splitlines()]
    for row in rows: row['name']=names[row['source']]
    context={'绑定服务':list(names.values())[:10]}
    try:
        snapshot=json.loads((directory/'topology.json').read_text())
        if any(o['ip']==snapshot['ip'] and o['kind']=='local' for o in matches):
            context.update({'入口端口':snapshot['port'],'容器角色':list(snapshot['services']),
                            '快照时间戳':snapshot['time']})
    except (OSError,ValueError,KeyError):
        pass
    return dict(start=start,end=end,rows=rows,topology=context,reason='' if rows else '关联对象在该窗口无数据')

async def correlate(ctx,host,hid,start,end):
    import asyncio
    try:
        ctx['apm']=await asyncio.wait_for(asyncio.to_thread(evidence,host,hid,start,end),8)
    except Exception:
        ctx['apm']=dict(rows=[],reason='应用性能数据暂不可用')
