# MYOPS 运维平台

<p align="center">
  <strong>应用性能 · 服务拓扑 · AI 根因分析 · 自动处置 · 资产台账 · 监控报表</strong><br/>
  把「发现问题 → 定位根因 → 处置闭环 → 复盘沉淀」收进一个界面
</p>

<p align="center">
  <img alt="version" src="https://img.shields.io/badge/version-0.7.0-blue" />
  <img alt="python" src="https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white" />
  <img alt="fastapi" src="https://img.shields.io/badge/FastAPI-async-009688?logo=fastapi&logoColor=white" />
  <img alt="vue" src="https://img.shields.io/badge/Vue-3-42B883?logo=vuedotjs&logoColor=white" />
  <img alt="docker" src="https://img.shields.io/badge/Deploy-Docker%20Compose-2496ED?logo=docker&logoColor=white" />
  <img alt="license" src="https://img.shields.io/badge/License-MPL--2.0-green" />
</p>

---

## 这是什么

MYOPS 是一个**面向中小规模基础设施的自建运维平台**。它不替代 Zabbix，而是站在监控系统之上补齐运维最耗时的那一段：告警进来之后，自动把**指标趋势、相关日志、虚拟机归属、资产台账**汇聚成上下文，交给大模型做根因分析，产出可沉淀的分析报告并推送到 IM；需要动手时，通过**白名单 Runbook** 在人工确认后执行处置。

典型使用场景：

- **夜班收到一条 CPU 打满告警**：平台自动拉取告警前后 30 分钟指标 + 主机日志 + 同机其他告警，AI 给出「根因 / 证据链 / 影响面 / 处置建议 / 预防措施」，并推送到飞书群；
- **月初要做资源盘点**：直接在「报表中心」导出全量主机运行分析（Excel / HTML / PDF），或生成 Zabbix 告警周报；
- **想知道某台机器归谁、跑什么**：资产中心按 IP / 主机名反查，VEOPS 模式将监控对象关联到已建档资产；
- **变更窗口被告警刷屏**：在告警工作台批量确认，报表与大屏统计不受干扰。

**技术底座**：Python 3.11 + FastAPI（全异步）+ SQLAlchemy 2.0；Vue 3 + Vite + Element Plus + ECharts；SQLite 零配置起步，可一键切 PostgreSQL；Docker Compose 单机部署。

---

## 用户与角色

超级管理员进入「系统管理 → 用户与权限」。在「角色管理」新增角色或复制已有角色，填写唯一名称和编码，按组勾选权限。编码为 2 至 32 位小写字母、数字或下划线，以字母开头，保存后固定。内置模板只读。基础告警、资产、日志、知识库查看权限保留，用户管理权限不可复制。

在「用户管理」新建或编辑账号时选择角色，再通过「权限设置」配置个人菜单、模型和主机。角色管理中的关联用户包含停用账号。修改自定义角色影响全部关联用户，后端在下次请求校验，刷新页面更新菜单。复制不迁移用户及个人授权。

## 统一权限设置

用户列表按账号显示可选菜单数、资产模型数和监控范围。打开权限设置，可在菜单权限、资产权限、监控资源、告警通知间切换。复制其他账号配置只会填写草稿，保留目标角色。打开权限预览核对后保存，若其他管理员已修改，请重新打开。确认告警和关闭告警可分别控制；旧配置沿用原开关。告警通知仅配置限定主机的工作台站内提醒。

限定主机后，在「菜单权限」勾选所需页面并保存。全局与限定模式分别记忆四项菜单，首次限定时默认关闭。安全情报的授权在两种模式下共用。受限模式提供授权主机的 AI 报告、单机近一小时 APM 调用摘要、按 IP 唯一匹配的虚拟机和告警汇总，不开放全局拓扑、全局导出或全局接口。我的告警内的 APM 摘要开关单独生效。

## 菜单授权

超级管理员在「系统管理 → 用户与权限」找到本地或 AD 账号，点击「权限设置 → 菜单权限」，勾选并保存。用户刷新页面后更新导航和快捷搜索，后端从下一次请求开始检查授权。

- 安全情报需单独勾选，同时控制首页和我的告警中的晨检卡片。超级管理员始终可访问。
- AI 分析报告、应用性能与服务拓扑、虚拟化监控、报表中心默认沿用角色和资源范围，可按人关闭。「恢复菜单默认值」后需保存才生效。
- 公共菜单保留资产中心、日志中心和运维知识库。资产模型、主机范围、告警处置及系统管理继续使用原有权限。菜单授权控制对应页面及专属接口，其他页面中的关联业务数据仍按该页面原有权限展示。

## 安全情报晨检

运维首页和我的告警提供 CISA KEV 重点摘要。在「安全情报」查看历史和保存个人处理进度，管理员可调整同步间隔及 AI 翻译开关。详见 [安全情报晨检指南](docs/security-intel.md)。

