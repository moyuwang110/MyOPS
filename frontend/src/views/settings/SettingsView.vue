<template>
  <div class="page-container">
    <h2 class="page-title">系统配置</h2>
    <el-alert v-if="!canEditConfig" type="warning" :closable="false" style="margin-bottom:12px"
              title="当前角色仅可查看配置，无修改权限。" />
    <div class="config-layout">
      <nav class="config-nav" aria-label="配置分类">
        <section v-for="group in configGroups" :key="group.label">
          <h3>{{ group.label }}</h3>
          <router-link v-for="item in group.items" :key="item.key" :to="'/settings/' + item.key"
                       :class="{ selected: activeTab === item.key }">{{ item.label }}</router-link>
        </section>
      </nav>
      <el-card shadow="never" class="config-panel">
        <template #header>
          <div class="card-header-flex">
            <span>{{ currentConfig.label }}</span>
            <span class="text-muted">{{ currentConfig.hint }}</span>
          </div>
        </template>
        <!-- Zabbix -->
        <section v-show="activeTab === 'zabbix'">
          <el-form :disabled="!canEditConfig" :model="forms.zabbix" label-width="120px" class="cfg-form" v-loading="loading">
            <el-form-item label="服务地址">
              <el-input v-model="forms.zabbix.url" placeholder="http://zabbix.example.com/api_jsonrpc.php" />
            </el-form-item>
            <el-form-item label="API Token">
              <el-input v-model="forms.zabbix.api_token" type="password" show-password
                        placeholder="Zabbix 6.4+ 推荐 API Token；不修改请保持掩码" />
            </el-form-item>
            <el-form-item label="用户名">
              <el-input v-model="forms.zabbix.username" placeholder="或使用用户名/密码（与 Token 二选一）" />
            </el-form-item>
            <el-form-item label="密码">
              <el-input v-model="forms.zabbix.password" type="password" show-password
                        placeholder="不修改请保持掩码" />
            </el-form-item>
            <el-form-item label="校验证书">
              <el-switch v-model="forms.zabbix.verify_ssl" />
            </el-form-item>
            <el-form-item label="启用">
              <el-switch v-model="forms.zabbix.enabled" />
            </el-form-item>
            <el-form-item v-if="canEditConfig" class="config-actions">
              <el-button type="primary" :loading="saving" @click="save('zabbix', 'zabbix')">保存</el-button>
              <el-button :loading="testing" :disabled="!ids.zabbix" @click="test('zabbix')">连通性测试</el-button>
              <el-tag v-if="resultOf('zabbix')" :type="resultOf('zabbix').ok ? 'success' : 'danger'" style="margin-left:10px">
                {{ resultOf('zabbix').message }}
              </el-tag>
            </el-form-item>
          </el-form>
          <el-alert type="info" :closable="false"
                    title="告警 Webhook 接收地址：/api/v1/webhooks/zabbix，请求头 X-Webhook-Token 或查询参数 ?token=，在 Zabbix 动作/媒介中配置。" />
        </section>

        <!-- 大模型 -->
        <section v-show="activeTab === 'llm'">
          <el-alert type="info" :closable="false" style="margin-bottom:12px"
                    title="只需填入「订阅 Key」即可使用（支持普通 API Key 与 Token Plan 套餐订阅 Key）；Base URL 与模型已按供应商预填，通常无需修改。可启用多家构成降级链：默认供应商优先，其余按优先级数字升序兜底。" />
          <el-row :gutter="14">
            <el-col v-for="p in llmProviders" :key="p.key" :xs="24" :xl="12">
              <el-card class="provider-card" shadow="hover">
                <template #header>
                  <div class="provider-head">
                    <b>{{ p.label }}</b>
                    <span class="mono text-muted">{{ p.key }}</span>
                  </div>
                </template>
                <el-form :disabled="!canEditConfig" :model="forms.llm[p.key]" label-width="86px" size="small">
                  <el-form-item label="名称"><el-input v-model="forms.llm[p.key].name" /></el-form-item>
                  <el-form-item label="订阅 Key">
                    <el-input v-model="forms.llm[p.key].api_key" type="password" show-password
                              placeholder="粘贴 API Key 或 Token Plan 订阅 Key；不修改请保持掩码" />
                    <div class="form-tip">支持普通 API Key 与 Token Plan 套餐订阅 Key，在 {{ p.label }} 控制台创建，以 sk- 开头</div>
                  </el-form-item>
                  <el-form-item label="Base URL">
                    <el-input v-model="forms.llm[p.key].base_url" />
                    <div class="form-tip">已按 {{ p.label }} 预填，通常无需修改</div>
                  </el-form-item>
                  <el-form-item label="模型">
                    <el-input v-model="forms.llm[p.key].model" />
                    <div class="form-tip">已预填默认模型，可按需更换</div>
                  </el-form-item>
                  <el-form-item label="温度">
                    <el-input-number v-model="forms.llm[p.key].temperature" :min="0" :max="2" :step="0.1" />
                  </el-form-item>
                  <el-form-item label="优先级">
                    <el-input-number v-model="forms.llm[p.key].priority" :min="1" :max="999" />
                  </el-form-item>
                  <el-form-item label="设为默认">
                    <el-switch v-model="forms.llm[p.key].is_default" />
                  </el-form-item>
                  <el-form-item label="启用">
                    <el-switch v-model="forms.llm[p.key].enabled" />
                  </el-form-item>
                  <el-form-item v-if="canEditConfig" class="config-actions">
                    <el-button type="primary" :loading="saving" @click="save('llm', p.key)">保存</el-button>
                    <el-button :loading="testing" :disabled="!ids.llm[p.key]" @click="test('llm', p.key)">连通测试</el-button>
                    <el-button type="danger" plain :disabled="!ids.llm[p.key]" @click="remove('llm', p.key)">删除</el-button>
                  </el-form-item>
                  <el-tag v-if="resultOf('llm', p.key)" size="small"
                          :type="resultOf('llm', p.key).ok ? 'success' : 'danger'">
                    {{ resultOf('llm', p.key).message }}
                  </el-tag>
                </el-form>
              </el-card>
            </el-col>
          </el-row>
        </section>

        <!-- 日志平台 -->
        <section v-show="activeTab === 'logs'">
          <el-row :gutter="14">
            <el-col v-for="p in logProviders" :key="p.key" :xs="24" :xl="12">
              <el-card class="provider-card" shadow="hover">
                <template #header><b>{{ p.label }} <span class="mono text-muted" style="font-weight:400">{{ p.key }}</span></b></template>
                <el-form :disabled="!canEditConfig" :model="forms.logs[p.key]" label-width="92px" size="small">
                  <el-form-item label="地址"><el-input v-model="forms.logs[p.key].url" :placeholder="p.urlPlaceholder" /></el-form-item>
                  <el-form-item label="组织"><el-input v-model="forms.logs[p.key].org" placeholder="default" /></el-form-item>
                  <el-form-item label="日志流">
                    <div class="stream-row">
                      <el-select v-model="forms.logs[p.key].stream" filterable allow-create
                                 default-first-option clearable placeholder="选择或输入日志流" style="flex:1">
                        <el-option v-for="s in o2Streams" :key="s" :label="s" :value="s" />
                      </el-select>
                      <el-button :disabled="!ids.logs[p.key]"
                                 :loading="loadingStreams" @click="loadStreams(p.key)">加载</el-button>
                    </div>
                    <div class="form-tip">「加载」会先保存当前配置，再读取该组织下的日志流</div>
                  </el-form-item>
                  <el-form-item label="用户名"><el-input v-model="forms.logs[p.key].username" placeholder="只读账号邮箱" /></el-form-item>
                  <el-form-item label="密码"><el-input v-model="forms.logs[p.key].password" type="password" show-password /></el-form-item>
                  <el-form-item label="主机字段"><el-input v-model="forms.logs[p.key].host_field" placeholder="host" /></el-form-item>
                  <el-form-item label="消息字段"><el-input v-model="forms.logs[p.key].message_field" placeholder="message（填 __all__ 检索全部字段）" /></el-form-item>
                  <el-form-item label="级别字段"><el-input v-model="forms.logs[p.key].level_field" placeholder="level" /></el-form-item>
                  <el-form-item label="来源字段"><el-input v-model="forms.logs[p.key].source_field" placeholder="service" /></el-form-item>
                  <div class="form-tip">
                    OTLP 默认字段：host / message / level / service；Windows 事件流常见：host_name / body_message / body_rendering_info_level / body_channel
                  </div>
                  <el-form-item label="校验证书"><el-switch v-model="forms.logs[p.key].verify_ssl" /></el-form-item>
                  <el-form-item label="启用"><el-switch v-model="forms.logs[p.key].enabled" /></el-form-item>
                  <el-form-item v-if="canEditConfig" class="config-actions">
                    <el-button type="primary" :loading="saving" @click="save('logs', p.key)">保存</el-button>
                    <el-button :loading="testing" :disabled="!ids.logs[p.key]" @click="test('logs', p.key)">连通性测试</el-button>
                    <el-button type="danger" plain :disabled="!ids.logs[p.key]" @click="remove('logs', p.key)">删除</el-button>
                  </el-form-item>
                  <el-tag v-if="resultOf('logs', p.key)" size="small"
                          :type="resultOf('logs', p.key).ok ? 'success' : 'danger'">
                    {{ resultOf('logs', p.key).message }}
                  </el-tag>
                </el-form>
              </el-card>
            </el-col>
          </el-row>
        </section>

        <!-- VMware vCenter -->
        <section v-show="activeTab === 'vmware'">
          <el-row :gutter="14">
            <el-col :xs="24" :xl="12">
              <el-card class="provider-card" shadow="hover">
                <template #header><b>vCenter Server <span class="mono text-muted" style="font-weight:400">vcenter</span></b></template>
                <el-form :disabled="!canEditConfig" :model="forms.vmware.vcenter" label-width="100px" size="small">
                  <el-form-item label="服务地址">
                    <el-input v-model="forms.vmware.vcenter.host" placeholder="vcenter.example.com 或 IP" />
                  </el-form-item>
                  <el-form-item label="端口">
                    <el-input-number v-model="forms.vmware.vcenter.port" :min="1" :max="65535" />
                  </el-form-item>
                  <el-form-item label="用户名">
                    <el-input v-model="forms.vmware.vcenter.username" placeholder="administrator@vsphere.local" />
                  </el-form-item>
                  <el-form-item label="密码">
                    <el-input v-model="forms.vmware.vcenter.password" type="password" show-password
                              placeholder="不修改请保持掩码" />
                  </el-form-item>
                  <el-form-item label="校验证书">
                    <el-switch v-model="forms.vmware.vcenter.verify_ssl" />
                  </el-form-item>
                  <el-form-item label="启用">
                    <el-switch v-model="forms.vmware.vcenter.enabled" />
                  </el-form-item>
                  <el-form-item v-if="canEditConfig" class="config-actions">
                    <el-button type="primary" :loading="saving" @click="save('vmware', 'vcenter')">保存</el-button>
                    <el-button :loading="testing" :disabled="!ids.vmware.vcenter" @click="test('vmware', 'vcenter')">连通性测试</el-button>
                    <el-button type="danger" plain :disabled="!ids.vmware.vcenter" @click="remove('vmware', 'vcenter')">删除</el-button>
                  </el-form-item>
                  <el-tag v-if="resultOf('vmware', 'vcenter')" size="small"
                          :type="resultOf('vmware', 'vcenter').ok ? 'success' : 'danger'">
                    {{ resultOf('vmware', 'vcenter').message }}
                  </el-tag>
                </el-form>
              </el-card>
            </el-col>
          </el-row>
        </section>

        <!-- 通知渠道 -->
        <section v-show="activeTab === 'notify'">
          <el-row :gutter="14">
            <el-col v-for="p in notifyProviders" :key="p.key" :xs="24" :xl="12">
              <el-card class="provider-card" shadow="hover">
                <template #header><b>{{ p.label }} <span class="mono text-muted" style="font-weight:400">{{ p.key }}</span></b></template>
                <el-form :disabled="!canEditConfig" :model="forms.notify[p.key]" label-width="100px" size="small">
                  <el-form-item label="Webhook">
                    <el-input v-model="forms.notify[p.key].webhook_url" type="textarea" :rows="2"
                              placeholder="群机器人 Webhook 完整地址；不修改请保持掩码" />
                  </el-form-item>
                  <el-form-item label="加签密钥">
                    <el-input v-model="forms.notify[p.key].secret" type="password" show-password
                              placeholder="群安全设置中的签名密钥；不修改请保持掩码" />
                  </el-form-item>
                  <template v-if="p.key === 'feishu'">
                    <el-form-item label="告警标题">
                      <el-input v-model="forms.notify.feishu.card_title" maxlength="80" show-word-limit />
                    </el-form-item>
                    <el-form-item label="消息模板">
                      <el-input v-model="forms.notify.feishu.card_body" type="textarea" :rows="5" maxlength="500" show-word-limit />
                      <div class="form-tip">变量：{ip} 主机 IP · {host} 主机名 · {status} 状态 · {alert} 告警 · {time} 北京时间 · {detail} 详情 · {severity} 级别 · {fix} 建议</div>
                      <el-button link type="primary" @click="Object.assign(forms.notify.feishu, defaultCard)">恢复默认模板</el-button>
                    </el-form-item>
                    <el-form-item label="示例预览">
                      <div style="width:100%;border:1px solid var(--el-border-color);border-radius:8px;overflow:hidden;overflow-wrap:anywhere">
                        <strong style="display:block;background:var(--el-color-danger-light-9);color:var(--el-color-danger);padding:10px">{{ previewCard('card_title') }}</strong>
                        <div style="white-space:pre-line;line-height:1.8;padding:10px">{{ previewCard('card_body') }}</div>
                      </div>
                      <div class="form-tip">示例不会发送。保存后用于飞书告警，测试发送仅检查连接。</div>
                    </el-form-item>
                  </template>
                  <el-form-item label="启用"><el-switch v-model="forms.notify[p.key].enabled" /></el-form-item>
                  <el-form-item v-if="canEditConfig" class="config-actions">
                    <el-button type="primary" :loading="saving" @click="save('notify', p.key)">保存</el-button>
                    <el-button :loading="testing" :disabled="!ids.notify[p.key]" @click="test('notify', p.key)">测试发送</el-button>
                    <el-button type="danger" plain :disabled="!ids.notify[p.key]" @click="remove('notify', p.key)">删除</el-button>
                  </el-form-item>
                  <el-tag v-if="resultOf('notify', p.key)" size="small"
                          :type="resultOf('notify', p.key).ok ? 'success' : 'danger'">
                    {{ resultOf('notify', p.key).message }}
                  </el-tag>
                </el-form>
              </el-card>
            </el-col>
          </el-row>
        </section>

        <!-- 分析参数 -->
        <section v-show="activeTab === 'system'">
          <el-form :disabled="!canEditConfig" :model="sysForm" label-width="180px" class="cfg-form" v-loading="loading">
            <el-form-item label="收到告警自动分析">
              <el-switch v-model="sysForm.auto_analysis" />
              <span class="text-muted" style="margin-left:10px">关闭后仅支持手动触发分析</span>
            </el-form-item>
            <el-form-item label="告警前取数窗口（分钟）">
              <el-input-number v-model="sysForm.before_minutes" :min="1" :max="1440" />
            </el-form-item>
            <el-form-item label="告警后取数窗口（分钟）">
              <el-input-number v-model="sysForm.after_minutes" :min="0" :max="720" />
            </el-form-item>
            <el-form-item label="日志检索关键词">
              <el-input v-model="sysForm.log_keywords" style="max-width:420px"
                        placeholder="以英文逗号分隔，如 error,exception,超时,OOM" />
            </el-form-item>
            <el-form-item label="分析后自动推送渠道">
              <el-checkbox-group v-model="sysForm.auto_notify_channels">
                <el-checkbox v-for="c in enabledNotifyChannels" :key="c.provider" :label="c.provider">
                  {{ c.name }}（{{ c.provider }}）
                </el-checkbox>
              </el-checkbox-group>
              <div v-if="!enabledNotifyChannels.length" class="text-muted">暂无已启用通知渠道</div>
            </el-form-item>
            <el-divider content-position="left">告警降噪</el-divider>
            <el-form-item label="智能去重">
              <el-switch v-model="sysForm.dedup_enabled" />
              <span class="text-muted" style="margin-left:10px">同一主机+触发器+标题在窗口内合并</span>
            </el-form-item>
            <el-form-item label="去重时间窗口（分钟）">
              <el-input-number v-model="sysForm.dedup_window_minutes" :min="1" :max="1440" />
            </el-form-item>
            <el-form-item label="告警抑制">
              <el-switch v-model="sysForm.suppression_enabled" />
              <span class="text-muted" style="margin-left:10px">维护窗口、主机宕机、风暴时抑制低级别告警</span>
            </el-form-item>
            <el-form-item label="关联分析">
              <el-switch v-model="sysForm.correlation_enabled" />
              <span class="text-muted" style="margin-left:10px">父子关联（主机宕机抑制服务告警）+ 风暴检测</span>
            </el-form-item>
            <el-form-item label="风暴阈值（条）">
              <el-input-number v-model="sysForm.storm_threshold" :min="1" :max="10000" />
              <span class="text-muted" style="margin-left:10px">窗口内同主机告警数达到该值判定为风暴</span>
            </el-form-item>
            <el-form-item label="风暴时间窗口（分钟）">
              <el-input-number v-model="sysForm.storm_window_minutes" :min="1" :max="1440" />
            </el-form-item>
            <el-divider content-position="left">自动分析条件规则</el-divider>
            <el-alert type="info" :closable="false" style="margin-bottom:12px"
                      title="规则间为「或」关系，单条规则内各条件为「且」关系；条件留空表示不限制。无规则时所有告警自动分析。" />
            <div class="rules-list">
              <el-card v-for="(rule, idx) in sysForm.auto_analysis_rules" :key="idx"
                       class="rule-card" shadow="never">
                <div class="rule-head">
                  <el-input v-model="rule.name" placeholder="规则名称（可选）" style="max-width:220px" size="small" />
                  <el-switch v-model="rule.enabled" active-text="启用" inactive-text="停用" size="small" />
                  <el-button v-if="canEditConfig" link type="danger" size="small" @click="removeRule(idx)">删除</el-button>
                </div>
                <el-form :disabled="!canEditConfig" label-width="110px" size="small" class="rule-form">
                  <el-form-item label="告警级别">
                    <el-select v-model="rule.severities" multiple collapse-tags collapse-tags-tooltip
                               placeholder="不限" style="width:100%">
                      <el-option v-for="s in severityOptions" :key="s" :label="s" :value="s" />
                    </el-select>
                  </el-form-item>
                  <el-form-item label="指定主机">
                    <el-select v-model="rule.hosts" multiple filterable allow-create collapse-tags collapse-tags-tooltip
                               placeholder="不限，可输入主机名回车添加" style="width:100%" />
                  </el-form-item>
                  <el-form-item label="主机通配符">
                    <el-input v-model="rule.host_pattern" placeholder="如 prod-*，匹配主机名" clearable />
                  </el-form-item>
                  <el-form-item label="生效时段">
                    <div class="time-ranges">
                      <div v-for="(tr, ti) in rule.time_ranges" :key="ti" class="time-range-row">
                        <el-time-picker v-model="tr.start" format="HH:mm" value-format="HH:mm" placeholder="开始" style="width:110px" />
                        <span>-</span>
                        <el-time-picker v-model="tr.end" format="HH:mm" value-format="HH:mm" placeholder="结束" style="width:110px" />
                        <el-button v-if="canEditConfig" link type="danger" size="small" @click="rule.time_ranges.splice(ti, 1)">移除</el-button>
                      </div>
                      <el-button size="small" plain @click="rule.time_ranges.push({ start: '', end: '' })">+ 添加时段</el-button>
                    </div>
                  </el-form-item>
                  <el-form-item label="标题关键字">
                    <el-select v-model="rule.keywords" multiple filterable allow-create collapse-tags collapse-tags-tooltip
                               placeholder="不限，标题需包含任一关键字" style="width:100%" />
                  </el-form-item>
                </el-form>
              </el-card>
              <el-button v-if="canEditConfig" type="primary" plain size="small" @click="addRule" :icon="Plus">+ 添加规则</el-button>
            </div>
            <el-form-item v-if="canEditConfig" class="config-actions">
              <el-button type="primary" :loading="saving" @click="saveSystem">保存设置</el-button>
            </el-form-item>
          </el-form>
        </section>

        <!-- AD 域认证 -->
        <section v-show="activeTab === 'ad'">
          <el-alert type="info" :closable="false" style="margin-bottom:12px"
                    title="启用后：本地密码校验失败会自动尝试 AD 域认证；域账号首次登录按默认角色自动建号，可在「用户与权限」中调整。域控不可用时本地账号仍可登录。" />
          <el-form :disabled="!canEditConfig" :model="forms.auth.ad" label-width="130px" class="cfg-form" v-loading="loading">
            <el-form-item label="域控地址">
              <el-input v-model="forms.auth.ad.server_url"
                        placeholder="ldaps://10.0.0.5:636（加密）或 ldap://10.0.0.5:389" />
            </el-form-item>
            <el-form-item label="域名">
              <el-input v-model="forms.auth.ad.domain" placeholder="hdks.cn（无服务账号时用 用户名@域名 校验）" />
            </el-form-item>
            <el-form-item label="Base DN">
              <el-input v-model="forms.auth.ad.base_dn" placeholder="dc=hdks,dc=cn" />
            </el-form-item>
            <el-form-item label="服务账号 DN">
              <el-input v-model="forms.auth.ad.bind_dn" placeholder="可选：CN=svc-itops,CN=Users,DC=hdks,DC=cn" />
              <div class="text-muted" style="line-height:1.5;margin-top:4px">
                也支持 DN 模板：cn={},ou=vpn,dc=hdks,dc=cn（{} 或 {username} 用登录账号替换，此时无需服务账号密码）
              </div>
            </el-form-item>
            <el-form-item label="服务账号密码">
              <el-input v-model="forms.auth.ad.bind_password" type="password" show-password
                        placeholder="仅服务账号模式需要；DN 模板模式可留空" />
            </el-form-item>
            <el-form-item label="用户过滤器">
              <el-input v-model="forms.auth.ad.user_filter" />
            </el-form-item>
            <el-form-item label="新账号默认角色">
              <el-select v-model="forms.auth.ad.default_role" style="width:220px">
                <el-option label="运维工程师（ops）" value="ops" />
                <el-option label="只读访客（guest）" value="guest" />
                <el-option label="管理员（admin）" value="admin" />
              </el-select>
              <span class="text-muted" style="margin-left:10px">仅首次自动建号时使用</span>
            </el-form-item>
            <el-form-item label="自动创建账号">
              <el-switch v-model="forms.auth.ad.auto_create" />
              <span class="text-muted" style="margin-left:10px">关闭后域账号需先在「用户与权限」建号</span>
            </el-form-item>
            <el-form-item label="连接超时（秒）">
              <el-input-number v-model="forms.auth.ad.timeout" :min="2" :max="30" />
            </el-form-item>
            <el-form-item label="启用">
              <el-switch v-model="forms.auth.ad.enabled" />
            </el-form-item>
            <el-form-item v-if="canEditConfig" class="config-actions">
              <el-button type="primary" :loading="saving" @click="save('auth', 'ad')">保存</el-button>
              <el-button :loading="adTesting" @click="openAdTest">测试域账号</el-button>
              <el-tag v-if="adTestResult" :type="adTestResult.ok ? 'success' : 'danger'"
                      style="margin-left:10px">
                {{ adTestResult.message }}
              </el-tag>
            </el-form-item>
          </el-form>
        </section>
      </el-card>
    </div>

    <el-dialog v-model="adTestOpen" title="测试 AD 域账号" width="420px">
      <el-alert type="info" :closable="false" style="margin-bottom:12px"
                title="将先保存当前配置，再用该域账号做一次真实绑定校验。" />
      <el-form :model="adTestForm" label-width="80px">
        <el-form-item label="域账号">
          <el-input v-model="adTestForm.username" placeholder="sAMAccountName，如 zhangsan" />
        </el-form-item>
        <el-form-item label="密码">
          <el-input v-model="adTestForm.password" type="password" show-password />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="adTestOpen = false">关闭</el-button>
        <el-button type="primary" :loading="adTesting" @click="submitAdTest">开始测试</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Plus } from '@element-plus/icons-vue'
