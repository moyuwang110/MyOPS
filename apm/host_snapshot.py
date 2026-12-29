"""在 Compose 宿主机运行，只写入网络和服务名称，不向应用挂载 Docker 套接字。"""
import json
import os
import subprocess
import time
import tempfile
from pathlib import Path

def read(*cmd):
    return subprocess.check_output(cmd, text=True).strip()

route = json.loads(read("ip", "-j", "-4", "route", "show", "default"))[0]
link = json.loads(read("ip", "-j", "-4", "address", "show", route["dev"]))[0]
ip = next(a for a in link["addr_info"] if a["scope"]=="global")
services = {}
for service in ("frontend","backend"):
    cid = read("docker","compose","ps","-q",service)
    if cid:
        services[service] = read("docker","inspect","-f","{{.Name}}",cid).lstrip("/")
port = read("docker","compose","port","frontend","80").rsplit(":",1)[-1]
model = Path("/sys/class/dmi/id/product_name")
info = dict(ip=ip["local"],prefix=ip["prefixlen"],device=route["dev"],gateway=route.get("gateway"),
            model=model.read_text().strip() if model.exists() else "",services=services,
            port=port,time=int(time.time()))
# 临时文件置于仅 root 可写目录，随后原子替换。
with tempfile.NamedTemporaryFile(mode='w',dir='/etc/myops-ch',delete=False) as tmp:
    json.dump(info,tmp)
    os.fchmod(tmp.fileno(),0o644)
os.replace(tmp.name,'/etc/myops-ch/state/topology.json')