## 从告警定位到接口

从「告警工作台」选择主机，查看告警发生时的应用调用证据。先看失败次数和 P95，再点击调用查看样本时间与链路编号。业务范围、责任人和维护窗口仍在拓扑下方。没有应用数据时，先查看资产依赖。工作台近一小时的服务摘要和详情中的事件时间窗可能不同。


从「应用性能 → 服务拓扑」点击服务缩略图，沿着网段、宿主机、容器和应用调用检查故障。点击节点或连线查看数据来源、耗时与失败记录。查看基础设施需要资产查看权限，告警详情另需告警查看权限。


在「应用性能 → 监控对象」选择 HTTP 拨测或 OpenTelemetry 链路上报，绑定 Zabbix 主机。打开告警详情，可以对照同一时段的慢接口、数据库调用、主机指标和 OpenObserve 日志。报告保留调用次数、失败次数、P95 与样本链路编号。

[查看接入与升级说明](apm/README.md) · [更新记录](CHANGELOG.md)

## 资源授权

1. 超级管理员打开「用户与权限 → 权限设置 → 监控资源」，选择账号。也可点击「从 Zabbix 导入建议」预填草稿。
2. 选择主机组、额外主机或「全部服务器」。多个条件取并集，服务器按 Windows / Linux 的 Zabbix Agent 模板识别。主机组成员随 Zabbix 的当前配置变化。
3. 核对匹配清单，设置告警处置、APM 摘要和站内提醒等级，点击「保存全部权限」。例如，选择 SQL Databases 组会包含组内主机的数据库告警和操作系统告警。
4. 受限用户登录后进入主界面。有告警查看权限时默认进入「我的告警」，否则进入资产台账。选择主机可查看资源使用率及近一小时 APM 摘要。原有微信通知继续由 Zabbix 发送。

**权限边界**：所有登录用户均有资产中心、日志中心和知识库入口。超级管理员在「用户与权限 → 权限设置 → 资产权限」逐项或整组配置台账模型。台账默认进入首个已授权模型。拖动菜单右边缘或资产详情左边缘可调整宽度，双击恢复默认。普通账号默认无模型授权，只读允许查看和导出，读写可维护资产，访客权限上限为只读。「服务器」对应计算机组当前四个模型，新增模型需另行授权。主机范围用于我的告警和关联 APM，不过滤这三个共享模块。编辑、审核和 AI 分析仍检查角色权限，受限账号的 IP 管理为只读。角色决定操作上限。空范围不授权任何主机，「沿用角色全局范围」则恢复原角色的全局权限。Zabbix 不可用时无法加载授权资源，不会回退到全量数据。

[本次功能更新](CHANGELOG.md)

## 日志 AI 分析

在「日志中心 → 日志分析」选择日志类型、主机和时间范围，点击「AI 分析」。右侧面板展示任务阶段和用时。关闭面板或刷新后，可通过「分析历史」查看最近 30 次任务、失败原因和已生成的报告。

需要 `analysis.run` 权限。每个账号同时运行一个后台任务，最多等待 4 分钟。重新分析使用原筛选条件并再次调用模型。查看历史和下载 Markdown 不调用模型。历史只记录新版面板创建的任务。服务重启可能中断正在运行的任务，超时后可重试。

## 飞书告警模板

打开「系统管理 → 系统配置 → 通知渠道 → 飞书群机器人」。编辑标题和正文后保存。预览使用示例数据，不会向群里发消息。恢复默认模板后也需要保存。

默认标题为 `【{ip}:{status}】`。正文支持 `{alert}`、`{time}`（北京时间）、`{detail}`、`{fix}`，也可以加入 `{severity}` 和 `{host}`。详情优先显示事件发生前 5 分钟内最近一次关联采样，阈值从事件名称提取。多指标无法可靠计算时回退到运行数据、分析证据或原始描述，无数据隐藏详情行。飞书不附完整报告或跳转按钮。平台保留分析记录。

## 知识库批量删除

有知识编辑权限的用户可在运维知识库勾选当前页多条记录，点击「批量删除」并确认。删除后不再展示、匹配或同步这些条目，数据库保留历史版本。若选中记录已失效，整批取消，刷新后再选。

## 核心能力

