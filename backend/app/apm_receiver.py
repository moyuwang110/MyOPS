"""OTLP 链路接入和定时拨测。独立进程，不访问业务用户凭据。"""
import asyncio, logging, time, re, os, ssl
from pathlib import Path
import grpc, uvicorn
from fastapi import FastAPI, Request, Response, HTTPException
from opentelemetry.proto.collector.trace.v1 import trace_service_pb2 as pb, trace_service_pb2_grpc as rpc
from app.apm_store import init,objects,insert,update_info
from app.apm_probe import probe

http=FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
log=logging.getLogger('uvicorn.error')
def identify(token):
    found=objects(token) if len(token)==48 else []
    if not found or not found[0]['enabled']: return None
    return found[0]

def rows_for(o,msg):
    rows=[]
    for resource in msg.resource_spans:
        for group in resource.scope_spans:
            for s in group.spans:
                if len(s.trace_id)!=16 or s.kind not in (2,3,4,5): continue
                t=s.start_time_unix_nano/1e9
                if not time.time()-604800<t<time.time()+60 or s.end_time_unix_nano<s.start_time_unix_nano: continue
                a={v.key:v.value.string_value or v.value.int_value for v in s.attributes}
                route=str(a.get('http.route') or '')
                if route.rstrip('/') in ('/health','/healthz','/readyz','/metrics','/livez','/api/v1/health'): continue
                db=a.get('db.system.name') or a.get('db.system')
                mq=a.get('messaging.system')
                kind='server' if s.kind==2 else 'db' if db else 'mq' if mq else 'http'
                op=str(a.get('db.operation.name') or a.get('db.operation') or a.get('http.request.method') or a.get('http.method') or a.get('rpc.method') or '调用')
                target=o['name'] if kind=='server' else str(db or mq or a.get('peer.service') or a.get('server.address') or a.get('net.peer.name') or '外部服务')
                if not re.fullmatch(r'[\w.:-]{1,100}',target): target='外部服务'
                if not re.fullmatch(r'[\w.:-]{1,40}',op): op='调用'
                if not re.fullmatch(r'[/\w.{}:-]{1,160}',route): route=op
                status=str(a.get('http.response.status_code') or a.get('http.status_code') or 0)
                code=int(status) if re.fullmatch('[0-9]{3}',status) else 0
                rows.append(dict(source=o['id'],ts=t,trace=s.trace_id.hex(),kind=kind,route=route,
                    target=target,operation=op,code=code,failed=int(s.status.code==2 or code>=500),
                    ms=round((s.end_time_unix_nano-s.start_time_unix_nano)/1e6,3),offset_ms=0))
    return rows

def accept(o,msg):
    rows=rows_for(o,msg)
    if rows:
        insert(rows)
        update_info(o['id'],dict(batch=len(rows)))
    return pb.ExportTraceServiceResponse()

class Traces(rpc.TraceServiceServicer):
    async def Export(self,request,context):
        o=identify(dict(context.invocation_metadata()).get('x-myops-key',''))
        if not o: await context.abort(grpc.StatusCode.UNAUTHENTICATED,'对象未启用或密钥无效')
        return await asyncio.to_thread(accept,o,request)

@http.post('/v1/traces')
async def traces(request:Request):
    o=identify(request.headers.get('x-myops-key',''))
    if not o: raise HTTPException(401)
    if request.headers.get('content-encoding','identity')!='identity': raise HTTPException(415)
    body=bytearray()
    async for part in request.stream():
        if len(body)+len(part)>4194304: raise HTTPException(413)
        body.extend(part)
    try: msg=pb.ExportTraceServiceRequest.FromString(bytes(body))
    except Exception: raise HTTPException(400)
    result=await asyncio.to_thread(accept,o,msg)
    return Response(result.SerializeToString(),media_type='application/x-protobuf')

async def scheduler():
    gate=asyncio.Semaphore(6)
    async def run(o):
        async with gate:
            try: await probe(o)
            except Exception: log.warning('拨测写入失败 %s',o['id'])
    while True:
        try:
            await asyncio.gather(*(run(o) for o in objects() if o['kind']=='http' and o['enabled']
                                  and time.time()-o['last']>=o['interval']))
        except Exception: log.exception('读取对象失败')
        await asyncio.sleep(3)

async def main():
    init()
    key,cert='/tls/server.key','/tls/server.crt'
    server=grpc.aio.server(maximum_concurrent_rpcs=32)
    rpc.add_TraceServiceServicer_to_server(Traces(),server)
    creds=grpc.ssl_server_credentials([(Path(key).read_bytes(),Path(cert).read_bytes())])
    server.add_secure_port('0.0.0.0:4317',creds)
    await server.start()
    runner=asyncio.create_task(scheduler())
    try:
        await uvicorn.Server(uvicorn.Config(http,host='0.0.0.0',port=4318,ssl_keyfile=key,ssl_certfile=cert,limit_concurrency=32)).serve()
    finally:
        runner.cancel()
        await server.stop(1)

if __name__=='__main__': asyncio.run(main())
