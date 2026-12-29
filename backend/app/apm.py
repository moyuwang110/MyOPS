"""MyOPS 请求范围的依赖追踪。后台批量写入，存储不可用时不阻塞请求。"""
import asyncio, contextvars, json, logging, queue, secrets, threading, time
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import urlencode
import httpx
from fastapi import Depends, HTTPException, Query
from sqlalchemy import event
from app.main import app as backend
from app.api.deps import require_permission
from app.core.database import engine

from app.apm_objects import router
from app.apm_store import init
init()
backend.include_router(router)
from app.apm_topology import router as topology_router
backend.include_router(topology_router)
log = logging.getLogger(__name__)
active = contextvars.ContextVar("request_trace", default=None)
pending = queue.Queue(5000)
from app.apm_store import ch as execute

def flush():
    while True:
        rows = [pending.get()]
        time.sleep(1)
        while len(rows)<2000:
            try: rows.append(pending.get_nowait())
            except queue.Empty: break
        try:
            execute('INSERT INTO myops.calls FORMAT JSONEachRow',
                    b'\n'.join(json.dumps(row).encode() for row in rows))
        except Exception:
            log.warning("链路批量写入失败，丢弃 %d 条",len(rows))

def record(ctx, kind, target, op, start, code, failed):
    try:
        route = getattr(ctx[2].get('route'),'path',None)
        if not route: return
        pending.put_nowait(dict(ts=round(ctx[3]+start-ctx[1],3),trace=ctx[0],kind=kind,
            route=ctx[2]['method']+' '+route,target=target,operation=op,
            ms=round((time.monotonic()-start)*1000,3),offset_ms=round((start-ctx[1])*1000,3),
            code=code,failed=int(failed)))
    except queue.Full: pass

@event.listens_for(engine.sync_engine,'before_cursor_execute')
def before(conn,cursor,sql,params,context,many):
    if active.get():
        word=(sql.lstrip()[:16].split() or [''])[0].upper()
        context._apm=(time.monotonic(),word if word in {'SELECT','INSERT','UPDATE','DELETE','WITH','SHOW','CALL'} else '其他')

def finish(context,error):
    if active.get() and getattr(context,'_apm',None):
        start,op=context._apm
        record(active.get(),'db',{'postgresql':'PostgreSQL','sqlite':'SQLite'}.get(engine.dialect.name,engine.dialect.name),op,start,0,error)

@event.listens_for(engine.sync_engine,'after_cursor_execute')
def after(conn,cursor,sql,params,context,many):
    finish(context,False)

@event.listens_for(engine.sync_engine,'handle_error')
def failed(context):
    finish(context.execution_context,True)

send_http=httpx.AsyncClient.send
async def traced_send(self,request,*args,**kwargs):
    ctx=active.get()
    if not ctx: return await send_http(self,request,*args,**kwargs)
    start=time.monotonic()
    code=0
    try:
        result=await send_http(self,request,*args,**kwargs)
        code=result.status_code
        return result
    finally:
        target=request.url.host or '未知主机'
        if request.url.port: target+=':'+str(request.url.port)
        record(ctx,'http',target,request.method,start,code,not code or code>=400)

httpx.AsyncClient.send=traced_send
threading.Thread(target=flush,daemon=True).start()

async def app(scope,receive,send):
    path=scope.get('path','').rstrip('/')
    if scope['type']!='http' or not path.startswith('/api/') or path.startswith('/api/v1/apm') or path in ('/api/v1/health','/api/health','/api/v1/apm','/api/apm-check'):
        return await backend(scope,receive,send)
    ctx=(secrets.token_hex(16),time.monotonic(),scope,time.time())
    token=active.set(ctx)
    status=500
    async def respond(msg):
        nonlocal status
        if msg['type']=='http.response.start': status=msg['status']
        await send(msg)
    try: await backend(scope,receive,respond)
    finally:
        active.reset(token)
        record(ctx,'server','MyOPS',scope['method'],ctx[1],status,status>=500)

def query(sql):
    return [json.loads(line) for line in execute(sql+' FORMAT JSONEachRow').splitlines()]

@backend.get('/api/v1/apm',dependencies=[Depends(require_permission('log.view'))])
def overview(minutes:int=Query(60,ge=1,le=1440),source:str=Query('MyOPS',pattern='^(MyOPS|[a-f0-9]{24})$'),trace:str=Query('',pattern=r"^([a-f0-9]{32})?$")):
    where=f" FROM myops.calls WHERE source='{source}' AND ts>=now()-INTERVAL {minutes} MINUTE "
    try:
        if trace:
            return query("SELECT kind,target,route,operation,ms,round((toUnixTimestamp64Milli(ts)-min(toUnixTimestamp64Milli(ts)) OVER ()),2) AS offset_ms,failed,code"+where+
                         f"AND trace='{trace}' ORDER BY offset_ms LIMIT 500")
        stats="count() n,sum(failed) errors,round(avg(ms),2) mean,round(quantile(0.95)(ms),2) p95,formatDateTime(max(ts),'%H:%i:%S') last"
        return dict(nodes=query("SELECT kind,target,"+stats+where+"GROUP BY kind,target ORDER BY n DESC LIMIT 100"),
            routes=query("SELECT kind,target,route,operation,"+stats+where+
                "GROUP BY kind,target,route,operation ORDER BY n DESC LIMIT 1000"),
            recent=query("SELECT trace,target,kind,route,operation,ms,failed,code,formatDateTime(ts,'%H:%i:%S') at_time"+where+
                "ORDER BY ts DESC LIMIT 300"))
    except Exception as exc:
        log.warning("应用性能查询失败 %s",type(exc).__name__)
        raise HTTPException(503,'暂时无法读取链路数据')