| 能力 | 一句话说明 | 亮点 |
| --- | --- | --- |
| **应用性能** | 服务拓扑、调用耗时与健康拨测 | OTLP/HTTP、gRPC、ClickHouse 独立存储、主机关联 |
| **告警接入** | Zabbix Webhook + 60 秒定时兜底双通道 | 按 `event_id` 幂等；恢复报文不覆盖原始；去重/抑制/关联降噪 |
| **AI 根因分析** | 四家大模型降级链 | MiniMax / DeepSeek / 豆包 / 通义千问；上下文聚合；结构化报告；JSON 失败自动修复重试 |
| **自动处置** | 白名单 Runbook + 人工二次确认 | Ping / 重启 Agent / 清理临时文件 / 重启服务；全量审计落库；未配置脚本自动禁用 |
| **监控中心** | Zabbix 主机、监控项、问题查询 | 兼容 Zabbix 6.0 / 7.0 / 8.0（自动切换认证方式）；主机资源概览 |
| **报表中心** | 报表输出 + 服务器运行分析 | **Zabbix 巡检报告（HTML/打印 PDF）**；多主机运行分析（≤10 台）；Excel / HTML / PDF 导出 |
| **监控大屏** | 面向管理者的趋势大屏 | 7 天周趋势 + 24h 趋势 + 恢复率；30 秒自动刷新；深色科技风 |
| **资产中心（CMDB）** | 动态模型、服务器参数下拉与多盘编辑、详情关系图、逐层展开拓扑、机柜卡片与拖动移位、变更审计 | 用户模型授权、分组搜索、组合唯一、批量操作、Excel 导入导出、IPAM 与监控联动 |
| **IPAM** | 网段、VLAN、IP 地址管理 | 冲突检测；每日自动扫描；变更审计与网段资产关联 |
| **日志聚合** | OpenObserve 统一查询 | 日志流自动发现；字段映射可配；注入防护 |
| **安全** | 凭据加密 + 会话管控 | Fernet 加密存储；接口脱敏；JWT 黑名单；登录限流；默认密钥启动强校验 |

---

## 整体架构

```mermaid
flowchart LR
    subgraph Ext[外部系统]
        Z[Zabbix]
        VC[vCenter]
        O2[OpenObserve]
        LLM[大模型 API]
        IM[飞书 / 企业微信]
    end

    subgraph FE[前端 Vue 3]
        UI[仪表盘 / 工作台 / 大屏 / 报表 / 资产 / 工具箱]
    end

    subgraph BE[后端 FastAPI]
        API[REST API]
        SVC[业务服务层]
        AD[适配器层]
        SVC --> AD
        API --> SVC
    end

    subgraph Task[后台任务]
        T1[告警同步 60s]
        T2[IPAM 扫描 每日]
        T3[定时资产同步 可关闭]
    end

    Apps[应用探针] -->|OTLP| RX[链路接收与拨测]
    RX --> CH[(ClickHouse)]
    API --> CH
    CH --> SVC
    DB[(SQLite / PostgreSQL)]
    UI -->|JWT / Cookie| API
    AD --> Z & VC & O2 & LLM & IM
    SVC --> DB
    Task --> SVC
    Z -->|Webhook| API
```

| 层 | 职责 |
| --- | --- |
| 接入层 | Webhook 接收、定时同步、协议适配（Zabbix JSON-RPC / vCenter SOAP / OpenObserve SQL / OpenAI 兼容） |
| 业务层 | 告警降噪、上下文聚合、分析编排、处置白名单、资产与 IP 管理、报表统计 |
| 数据层 | 18 张表：告警 / 报告 / 用户 / 集成配置 / 资产 / IPAM / 处置审计 |
| 展示层 | 工作台同屏分析、趋势大屏、报表导出、资产拓扑 |

---

## 文档索引

| 文档 | 面向 | 内容 |
| --- | --- | --- |
| [设计文档](docs/01-设计文档.md) | 架构评审 / 开发 | 设计原则、模块划分、详细设计、数据模型、取舍与风险 |
| [技术文档](docs/02-技术文档.md) | 开发 / 运维 | 技术栈、工程结构、关键实现、接口规范、部署运维 |
| [功能文档](docs/03-功能文档.md) | 最终用户 | 快速开始、11 个模块操作指引、典型场景、FAQ |
| [安全情报晨检](docs/security-intel.md) | 运维 | CISA KEV 同步、中文摘要、产品关联和个人处置 |
| [资产中心使用指南](docs/cmdb-guide.md) | 管理员、运维 | 模型授权、台账、关系图、机柜操作和常见问题 |
| [旧版资产中心设计](docs/cmdb-design.md) | 开发 | 历史模型与自动发现设计 |
| [VEOPS 配置迁移](docs/CMDB-VEOPS迁移.md) | 运维 | 只读导出、预览、演练、冲突回滚及字段转换限制 |
| [部署文档](DEPLOY.md) | 运维 | 完整部署、配置顺序、备份与排障 |

---

## 功能特性

