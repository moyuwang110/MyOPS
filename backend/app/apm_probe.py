import asyncio, time, secrets, httpx
from app.apm_store import insert, update_info
async def probe(o):
    t=time.time()
    code=0
    try:
        async with httpx.AsyncClient(trust_env=False,follow_redirects=False,timeout=o['timeout']) as client:
            async with asyncio.timeout(o['timeout']):
                async with client.stream('GET',o['url']) as r: code=r.status_code
    except (httpx.HTTPError,TimeoutError): pass
    ms=round((time.time()-t)*1000,2)
    fail=code!=o['expected']
    row=dict(source=o['id'],ts=t,trace=secrets.token_hex(16),kind='server',route='HTTP 拨测',
             operation='GET',target=o['name'],ms=ms,offset_ms=0,code=code,failed=int(fail))
    await asyncio.to_thread(insert,[row])
    info=dict(code=code,ms=ms,failed=fail)
    update_info(o['id'],info)
    return info