import api from '../../utils/api'
import { SEVERITY_LABELS } from '../../utils/format'
import { useAuthStore } from '../../stores/auth'

const route = useRoute()
const auth = useAuthStore()

const configGroups = [
  { label: '数据接入', items: [
    { key: 'zabbix', label: 'Zabbix', hint: '监控数据与告警来源' },
    { key: 'logs', label: '日志平台', hint: '日志流与字段映射' },
    { key: 'vmware', label: 'VMware vCenter', hint: '虚拟机与宿主机数据来源' },
  ] },
  { label: '智能分析', items: [
    { key: 'llm', label: '大模型', hint: '选择默认模型和调用优先级' },
    { key: 'system', label: '分析参数', hint: '时间窗口、降噪与自动分析规则' },
  ] },
  { label: '通知与认证', items: [
    { key: 'notify', label: '通知渠道', hint: '测试发送会向已保存的渠道投递消息' },
    { key: 'ad', label: 'AD 域认证', hint: '目录服务与域用户登录' },
  ] },
]
const configItems = configGroups.flatMap(group => group.items)
const currentConfig = computed(() => configItems.find(item => item.key === route.params.tab) || configItems[0])
const activeTab = computed(() => currentConfig.value.key)
const canEditConfig = computed(() => auth.has('config.edit'))