| 模块 | 能力 |
| --- | --- |
| 告警接入 | Zabbix Webhook 接收（独立 Token 校验），按 `event_id` 幂等去重；恢复报文不覆盖 problem 原始报文；定时任务每 60 秒同步当前未恢复问题到本地库；告警列表含**主机 IP**列，Webhook 自动解析 IP 字段 |
| 仪表盘 | 24 小时告警统计 + 分析成功率 + 最新告警 + 集成状态；**CPU / 内存 / 磁盘使用率 TOP5 主机**横向柱状图；**24 小时告警趋势折线**（全部 / 未恢复 / 已恢复）；主机可用性统计卡片 |
| 监控大屏 | **面向领导的 Zabbix 监控态势大屏** `/#/screen`（无侧边栏、流式自适应）；只统计一般严重及以上告警；核心区为「近 7 天告警周趋势」堆叠面积 + 级别占比环形图 + 24h 小时趋势；右侧辅助趋势：主机活跃度、告警恢复率（带 90% 目标线）、资源 TOP5 圆弧、最新告警（可点击跳转）；30 秒自动刷新 |
| 工作台 | 菜单含 **告警工作台** 与 **AI 分析报告**；告警详情同屏集成 VMware 信息、指标趋势（告警时刻 markLine）、相关日志、AI 结论、通知时间线 |
| 监控中心 | 菜单含 **Zabbix 主机 / 监控项查询 / 未恢复问题 / Vcenter**；主机概览页（主机组、Agent 可用性、CPU / 内存 / 磁盘进度条）；监控项历史(`history`)与趋势(`trend`)查询 |
| 告警中心 | 告警列表（筛选/分页/按 IP 搜索）、已恢复告警、详情（报告 / 通知记录 / VMware 联动）、单条与批量确认 |
| 报表中心 | **Zabbix 巡检报告**：实时取 Zabbix API 生成自包含 HTML 巡检报告（核心指标总览、巡检结论与风险分级、近 14 天告警堆叠趋势、未解决问题级别分布、周环比对比、严重及以上告警明细、问题 TOP10、主机可用性与采集状态、近 7 天告警明细、问题集中主机 TOP10、本周新增采集异常、维护窗口），浏览器打开即可打印/另存 PDF；**报表输出**：Zabbix 报表（告警总数 / 未恢复 / 已恢复 / 严重+灾难、每日趋势、级别分布、主机 TOP10、告警明细，最长 366 天）与 MYOPS 报表（告警接入、AI 分析、资产、IPAM、集成运行概览），均支持 **CSV 导出**（Excel 中文不乱码）；**服务器运行分析**：多主机批量查询（≤10 台，按页签展示），CPU / 内存 / 磁盘空间 / 磁盘 IO / 网络带宽 / 进程数，清洗聚合 + 异常归纳（阈值/尖峰）+ 数据缺口检测，支持 **Excel / HTML / PDF 三种导出**（Excel 含总览 + 每主机 4 Sheet；HTML/PDF 为内联 SVG 图表的排版报告） |
| 日志聚合 | OpenObserve 统一查询（日志流下拉选择、字段映射可配），输出归一化结构（时间戳/主机/来源/级别/消息）；日志流不存在时提示可用流名 |
| AI 根因分析 | MiniMax / DeepSeek / 豆包 / 通义千问 四供应商降级链；聚合告警+指标+日志上下文；结构化报告（根因/证据链/影响/处置/预防）；JSON 解析失败自动修复重试；错误透出供应商原始原因 |
| 自动处置 | **Runbook 白名单 + 人工确认**：Ping / 重启 Zabbix Agent / 清理临时文件 / 重启服务；AI 处置建议关键词推荐，生成执行计划 → 二次确认 → 调用 Zabbix `script.execute` 执行；执行记录（含操作人、目标主机、结果）落库审计；未配置脚本自动禁用 |
| 分析触发 | 告警到达按开关自动入队；界面手动/重新触发；**后台异步执行**，界面轮询状态（pending/processing/success/failed） |
| 通知推送 | 飞书 interactive 卡片 + 企业微信 markdown，支持签名校验；自动或手动推送，超长自动截断并附报告链接 |
| VMware 集成 | vCenter 虚拟机清单（电源状态 / OS / CPU / 内存 / 资源池）；**告警工作台 VMware 虚拟机信息卡片**（按主机 IP / 主机名自动匹配）；**Vcenter** 页面支持**列宽可调 + 列拖拽排序**（持久化 localStorage） |
| 资产中心（内置 CMDB） | VEOPS 模式下 Zabbix 和 vCenter 仅关联已有资产，支持自定义模型、属性、关系类型与逐层展开的双向拓扑。机柜管理支持 U 位校验和跨柜移位。资产详情可跳转 IPAM、告警、日志和同 IP 的 APM 对象。 |
| IPAM 地址管理 | VLAN CRUD（ID 1–4094 校验）、网段 CRUD（CIDR / 网关 / 用途 / VLAN / 自动扫描开关）、IP 扫描入库 + 手工登记 / 释放、**冲突检测**（MAC 重复、已登记但未在线）、**每日自动扫描**（北京时间 02:00）、变更时间线；冲突页头部红色告警条；网段卡片显示**关联资产数** |
| 安全 | 第三方凭据 Fernet 加密存储；接口脱敏；JWT 登出黑名单落库；默认密钥/口令**启动强校验**；登录滑动窗口限频；处置白名单双重拦截 |

