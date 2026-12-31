# VEOPS 配置迁移

在 VEOPS Docker 主机使用 Python 3 运行 backend/scripts/export_veops_config.py。脚本从 cmdb-db 开启只读事务。使用私有临时目录，执行 umask 077 后把标准输出重定向到 config.json。快照包含内部模型和静态枚举，不要提交 Git。将快照传至 MYOPS 后端受限目录。

在安装项目依赖的 backend 目录执行以下命令。

```sh
export PYTHONPATH=.
python scripts/migrate_veops.py config.json --catalog
python scripts/migrate_veops.py config.json --rehearse --seed-target
```

第一条命令列出分组、模型、属性、关系和警告。第二条仅读取目标模型编码与名称，在 SQLite 内存库演练写入、重放和冲突回滚。省略 --seed-target 可完全离线演练。

目标库需先完成 M02、M03、M05 的表结构升级。无参数预览会在目标库事务内写入并回滚，PostgreSQL 序列可能前进。确认备份、预览和差异后才使用 --apply。

```sh
python scripts/migrate_veops.py config.json
python scripts/migrate_veops.py config.json --apply
```

created 为拟新增数量，committed 表示是否提交。发现冲突整批回滚并返回 2。仅补缺，不覆盖或清除本地配置，重复执行前不要更改源编码。导入后按 system:veops-import 查询变更记录。验收后删除快照。

## 2026-12-30 现网样本
- 排除 IPAM 模型及相关关系、密码字段、实例数据、权限和发现配置。Exception 原本未分组。父模型属性展开为子模型独立定义。
- 编码添加 ve_ 前缀，关系使用 ve_rel_ 加原始编号。两个数据中心以及域名、人员、部门使用编码后缀区分名称，避免按名称导入资产时匹配错误。
- 47 处列表或引用降级为 JSON 或文本。10 处枚举无静态选项，20 条关系仅导入定义，不执行属性自动匹配。各类警告可能重叠。用 --catalog 逐项确认。
- 本版只迁移配置。自定义模型支持 256 个人工属性，内置模型保留原限制。

## 2026-12-30 旧模型退役后的运行方式

现网 MYOPS_MODEL_PROFILE=veops，MYOPS_ASSET_AUTO_SYNC=false。启动与手动同步不播种旧模型，不要执行旧版 import_oneops.py。后续配置导入仍使用 migrate_veops.py，新增源模型时同步维护 app/services/model_mapping.py。

在资产台账的类型与属性页打开模型映射。源编码与字段规则由后端维护，监控关联页用于确认已有主机。Zabbix 可关联物理机、飞力服务器和运行网或办公网虚拟机。vCenter 只关联后两类。物理机读取 private_ip，飞力服务器读取 ip，虚拟机读取 vserver_ip，数据库读取 db_ip 或 hostip，应用模块读取 app_IP，两个网络映射模型读取 vserver_ip。监控同步仅更新关联和同步时间，不自动建档或改写人工属性。未有资产前不需要启动同步。

人员、部门、域名已恢复原名，两个数据中心仍保留区分后缀。scripts/retire_models.py 仅适用于对应七个内置模型为空且目标配置完整的环境。默认回滚预览，显式 --apply 才提交。