const llmProviders = [
  { key: 'deepseek', label: 'DeepSeek', base: 'https://api.deepseek.com', model: 'deepseek-chat' },
  { key: 'doubao', label: '豆包（火山方舟）', base: 'https://ark.cn-beijing.volces.com/api/v3', model: 'doubao-seed-1-6-250615' },
  { key: 'qwen', label: '通义千问', base: 'https://dashscope.aliyuncs.com/compatible-mode/v1', model: 'qwen-plus' },
  { key: 'minimax', label: 'MiniMax', base: 'https://api.minimax.io/v1', model: 'MiniMax-M1' },
]
const logProviders = [
  { key: 'openobserve', label: 'OpenObserve', urlPlaceholder: 'http://openobserve:5080' },
]
const notifyProviders = [
  { key: 'feishu', label: '飞书群机器人' },
  { key: 'wecom', label: '企业微信群机器人' },
]

function emptyLlm(p) {
  return { name: p.label, base_url: p.base, api_key: '', model: p.model, temperature: 0.2, priority: 100, is_default: false, enabled: false }
}

const defaultCard = {
  card_title: '【{ip}:{status}】',
  card_body: '告警信息：{alert}\n时间：{time}\n详情：{detail}\n修复建议：{fix}'
}
const sampleCard = {
  ip: '192.0.2.10', host: 'db-01', status: '出现故障', severity: '严重',
  alert: '数据库连接池使用率过高', time: '2026-12-30 09:15:00',
  detail: '连接池已使用 96 / 100，持续 5 分钟',
  fix: '按应用统计活跃连接；核查长事务和未释放的连接。'
}
function previewCard(key) {
  const text = forms.notify.feishu[key]?.trim() || defaultCard[key]
  return text.replace(/\{(\w+)\}/g, (token, k) => Object.hasOwn(sampleCard, k) ? sampleCard[k] : token)
}
const forms = reactive({
  zabbix: { url: '', api_token: '', username: '', password: '', verify_ssl: true, enabled: false },
  llm: Object.fromEntries(llmProviders.map((p) => [p.key, emptyLlm(p)])),
  logs: {
    openobserve: { url: '', org: 'default', stream: 'default', username: '', password: '', host_field: 'host', message_field: 'message', level_field: 'level', source_field: 'service', verify_ssl: true, enabled: false },
  },
  notify: {
    feishu: { ...defaultCard, webhook_url: '', secret: '', enabled: false },
    wecom: { webhook_url: '', secret: '', enabled: false },
  },
  vmware: {
    vcenter: { host: '', port: 443, username: '', password: '', verify_ssl: false, enabled: false },
  },
  auth: {
    ad: {
      server_url: '', domain: '', base_dn: '', bind_dn: '', bind_password: '',
      user_filter: '(&(objectClass=user)(sAMAccountName={username}))',
      default_role: 'ops', auto_create: true, timeout: 5, enabled: false,
    },
  },
})