---

## 技术栈

**后端**

| 类别 | 技术 |
| --- | --- |
| 框架 | FastAPI + Uvicorn |
| ORM | SQLAlchemy 2.0（async） |
| 数据库 | SQLite（aiosqlite）/ PostgreSQL（asyncpg） |
| 鉴权 | python-jose（JWT）+ httpOnly Cookie |
| 加密 | cryptography（Fernet） |
| HTTP 客户端 | httpx（共享连接池，按 verify_ssl 分组） |
| Zabbix 适配器 | 原生 JSON-RPC（兼容 6.0 / 7.0 / 8.0，7.0+ 自动改用 Bearer 头认证） |
| VMware 适配器 | pyvmomi |
| 测试 | pytest + pytest-asyncio + anyio |

**前端**

| 类别 | 技术 |
| --- | --- |
| 框架 | Vue 3 + Vite |
| UI | Element Plus |
| 状态 | Pinia |
| 路由 | Vue Router 4 |
| 图表 | ECharts 5 |
| HTTP | axios |
| 拖拽 | Sortable.js |

---

## 项目结构

```
.
├── backend/
│   ├── app/
│   │   ├── api/v1/          # REST 接口（auth/configs/zabbix/ipam/webhooks/alerts/reports/logs/dashboard/vmware/assets/remediations/host-runtime/report-output）
│   │   ├── core/            # config / database / security(Fernet+JWT) / exceptions / timeutil / rate_limit
│   │   ├── integrations/    # 外部适配器：zabbix / llm(4家) / logs(OpenObserve) / notify(飞书+企微) / vmware
│   │   ├── models/          # SQLAlchemy 模型（18 张表：告警/报告/用户/配置/资产/IPAM/处置审计等）
│   │   ├── schemas/         # Pydantic 请求/响应
│   │   ├── services/        # 业务逻辑（alert/alert_sync/alert_noise/analysis/llm/log/metric/notify/report/config/prompt_builder/zabbix/ipam/network_tool/vmware/asset/asset_sync/remediation/host_runtime）
│   │   └── main.py          # 应用入口（启动回收 processing 任务、清理过期黑名单、告警同步 / IPAM 扫描 / 资产同步后台循环）
│   ├── scripts/             # 运维脚本（数据迁移等）
│   ├── tests/               # pytest 单元测试（190+ 项）
│   └── Dockerfile
├── frontend/
│   ├── src/
│   │   ├── views/           # Dashboard / Screen(大屏) / Workbench / 告警 / 监控 / 日志 / 报表 / 资产 / IPAM / 设置 / VMs
│   │   │   ├── alerts/      # AlertList / AlertDetail(工作台) / ResolvedAlerts
│   │   │   ├── assets/      # AssetList / AssetType / AssetTopology / AssetChange
│   │   │   ├── monitoring/  # Hosts / Monitoring / Problems / Runtime(运行分析)
│   │   │   ├── ipam/ logs/ reports/ settings/ toolbox/ virtualization/
│   │   ├── layouts/         # MainLayout（折叠侧栏 + 响应式抽屉）
│   │   ├── stores/          # auth / theme（三态）
│   │   ├── utils/           # api（axios 拦截器+401 处理+withCredentials）/ format（级别映射与时间格式化）
│   │   └── components/      # EChart（监听 isDark 重绘）/ AlertTable（告警列表与已恢复告警共用表格）
│   ├── nginx.conf           # SPA + /api 反代（proxy_read_timeout 120s）
│   └── Dockerfile           # node22 → nginx 多阶段
├── docs/
│   ├── 01-设计文档.md       # 设计文档（架构 / 模块 / 数据 / 取舍）
│   ├── 02-技术文档.md       # 技术文档（实现 / 接口 / 部署运维）
│   ├── 03-功能文档.md       # 功能文档（面向用户的操作指引）
│   └── cmdb-design.md       # 资产中心（CMDB）详细设计
├── .env.example             # 环境变量模板（含默认密钥强校验说明）
├── docker-compose.yml       # 一键部署（含可选 postgres / logs profile）
├── LICENSE                  # Mozilla Public License 2.0
└── DEPLOY.md                # 详细部署与运维指引
```

---

## 快速开始

### Docker Compose（推荐）

```bash
git clone https://github.com/moyuwang110/MyOPS.git
cd MyOPS
cp .env.example .env
# 编辑 .env，必须修改以下三项（REQUIRE_SECURE_SECRETS=true 时未修改会拒绝启动）：
#   ADMIN_PASSWORD   管理员初始密码
#   JWT_SECRET_KEY   openssl rand -hex 32
#   FERNET_KEY       python -c "from cryptography.fernet import Fernet;print(Fernet.generate_key().decode())"
# 先将示例 IP 换为本机内网地址。若需远程接入，在 .env 设置相同的 APM_BIND
sudo bash apm/prepare.sh 192.0.2.10
docker compose up -d --build
```

