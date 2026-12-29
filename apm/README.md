# MyOPS 应用性能监控

在“应用性能 → 监控对象”创建第一个对象。只想知道网站是否可用，选择 HTTP 拨测。需要定位一次请求卡在哪个依赖，选择链路上报并为应用安装 OpenTelemetry 探针。内置 MyOPS 已采集 FastAPI、SQLAlchemy 和异步 HTTPX 的调用。

## 部署

单机 Docker Compose 环境需要 Python 3、OpenSSL 和可用的数据盘。先完成项目根目录的 .env 初始化，再执行以下命令。接收地址请换成客户端能访问的本机内网 IPv4。

```bash
sudo bash apm/prepare.sh 192.0.2.10
# 在 .env 中设置 APM_BIND=192.0.2.10
docker compose up -d --build
docker compose ps
```

- 未设置 APM_BIND 时仅向宿主机回环地址发布端口。只允许受信应用访问 4317（TLS gRPC）和 4318（HTTPS）。管理页面应通过 HTTPS 或加密通道访问。
- 服务器的公开证书为 /etc/myops-ch/tls/server.crt。通过可信渠道分发，核实指纹，客户端按证书中的 IP 连接。不要分发 server.key。示例脚本使用自签名证书，部署前规划到期轮换。
- 独立 ClickHouse 通过内部网络访问，不发布数据库端口。监控对象存放在 /etc/myops-ch/state，调用记录位于 itops-apm 数据卷，按七天 TTL 异步清理。备份时一并保存 /etc/myops-ch 下的配置与密钥，限制读取权限。
- 从第一版升级时，在原 ClickHouse 的 myops 库执行以下兼容迁移。新装由 init.sh 初始化。

```sql
ALTER TABLE myops.calls ADD COLUMN IF NOT EXISTS source String DEFAULT 'MyOPS';
```

## 接入和排查

1. 服务拓扑需要 log.view 权限，管理对象还需要 config.edit。先在系统配置连接 Zabbix，再选择对象对应的主机。当前选择器加载前 500 台主机。
2. 拨测使用已登记主机的 IPv4 和只读 GET 健康检查路径，不跟随重定向。不要填写口令或查询参数。保存后可立即拨测，查看状态码和首部响应耗时。
3. 链路上报每个应用创建一个对象。保存后复制接入配置，密钥只显示一次。OTLP/HTTP 使用未压缩的 Protobuf 请求，可向 /v1/traces 发送；gRPC 使用 TraceService.Export。请求头或元数据使用 x-myops-key。重置后旧密钥失效。端点只接收链路，应用日志由现有日志平台提供。
4. 拓扑将应用放在入口，按实际调用并列显示数据库、消息中间件和外部接口。承载主机单独显示，物理网络路径没有采集时不推断。健康色依据窗口内错误比例和 P95，样本少于十次时显示灰色。点击节点或连线查看聚合数据，再从最近链路打开耗时分布。
5. 告警详情预览查询告警前的调用。执行分析时使用告警配置的前后窗口，按主机关联，按失败次数和 P95 展示最多 15 组。慢请求、主机资源和日志用于交叉验证；多个应用共用一台主机时，应结合链路编号和故障时间排除无关负载。旧报告不会被自动改写。
6. 采集异常时查看 docker compose logs --tail=100 apm-receiver backend。内置追踪使用有界队列，存储故障或队列满时可能丢失记录。历史记录过期、主机未关联或数据源不通时，报告会注明证据不足。

## 服务拓扑卡片

默认按近 24 小时展示各服务的请求量、P95、失败次数和依赖缩略图。点击卡片后可拖动节点、缩放、全屏和查看调用记录。切换时间范围只影响应用调用，主机指标和告警为当前查询值。配置归属、网络映射和真实调用使用不同连线。无流量、监控不足或缺少凭据时，不代表正常。

- 绑定 Zabbix 主机后按 IP 匹配资产与 IPAM 最长前缀网段。VMware 关系依赖已配置的 vCenter 和客户机上报的 IP。未知交换机跳数和物理端口不会被推断。
- 在部署目录执行 `sudo python3 apm/host_snapshot.py` 读取当前默认网卡、网关、容器名称与前端端口映射。需要 Linux、iproute2 和 Docker Compose。宿主机变更后重新执行。应用不需要挂载 Docker 套接字。
- 资产中心已有的连接与映射可直接展示。物理链路缺失时请在资产中心核实并维护关系。需要 log.view、asset.view 权限；当前告警另需 alert.view。