const ids = reactive({ zabbix: null, llm: {}, logs: {}, notify: {}, vmware: {}, auth: {} })
const testResults = reactive({})
const o2Streams = ref([])
const enabledNotifyChannels = ref([])
const sysForm = reactive({
  auto_analysis: true, before_minutes: 30, after_minutes: 10,
  log_keywords: 'error,exception,超时,failed,OOM', auto_notify_channels: [],
  dedup_enabled: true, dedup_window_minutes: 5,
  suppression_enabled: true, correlation_enabled: true,
  storm_threshold: 10, storm_window_minutes: 5,
  auto_analysis_rules: [],
})

const severityOptions = SEVERITY_LABELS

function addRule() {
  sysForm.auto_analysis_rules.push({
    name: '', enabled: true, severities: [], hosts: [],
    host_pattern: '', time_ranges: [], keywords: [],
  })
}

function removeRule(idx) {
  sysForm.auto_analysis_rules.splice(idx, 1)
}

const loading = ref(false)
const saving = ref(false)
const testing = ref(false)
const loadingStreams = ref(false)

// AD 域认证测试
const adTestOpen = ref(false)
const adTesting = ref(false)
const adTestForm = reactive({ username: '', password: '' })
const adTestResult = ref(null)

function openAdTest() {
  adTesting.value = false
  adTestOpen.value = true
}