访问 `http://<服务器IP>:8080`，使用 `admin` 与 `.env` 中的密码登录。启用 AD 后，域用户可在同一页面输入域账号和密码。重复登录沿用已有域用户角色，域账号与本地账号同名时需联系管理员处理。

内置日志平台 OpenObserve（默认端口 5080，账号密码可用 `ZO_ROOT_USER_EMAIL` / `ZO_ROOT_USER_PASSWORD` 覆盖），随主服务一并启动，无需额外命令：

```bash
docker compose up -d
```

启动后在「系统配置 → 日志平台」新增 OpenObserve，填写地址（容器内为 `http://openobserve:5080`）、组织、日志流与只读账号即可查询。

> 完整配置顺序、PostgreSQL 切换、本地开发、运维说明见 [DEPLOY.md](./DEPLOY.md)。

### 本地开发

```bash
# 后端
cd backend
python3.11 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest                  # 190+ passed
.venv/bin/python -m uvicorn app.main:app --reload --port 8010

# 前端
cd frontend
npm install
npm run dev                                  # http://localhost:5173，自动代理 /api → 8010
npm run build
```

---

## API 一览

所有业务接口（除登录与 Zabbix Webhook 外）均需在请求头携带 `Authorization: Bearer <JWT>`；0.2.0 起也支持 httpOnly Cookie 鉴权。基础路径 `/api/v1`。

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/auth/login` | 用户登录，返回 JWT + 设置 httpOnly Cookie |
| GET | `/auth/me` | 当前登录用户 |
| POST | `/auth/logout` | 退出登录（令牌入黑名单 + 清除 Cookie） |
| PUT | `/auth/profile` | 修改管理员用户名与头像 |
| PUT | `/auth/password` | 修改管理员密码（需验证原密码） |
| GET/POST/PUT/DELETE | `/configs` | 集成配置 CRUD（密钥加密+脱敏） |
| GET/PUT | `/configs/system` | 系统设置（自动分析开关、取数窗口、日志关键词、自动推送渠道） |
| GET | `/zabbix/hosts` `/zabbix/hosts-overview` `/zabbix/items` `/zabbix/history` `/zabbix/trend` `/zabbix/problems` | Zabbix 监控数据查询；`hosts-overview` 含主机组、Agent 可用性、CPU / 内存 / 磁盘使用率 |
| POST | `/webhooks/zabbix` | 接收 Zabbix 告警报文（独立 Token，不走 JWT） |
| GET | `/alerts` `/alerts/{id}` | 告警列表（筛选/分页/按 IP 搜索）、详情（含报告/通知记录/VMware 联动） |
| POST | `/alerts/{id}/analyze` | 手动触发/重新分析（后台异步，返回 `queued`，可选 `agent_id`） |
| POST | `/alerts/{id}/acknowledge` | 确认（忽略）单条告警 |
| POST | `/alerts/acknowledge-batch` | 批量确认告警 |
| GET | `/alerts/{id}/vmware` | 告警关联 VMware 虚拟机信息（按 host_ip / host 匹配 vCenter VM） |
| GET | `/reports` `/reports/{id}` `/reports/{id}/export` | 报告列表（支持时间/级别/关键词筛选）、详情、Markdown 导出 |
| POST | `/reports/{id}/notify` | 手动推送报告到通知渠道 |
| GET | `/report-output/zabbix` `/report-output/zabbix/export` | Zabbix 报表（自定义 `start`/`end`，最长 366 天）与 CSV 导出 |
| GET | `/report-output/zabbix/inspection` | **Zabbix 巡检报告**（实时取数，自包含 HTML；`download=1` 下载） |
| GET | `/report-output/itops` `/report-output/itops/export` | MYOPS 运维报表与 CSV 导出 |
| GET | `/logs/platforms` `/logs/query` | 已启用日志平台列表、统一日志查询 |
| GET | `/dashboard/summary` | 24h 告警统计、分析成功率、集成状态、**24h 告警趋势**（每小时 total/problem/resolved） |
| GET | `/dashboard/host-usage` | **主机资源 TOP5**（CPU / 内存 / 磁盘使用率 + 主机可用性统计） |
| GET/POST/PUT/DELETE | `/ipam/vlans` | VLAN CRUD |
| GET/POST/PUT/DELETE | `/ipam/subnets` | 网段 CRUD；`POST /subnets/{id}/scan` 立即扫描 |
| GET | `/ipam/addresses` | 网段内 IP 地址列表（支持状态 / 关键词 / 仅冲突筛选） |
| POST | `/ipam/addresses/assign` | 手工登记 / 分配 IP |
| POST | `/ipam/addresses/{id}/release` | 释放手工登记 |
| GET | `/ipam/conflicts` | 冲突 IP 地址列表 |
| GET | `/ipam/changelogs` | IP 变更记录（分页） |
| GET | `/vmware/vms` | vCenter 虚拟机清单 |
| GET/POST/PUT/DELETE | `/assets/types` | CI 类型 CRUD（内置类型不可删，有实例的自定义类型不可删） |
| GET/POST | `/assets/types/{id}/attributes` | 属性定义列表 / 新增属性（每类最多 10 个人工自定义属性） |
| PUT/DELETE | `/assets/attributes/{id}` | 修改 / 删除属性定义 |
| GET/POST | `/assets/instances` | CI 实例列表（类型 / 关键字 / 状态 / 责任人 / 业务系统 / 环境 / 标签 / 网段 CIDR 筛选 + 分页）、新建 |
| GET/PUT/DELETE | `/assets/instances/{id}` | 实例详情 / 编辑（字段级 diff 写审计）/ 软删除 |
| POST | `/assets/instances/{id}/restore` | 恢复已删除实例 |
| POST | `/assets/instances/bulk` | 批量修改实例字段 |
| GET | `/assets/lookup` | 按 IP / 主机名反查资产（带匹配方式与匹配度） |
| GET | `/assets/instances/{id}/relations` | 某资产的全部关系（区分入向 / 出向） |
| POST/DELETE | `/assets/relations` `/assets/relations/{id}` | 建立 / 删除关系 |
| POST | `/assets/relations/{id}/adopt` | 推断关系转为人工确认 |
| GET | `/assets/graph` | 关系拓扑图（`root_id` + `depth` 1~5，direction 可选 both、in、out，上限 200 节点） |
| POST | `/assets/sync` | 超级管理员手动同步监控对象（`source` = all / zabbix / vcenter） |
| GET/PUT | `/users/{uid}/asset-access` | 读取或整体替换用户的模型授权 |
| POST | `/assets/instances/bulk-delete` | 批量软删除可写资产 |
| GET/POST | `/assets/dcim/racks` | 查询机柜及占用情况、创建机柜 |
| PUT/DELETE | `/assets/dcim/devices/{cid}` | 上架、移位或下架设备 |
| GET | `/assets/stats` | 资产统计（各类型数量、状态分布、失联数、待确认关系数） |
| GET | `/assets/subnet-assets` | 各 IPAM 网段内的资产数量 |
| GET | `/assets/changes` | 按权限查看变更记录（分页 + 关键字 / 动作 / 操作人筛选） |
| GET | `/assets/export` `POST /assets/import` | 资产导出 / 导入（CSV、XLSX，按类型分流、幂等回填） |
| GET | `/host-runtime/analysis` | 服务器运行分析（`host_ids` 多主机 ≤10、任意起止时间；返回指标聚合 / 异常归纳 / 数据缺口） |
| GET | `/host-runtime/export` | 运行分析导出（`format=xlsx|html|pdf`） |
| GET | `/remediations/runbooks` | 处置 Runbook 白名单（含 Zabbix 脚本可用性） |
| POST | `/remediations/plans` | 基于告警生成处置计划（不执行） |
| POST | `/remediations/plans/{id}/execute` | 二次确认后执行处置（校验告警未恢复 / 主机存在 / 不重复执行） |
| GET | `/remediations/actions` | 处置执行记录（审计） |
| GET | `/logs/streams` | OpenObserve 可用日志流列表 |
| POST | `/network-tools/scan` | 地址扫描（仅私网、单次 ≤/24） |
| GET | `/health` `/healthz` | 健康检查 |

> 接口完整结构可在本地以 `ENABLE_DOCS=true` 启动后访问 `/docs`（Swagger UI）。生产模板默认 `ENABLE_DOCS=false`。

---

## 分析工作流

```
Zabbix 告警 Webhook
        │
        ▼
  幂等入库（按 event_id 去重，同时解析 host_ip）
        │
        ├── auto_analysis=true ──► 后台异步 submit_analysis
        └── auto_analysis=false ─► 等待界面手动触发
                                         │
                                         ▼
                          ┌───────────────────────────────┐
                          │  1. 指标上下文（Zabbix 历史/趋势）│
                          │  2. 日志上下文（OpenObserve 归一化检索）│
                          │  3. VMware 虚拟机信息（如已配置） │
                          │  4. LLM 根因分析（主供应商→降级） │
                          │  5. 结构化报告落库 + Markdown    │
                          └───────────────────────────────┘
                                         │
                        ┌────────────────┴────────────────┐
                        ▼                                 ▼
                  分析成功 (success)                 分析失败 (failed，可重试)
                        │
                        ▼
              auto_notify_channels 已配置 ──► 飞书/企微推送卡片