async function submitAdTest() {
  if (!adTestForm.username || !adTestForm.password) {
    ElMessage.warning('请输入域账号与密码')
    return
  }
  adTesting.value = true
  try {
    // 先保存当前配置，确保测试使用最新域控地址
    await save('auth', 'ad', true)
    const { data } = await api.post('/configs/ad/test', adTestForm)
    adTestResult.value = data
    if (data.ok) ElMessage.success('域认证成功')
  } finally {
    adTesting.value = false
  }
}

function resultOf(type, provider) {
  const key = provider ? `${type}:${provider}` : type
  return testResults[key]
}

// 含掩码的敏感值视为未修改，提交时剔除该键
const SENSITIVE = {
  zabbix: ['api_token', 'password'],
  llm: ['api_key'],
  logs: { openobserve: ['password'] },
  notify: ['webhook_url', 'secret'],
  vmware: ['password'],
  auth: ['bind_password'],
}

function buildSettings(type, provider) {
  const src = type === 'zabbix' ? forms.zabbix
    : forms[type][provider]
  let sensitiveKeys = []
  if (type === 'logs') sensitiveKeys = SENSITIVE.logs[provider]
  else sensitiveKeys = SENSITIVE[type]
  const out = {}
  for (const [k, v] of Object.entries(src)) {
    if (sensitiveKeys.includes(k) && typeof v === 'string' && v.includes('*')) continue
    out[k] = v
  }
  return out
}

async function loadAll() {
  loading.value = true
  try {
    const { data } = await api.get('/configs')
    for (const row of data) {
      if (row.type === 'zabbix') {
        ids.zabbix = row.id
        Object.assign(forms.zabbix, { ...row.settings, enabled: row.enabled })
      } else if (row.type === 'llm' && forms.llm[row.provider]) {
        ids.llm[row.provider] = row.id
        Object.assign(forms.llm[row.provider], {
          name: row.name, ...row.settings,
          enabled: row.enabled, is_default: row.is_default, priority: row.priority,
        })
      } else if (row.type === 'log_platform' && forms.logs[row.provider]) {
        ids.logs[row.provider] = row.id
        Object.assign(forms.logs[row.provider], { ...row.settings, enabled: row.enabled })
      } else if (row.type === 'notify_channel' && forms.notify[row.provider]) {
        ids.notify[row.provider] = row.id
        Object.assign(forms.notify[row.provider], { ...row.settings, enabled: row.enabled })
      } else if (row.type === 'vmware' && forms.vmware[row.provider]) {
        ids.vmware[row.provider] = row.id
        Object.assign(forms.vmware[row.provider], { ...row.settings, enabled: row.enabled })
      } else if (row.type === 'auth' && forms.auth[row.provider]) {
        ids.auth[row.provider] = row.id
        Object.assign(forms.auth[row.provider], { ...row.settings, enabled: row.enabled })
      }
    }
    enabledNotifyChannels.value = data.filter((r) => r.type === 'notify_channel' && r.enabled)

    const sys = await api.get('/configs/system')
    const sysData = sys.data
    // 归一化自动分析规则，确保旧数据缺字段时有默认值
    if (Array.isArray(sysData.auto_analysis_rules)) {
      sysData.auto_analysis_rules = sysData.auto_analysis_rules.map((r) => ({
        name: r.name || '',
        enabled: r.enabled !== false,
        severities: Array.isArray(r.severities) ? r.severities : [],
        hosts: Array.isArray(r.hosts) ? r.hosts : [],
        host_pattern: r.host_pattern || '',
        time_ranges: Array.isArray(r.time_ranges) ? r.time_ranges : [],
        keywords: Array.isArray(r.keywords) ? r.keywords : [],
      }))
    } else {
      sysData.auto_analysis_rules = []
    }
    Object.assign(sysForm, sysData)
  } finally {
    loading.value = false
  }
}