```

- 主供应商超时/失败时按优先级自动降级到备用供应商；全部失败置 `failed` 并保留错误信息。
- LLM 返回的 JSON 解析失败时自动发起一次修复重试。
- 服务重启时会把上次崩溃停留在 `processing` 的告警重置为 `pending`，避免永久卡死。

---

## IPAM 工作流

```
创建 VLAN（可选）
        │
        ▼
创建网段（CIDR + 网关 + 自动扫描开关）
        │
        ├─► 立即扫描 ─► 调用 network_tool_service.scan_addresses
        │                  │
        │                  ▼
        │              IP 地址入库（自动状态：used/free/unknown）
        │                  │
        │                  ├─► _detect_conflicts（MAC 重复 / 已登记但未在线）
        │                  └─► refresh_subnet_stats（统计缓存更新）
        │
        └─► 每日 02:00 自动扫描（启用 auto_scan 的网段）

手工登记 IP
        │
        ▼
  addresses/assign（指定责任人/用途/备注）
        │
        ├─► source = manual
        ├─► 扫描若发现在线 → status = used（覆盖 reserved）
        └─► 扫描若未发现在线 → status = free，_detect_conflicts 标记冲突
```

---

## 资产中心工作流

1. 按 [VEOPS 配置迁移](docs/CMDB-VEOPS迁移.md) 预览并导入模型配置，另行导入或新建资产。
2. 在「用户与权限」配置模型授权。普通用户默认无模型访问权，进入台账后按授权范围选择模型。
3. 从资产详情逐层展开上下游关系，在机柜卡片中查看设备位置。操作说明见 [资产中心使用指南](docs/cmdb-guide.md)。
4. VEOPS 模式下，Zabbix 和 vCenter 同步只关联已有资产。未匹配或匹配到多个候选的对象需要人工确认。定时同步由后端环境变量控制。

---

## 安全说明

- **凭据加密**：所有第三方平台的 api_key/token/webhook_url/sign_secret 以 Fernet 对称加密存储（密文前缀 `enc:v1:`）；接口返回时统一脱敏（`******` 或 `scheme://host/******`），脱敏值回传视为"未修改"沿用旧密文。
- **默认密钥强校验**：`REQUIRE_SECURE_SECRETS=true`（`.env.example` 默认开启）时，若 `ADMIN_PASSWORD` / `JWT_SECRET_KEY` / `FERNET_KEY` 仍为内置默认值则**拒绝启动**。
- **登出黑名单落库**：JWT 登出后 jti 写入 `revoked_tokens` 表（带过期时间），重启/多副本均有效；过期记录服务启动时自动清理。
- **CORS**：`CORS_ORIGINS=*` 时自动关闭 `allow_credentials`，避免浏览器拒绝。
- **登录限流**：Sliding Window，每 IP 每分钟最多 5 次登录尝试，超限返回 429。
- **Webhook 独立鉴权**：Zabbix Webhook 走 `X-Webhook-Token` / `?token=` 鉴权，不走 JWT，与业务接口隔离。