async function save(type, provider, silent = false) {
  saving.value = true
  try {
    const body = type === 'zabbix'
      ? { type: 'zabbix', provider: 'zabbix', name: 'Zabbix', settings: buildSettings('zabbix'), enabled: forms.zabbix.enabled }
      : {
          type: type === 'logs' ? 'log_platform'
            : type === 'notify' ? 'notify_channel'
            : type === 'vmware' ? 'vmware'
            : type === 'auth' ? 'auth'
            : 'llm',
          provider,
          name: type === 'llm' ? forms.llm[provider].name
            : type === 'logs' ? logProviders.find((p) => p.key === provider).label
            : type === 'notify' ? notifyProviders.find((p) => p.key === provider).label
            : type === 'auth' ? 'AD 域认证'
            : 'vCenter Server',
          settings: buildSettings(type, provider),
          enabled: forms[type][provider].enabled,
          is_default: type === 'llm' ? forms.llm[provider].is_default : false,
          priority: type === 'llm' ? forms.llm[provider].priority : 100,
        }
    await api.post('/configs', body)
    if (!silent) ElMessage.success('已保存')
    await loadAll()
  } finally {
    saving.value = false
  }
}

async function remove(type, provider) {
  const id = ids[type]?.[provider]
  if (!id) return
  await ElMessageBox.confirm(`确认删除该配置？删除后相关集成将立即失效。`, '危险操作', { type: 'warning' })
  await api.delete(`/configs/${id}`)
  ElMessage.success('已删除')
  await loadAll()
}

async function test(type, provider) {
  testing.value = true
  try {
    const id = provider ? ids[type]?.[provider] : ids.zabbix
    const { data } = await api.post(`/configs/${id}/test`)
    testResults[provider ? `${type}:${provider}` : type] = data
  } finally {
    testing.value = false
  }
}

// 读取 OpenObserve 可用日志流：先保存配置，再按已保存的地址与凭据查询
async function loadStreams(provider) {
  loadingStreams.value = true
  try {
    await save('logs', provider, true)
    const { data } = await api.get('/logs/streams', { params: { platform: provider } })
    o2Streams.value = data.streams || []
    if (!o2Streams.value.length) ElMessage.warning('该组织下暂无日志流')
    else ElMessage.success(`已加载 ${o2Streams.value.length} 个日志流`)
  } finally {
    loadingStreams.value = false
  }
}

async function saveSystem() {
  saving.value = true
  try {
    await api.put('/configs/system', { ...sysForm })
    ElMessage.success('系统设置已保存')
  } finally {
    saving.value = false
  }
}

onMounted(loadAll)
</script>

<style scoped>
.config-layout { display: grid; grid-template-columns: 184px minmax(0, 1fr); gap: 16px; align-items: start; }
.config-nav { padding: 12px; border: 1px solid var(--el-border-color-light); border-radius: 12px; background: var(--el-bg-color); }
.config-nav section + section { border-top: 1px solid var(--el-border-color-lighter); margin-top: 10px; padding-top: 10px; }
.config-nav h3 { color: var(--el-text-color-secondary); font-size: 12px; margin: 6px 10px; }
.config-nav a { display: block; padding: 10px; border-radius: 7px; font-size: 14px; text-decoration: none; color: var(--el-text-color-regular); }
.config-nav a:hover, .config-nav a.selected { background: var(--el-color-primary-light-9); color: var(--el-color-primary); }
.config-nav a.selected { font-weight: 600; }
.config-actions { border-top: 1px solid var(--el-border-color-lighter); padding-top: 16px; margin-bottom: 0; }
.config-actions :deep(.el-form-item__content) { gap: 8px; margin-left: 0 !important; }
.config-actions :deep(.el-button) { margin-left: 0; }
.config-actions :deep(.el-button--danger) { margin-left: auto; }
@media (max-width: 980px) {
  .config-layout { grid-template-columns: minmax(0, 1fr); gap: 12px; }
  .config-nav section { display: flex; flex-wrap: wrap; align-items: center; }
  .config-nav a { padding: 7px; }
  .config-nav section + section { margin-top: 5px; padding-top: 5px; }
}
@media (max-width: 600px) {
  .config-panel :deep(.el-form-item) { display: block; }
  .config-panel :deep(.el-form-item__label) { width: auto !important; }
  .config-panel :deep(.el-form-item__content) { margin-left: 0 !important; }
}

.cfg-form {
  max-width: 680px;
}
.provider-card {
  margin-bottom: 14px;
}
.provider-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.form-tip {
  color: var(--el-text-color-secondary);
  font-size: 12px;
  line-height: 1.5;
  margin-top: 2px;
}
.stream-row {
  display: flex;
  gap: 8px;
  width: 100%;
}
.rules-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin-bottom: 8px;
}
.rule-card {
  border: 1px solid var(--el-border-color-lighter);
}
.rule-head {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 8px;
}
.rule-form {
  max-width: 560px;
}
.time-ranges {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.time-range-row {
  display: flex;
  align-items: center;
  gap: 8px;
}
</style>