---

## 验证

安装依赖后，在项目根目录分别运行以下命令。后端测试使用隔离测试库。

```sh
(cd backend && python -m pytest)
(cd frontend && node --test tests/*.test.mjs && npm run build)
```

---

## 配置项速查

见 [.env.example](./.env.example)。关键项：

| 变量 | 说明 | 默认 |
| --- | --- | --- |
| `ADMIN_PASSWORD` | 管理员初始口令 | `ChangeMe_2026!`（强校验下必须改） |
| `JWT_SECRET_KEY` | JWT 签名密钥 | 内置默认（强校验下必须改） |
| `FERNET_KEY` | 第三方凭据加密密钥 | 内置默认（强校验下必须改） |
| `ZABBIX_WEBHOOK_TOKEN` | Webhook 校验 Token | 空（不校验） |
| `DATABASE_URL` | 数据库连接串 | SQLite |
| `REQUIRE_SECURE_SECRETS` | 启动强校验默认密钥 | `true` |
| `ENABLE_DOCS` | 是否开启 `/docs` | `false` |
| `CORS_ORIGINS` | 跨域来源 | `*` |
| `ANALYSIS_AUTO_ENABLED` | 告警到达自动分析 | `true` |
| `ANALYSIS_BEFORE_MINUTES` / `ANALYSIS_AFTER_MINUTES` | 指标/日志取数窗口 | 30 / 10 |
| `COOKIE_SECURE` | 登录 Cookie 是否加 Secure | `false`（HTTP 反代下保持 false） |
| `MYOPS_MODEL_PROFILE` | 设为 `veops` 启用 VEOPS 模式 | 未指定时按已有模型判断 |
| `MYOPS_ASSET_AUTO_SYNC` | 资产定时同步开关 | `true` |
| `ALERT_SYNC_INTERVAL` | Zabbix 告警定时同步间隔（秒） | `60`（代码常量，非 env） |

---

## 许可

**Mozilla Public License 2.0（MPL-2.0）**。详见 [LICENSE](./LICENSE)。

本项目源代码在 MPL-2.0 条款下提供，可自由使用、修改与分发。若分发可执行形式，需同时提供对应源码形式。
