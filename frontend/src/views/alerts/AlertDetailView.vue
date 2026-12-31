<template>
  <div class="page-container workbench" v-loading="loading">
    <!-- 告警概要 -->
    <el-card shadow="never">
      <div class="alert-head">
        <div class="alert-head-main">
          <div class="alert-title-row">
            <el-button :icon="ArrowLeft" link @click="$router.push('/alerts')">返回列表</el-button>
            <el-tag :type="severityTag(alert.severity)" size="small">{{ alert.severity || '未分级' }}</el-tag>
            <el-tag :type="alertTag(alert.status).type" size="small">{{ alertTag(alert.status).label }}</el-tag>
            <el-tag :type="analysisTag(alert.analysis_status).type" size="small" effect="plain">
              {{ analysisTag(alert.analysis_status).label }}
            </el-tag>
            <el-tag v-if="alert.suppressed" type="info" size="small" effect="plain"
                    :title="alert.suppress_reason">已抑制</el-tag>
            <el-tag v-else-if="alert.dedup_count" type="warning" size="small" effect="plain">
              已去重 {{ alert.dedup_count }} 次
            </el-tag>
          </div>
          <h2 class="alert-title">{{ alert.title || '（无标题）' }}</h2>
          <div class="alert-meta">
            <span><el-icon><Monitor /></el-icon> 主机：<b>{{ alert.host || '-' }}</b></span>
            <span>事件 ID：<span class="mono">{{ alert.event_id }}</span></span>
            <span>发生：{{ fmtTime(alert.occurred_at) }}</span>
            <span v-if="alert.recovered_at">恢复：{{ fmtTime(alert.recovered_at) }}</span>
            <span v-if="alert.analysis_times">分析次数：{{ alert.analysis_times }}</span>
          </div>
          <div v-if="alert.analysis_error" class="analysis-error">
            <el-icon><WarningFilled /></el-icon> 上次分析失败：{{ alert.analysis_error }}
          </div>
        </div>
        <div class="alert-head-actions">
          <el-select v-model="selectedAgentId" placeholder="选择 Agent（默认走默认供应商）" clearable
                     size="default" style="width:220px" :disabled="analyzing">
            <el-option v-for="a in agentStore.list" :key="a.id"
                       :label="`${a.name}（${a.provider}/${a.model || '默认'}）${a.is_default ? ' · 默认' : ''}`"
                       :value="a.id" />
          </el-select>
          <el-button v-if="auth.has('analysis.run')" type="primary" :icon="MagicStick" :loading="analyzing"
                     @click="runAnalyze">
            {{ alert.analysis_status === 'pending' ? '立即分析' : '重新分析' }}
          </el-button>
          <el-button v-if="auth.has('menu.reports') && auth.has('report.export')" :icon="Download" :disabled="!alert.report" @click="exportReport">导出报告</el-button>
          <el-button v-if="auth.has('menu.reports') && auth.has('alert.notify')" type="success" :icon="Promotion" :disabled="!alert.report"
                     @click="openNotify">推送通知</el-button>
        </div>
      </div>
    </el-card>

    <!-- 业务影响：从"哪台主机异常"到"哪些业务受影响、谁来处理" -->
    <el-card shadow="never" class="panel" v-loading="impactLoading">
      <div class="panel-title">
        <el-icon><OfficeBuilding /></el-icon> 告警关联拓扑
        <el-tag v-if="impact.matched" size="small" type="success" effect="plain" style="margin-left:6px">
          {{ impact.affected_business_systems?.length || 0 }} 个关联业务
        </el-tag>
        <span style="flex:1"></span>
        <el-link type="primary" @click="$router.push('/assets/topology')">
          维护资产关系
        </el-link>
      </div>

      <ImpactMap v-if="auth.has('log.view') && metricCtx.apm?.rows?.length" :key="alert.event_id"
        :evidence="metricCtx.apm" :host="alert.host || alert.host_ip"/>
      <p v-else-if="auth.has('log.view')" class="text-muted">{{metricCtx.apm?.reason || '当前告警没有可用的应用调用证据'}}，以下展示资产关联。</p>
      <template v-if="impact.matched">
        <div class="impact-summary">
          <div class="impact-cell">
            <span class="impact-label">受影响业务</span>
            <template v-if="impact.affected_business_systems?.length">
              <el-tag v-for="b in impact.affected_business_systems" :key="b" size="small"
                      type="danger" effect="plain" class="impact-tag">{{ b }}</el-tag>
            </template>
            <span v-else class="text-muted">未登记（补全资产的业务系统字段）</span>
          </div>
          <div class="impact-cell">
            <span class="impact-label">责任人</span>
            <template v-if="impact.owners?.length">
              <el-tag v-for="o in impact.owners" :key="o" size="small" effect="plain"
                      class="impact-tag">{{ o }}</el-tag>
            </template>
            <span v-else class="text-muted">未配置</span>
          </div>
          <div class="impact-cell">
            <span class="impact-label">维护窗口</span>
            <template v-if="impact.maintenance?.length">
              <el-tag v-for="m in impact.maintenance" :key="m.name" size="small" type="warning"
                      effect="plain" class="impact-tag">
                {{ m.name }}{{ m.window ? `（${m.window}）` : '' }}
              </el-tag>
            </template>
            <span v-else class="text-muted">不在维护窗口</span>
          </div>
        </div>

        <details v-if="impact.chain?.length || impact.missing_links?.length" :open="!metricCtx.apm?.rows?.length">
          <summary>资产依赖与待补全关系</summary>
        <!-- 依赖链路：主机 → 承载应用/数据库 → 上游依赖 -->
        <div v-if="impact.chain?.length" class="impact-chain">
          <template v-for="(layer, di) in impact.chain" :key="di">
            <div v-if="di > 0" class="chain-arrow">
              <el-icon><Bottom /></el-icon>
              <span>受影响</span>
            </div>
            <div class="chain-layer">
              <span class="chain-depth">L{{ di }}</span>
              <div class="chain-nodes">
                <div v-for="n in layer.nodes" :key="n.id" class="chain-node"
                     :class="{ 'chain-root': di === 0 }">
                  <div class="chain-node-name">
                    <el-tag v-if="di === 0" size="small" type="danger" effect="dark"
                            style="margin-right:4px">告警主机</el-tag>
                    {{ n.label || n.name }}
                  </div>
                  <div v-if="n.display" class="chain-node-detail">{{ n.display }}</div>
                  <div class="chain-node-meta">
                    {{ n.type_name || '资产' }}
                    <template v-if="n.label && n.label !== n.name">
                      · {{ n.type_code === 'port_mapping' ? '编号' : '名称' }} {{ n.name }}
                    </template>
                    <template v-if="di > 0"> · {{ n.relation_label }}</template>
                    <template v-if="n.business_system"> · {{ n.business_system }}</template>
                    <template v-if="n.owner"> · {{ n.owner }}</template>
                  </div>
                </div>
              </div>
            </div>
          </template>
        </div>

        <el-alert v-if="impact.missing_links?.length" type="warning" :closable="false"
                  show-icon style="margin-top:10px"
                  :title="`链路完整度提示（${impact.missing_links.length} 项待补全）`">
          <div v-for="(m, i) in impact.missing_links" :key="i" class="missing-link">{{ m }}</div>
        </el-alert>
      </details>
      </template>
      <el-empty v-else-if="!impactLoading && !metricCtx.apm?.rows?.length" :description="impact.reason || '未匹配到资产'"
                :image-size="60" />
    </el-card>

    <!-- 处理状态机：接入 → 认领 → 分析 → 处置 → 恢复 → 复盘 -->
    <el-card shadow="never" class="panel">
      <div class="panel-title">
        <el-icon><Operation /></el-icon> 处理状态
        <el-tag v-if="handling.state === 'ignored'" type="info" size="small"
                effect="plain" style="margin-left:6px">已忽略（终态）</el-tag>
        <el-tag v-else size="small" type="primary" effect="plain" style="margin-left:6px">
          {{ handling.state_label }}
        </el-tag>
        <span v-if="handling.claimed_by" class="text-muted" style="margin-left:8px">
          当前处理人：{{ handling.claimed_by }}
        </span>
        <span style="flex:1"></span>
        <el-button v-for="act in handling.allowed_actions" :key="act.action"
                   size="small"
                   :type="act.action === 'claim' ? 'primary' : (act.action === 'review' ? 'success' : 'default')"
                   @click="doStateAction(act)">{{ act.label }}</el-button>
      </div>
      <el-steps v-if="handling.state !== 'ignored'" :active="stateStep"
                align-center finish-status="success">
        <el-step v-for="s in handling.order" :key="s" :title="stateLabel(s)" />
      </el-steps>
      <el-timeline v-if="handling.history.length"
                   style="margin-top:16px; max-height:250px; overflow-y:auto; padding-left:2px">
        <el-timeline-item v-for="h in handling.history" :key="h.id"
                          :timestamp="`${fmtTime(h.created_at)} · ${h.operator}`"
                          :type="h.source === 'system' ? 'info' : 'primary'">
          <b>{{ h.from_label }} → {{ h.to_label }}</b>
          <span class="text-muted">（{{ actionLabel(h.action) }}{{ h.source === 'system' ? ' · 系统自动' : '' }}）</span>
          <div v-if="h.reason" class="text-muted" style="margin-top:2px">{{ h.reason }}</div>
        </el-timeline-item>
      </el-timeline>
      <div v-else class="text-muted" style="margin-top:10px">暂无状态变更记录</div>
    </el-card>

    <el-row :gutter="14">
      <!-- 左：VMware 信息 + 指标 + 日志 -->
      <el-col :xs="24" :md="15">
        <el-card shadow="never" class="panel" v-loading="vmwareLoading">
          <div class="panel-title">
            <el-icon><Cpu /></el-icon> VMware 虚拟机信息
            <el-tag v-if="vmware.matched" size="small" type="success" effect="plain" style="margin-left:6px">
              匹配方式：{{ vmware.match_type === 'ip' ? 'IP' : '主机名' }}
            </el-tag>
          </div>
          <template v-if="vmware.matched && vmware.vm">
            <el-descriptions :column="2" size="small" border>
              <el-descriptions-item label="虚拟机名称">{{ vmware.vm.name }}</el-descriptions-item>
              <el-descriptions-item label="电源状态">
                <el-tag :type="vmware.vm.power_state === 'poweredOn' ? 'success' : vmware.vm.power_state === 'poweredOff' ? 'info' : 'warning'" size="small">
                  {{ vmware.vm.power_state }}
                </el-tag>
              </el-descriptions-item>
              <el-descriptions-item label="客户机 IP"><span class="mono">{{ vmware.vm.guest_ip || '-' }}</span></el-descriptions-item>
              <el-descriptions-item label="客户机主机名">{{ vmware.vm.guest_hostname || '-' }}</el-descriptions-item>
              <el-descriptions-item label="操作系统">{{ vmware.vm.guest_os || '-' }}</el-descriptions-item>
              <el-descriptions-item label="整体状态">
                <el-tag :type="vmware.vm.overall_status === 'green' ? 'success' : vmware.vm.overall_status === 'red' ? 'danger' : 'warning'" size="small">
                  {{ vmware.vm.overall_status || '-' }}
                </el-tag>
              </el-descriptions-item>
              <el-descriptions-item label="CPU">{{ vmware.vm.num_cpu }} vCPU</el-descriptions-item>
              <el-descriptions-item label="内存">{{ (vmware.vm.memory_mb / 1024).toFixed(1) }} GB</el-descriptions-item>
              <el-descriptions-item label="网卡数">{{ vmware.vm.num_ethernet_cards }}</el-descriptions-item>
              <el-descriptions-item label="虚拟磁盘">{{ vmware.vm.num_virtual_disks }}</el-descriptions-item>
              <el-descriptions-item label="资源池">{{ vmware.vm.resource_pool || '-' }}</el-descriptions-item>
              <el-descriptions-item label="Tools 状态">{{ vmware.vm.guest_tools_status || '-' }}</el-descriptions-item>
              <el-descriptions-item label="备注" :span="2">{{ vmware.vm.annotation || '-' }}</el-descriptions-item>
            </el-descriptions>
          </template>
          <el-empty v-else-if="vmware.reason" :description="vmware.reason" :image-size="60" />
          <el-empty v-else description="点击「查询 VMware」获取关联虚拟机信息" :image-size="60">
            <el-button type="primary" size="small" :icon="Search" :loading="vmwareLoading" @click="loadVmware">查询 VMware</el-button>
          </el-empty>
        </el-card>

        <el-card shadow="never" class="panel" v-loading="assetLoading">
          <div class="panel-title">
            <el-icon><Coin /></el-icon> 所属资产
            <el-tag v-if="assetItems.length" size="small" type="success" effect="plain" style="margin-left:6px">
              匹配 {{ assetItems.length }} 项
            </el-tag>
          </div>
          <template v-if="assetItems.length">
            <el-table :data="assetItems" size="small" border style="width: 100%">
              <el-table-column label="资产名称" min-width="150" show-overflow-tooltip>
                <template #default="{ row }">
                  <el-link type="primary" @click="goAsset(row)">{{ row.name || row.identity_key }}</el-link>
                </template>
              </el-table-column>
              <el-table-column label="类型" width="100" align="center">
                <template #default="{ row }">
                  <el-tag size="small" effect="plain">{{ row.type_name || row.type_code }}</el-tag>
                </template>
              </el-table-column>
              <el-table-column prop="business_system" label="业务系统" min-width="110" show-overflow-tooltip>
                <template #default="{ row }">{{ row.business_system || '-' }}</template>
              </el-table-column>
              <el-table-column prop="owner" label="责任人" width="100" show-overflow-tooltip>
                <template #default="{ row }">{{ row.owner || '-' }}</template>
              </el-table-column>
              <el-table-column label="环境" width="90" align="center">
                <template #default="{ row }">
                  <el-tag v-if="row.environment" size="small" effect="plain">{{ envLabel(row.environment) }}</el-tag>
                  <span v-else class="text-muted">-</span>
                </template>
              </el-table-column>
              <el-table-column label="匹配方式" width="100" align="center">
                <template #default="{ row }">
                  <el-tag size="small" type="info" effect="plain">{{ matchLabel(row.match_type) }}</el-tag>
                </template>
              </el-table-column>
            </el-table>
          </template>
          <el-empty v-else-if="!assetLoading" description="未在资产中心匹配到该告警对应的资产"
                    :image-size="60" />
        </el-card>

        <el-card ref="apmCard" v-if="metricCtx.apm && auth.has('log.view')" class="panel" shadow="never">
          <div class="panel-title">应用调用证据 · 告警时间窗</div>
          <el-table :data="metricCtx.apm.rows" :empty-text="metricCtx.apm.reason" size="small" max-height="340">
            <el-table-column prop="name" label="应用" width="110"/>
            <el-table-column prop="route" label="接口" min-width="170" show-overflow-tooltip/>
            <el-table-column prop="target" label="目标" width="125" show-overflow-tooltip/>
            <el-table-column prop="operation" label="操作" width="85"/>
            <el-table-column prop="n" label="调用" width="72"/>
            <el-table-column prop="errors" label="失败" width="65"/>
            <el-table-column prop="p95" label="P95 毫秒" width="95"/>
            <el-table-column prop="sample" label="样本时间" width="165"/>
            <el-table-column prop="trace" label="链路编号" min-width="140" show-overflow-tooltip/>
          </el-table>
        </el-card>

        <ProcessHistory v-if="alert.event_id && auth.has('log.view')" :event-id="alert.event_id" />

        <el-card ref="metricCard" shadow="never" class="panel">
          <div class="panel-title">
            <el-icon><TrendCharts /></el-icon> 指标趋势（{{ isPreview ? '告警前 5 分钟' : '告警时刻前后窗口' }}）
          </div>
          <template v-if="series.length">
            <div class="series-chips">
              <el-checkbox-group v-model="visibleSeries" size="small">
                <el-checkbox-button v-for="s in series" :key="s.item_id" :label="s.item_id">
                  {{ s.name }}
                </el-checkbox-button>
              </el-checkbox-group>
            </div>
            <EChart :option="chartOption" height="300px" />
            <el-table :data="seriesStats" size="small" style="margin-top:8px">
              <el-table-column prop="name" label="监控项" min-width="130" show-overflow-tooltip />
              <el-table-column label="均值" width="80"><template #default="{ row }">{{ row.stats.avg }}{{ row.units }}</template></el-table-column>
              <el-table-column label="峰值" width="80"><template #default="{ row }">{{ row.stats.max }}{{ row.units }}</template></el-table-column>
              <el-table-column label="末值" width="80"><template #default="{ row }">{{ row.stats.last }}{{ row.units }}</template></el-table-column>
              <el-table-column label="窗口变化" width="90">
                <template #default="{ row }">
                  <span :style="{ color: changeColor(row.stats.change_pct) }">
                    {{ row.stats.change_pct == null ? '-' : `${row.stats.change_pct > 0 ? '+' : ''}${row.stats.change_pct}%` }}
                  </span>
                </template>
              </el-table-column>
            </el-table>
          </template>
          <el-empty v-else-if="!metricCtx.available" :description="metricCtx.reason || '无指标证据'" :image-size="70" />
          <el-empty v-else description="窗口内未取到相关监控项数据" :image-size="70" />
        </el-card>

        <el-card shadow="never" class="panel">
          <div class="panel-title">
            <el-icon><Tickets /></el-icon> 关联日志
            <span v-if="isPreview" class="text-muted" style="margin-left:6px">（告警前 1 小时）</span>
            <el-tag v-for="p in logPlatforms" :key="p.provider" size="small" effect="plain" style="margin-left:6px">
              {{ p.provider }} ×{{ p.count }}
            </el-tag>
            <span v-if="!logPlatforms.length" class="text-muted">（无日志证据）</span>
          </div>
          <el-table ref="logTable" v-if="logs.length" :data="logs" size="small" height="380" row-key="_idx">
            <el-table-column label="时间" width="150">
              <template #default="{ row }">{{ row.timestamp || fmtTime(row.ts * 1000) }}</template>
            </el-table-column>
            <el-table-column label="级别" width="76">
              <template #default="{ row }">
                <el-tag size="small" :type="logLevelType(row.level)" effect="plain">{{ row.level || '-' }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="host" label="主机" width="110" show-overflow-tooltip />
            <el-table-column prop="message" label="日志内容" min-width="240" show-overflow-tooltip />
          </el-table>
          <el-empty v-else description="窗口内未检索到关联日志" :image-size="70" />
        </el-card>
      </el-col>

      <!-- 右：AI 结论 + 证据 + 通知 -->
      <el-col :xs="24" :md="9">
        <el-card shadow="never" class="panel">
          <div class="panel-title">
            <el-icon color="var(--el-color-primary)"><MagicStick /></el-icon> AI 根因分析
            <el-tag v-if="report" size="small" type="info" effect="plain" style="margin-left:auto">
              {{ report.provider }}/{{ report.model }}
            </el-tag>
          </div>
          <div v-if="report && report.agent_name" class="agent-tag-line">
            <el-tag type="success" size="small" effect="plain">
              <el-icon><MagicStick /></el-icon> Agent：{{ report.agent_name }}
            </el-tag>
          </div>
          <template v-if="report">
            <el-alert v-if="report.degraded_from" type="warning" :closable="false" show-icon
                      :title="`主供应商 ${report.degraded_from} 不可用，已由 ${report.provider} 降级完成`"
                      style="margin-bottom:10px" />
            <template v-if="result.root_causes?.length">
              <div v-for="(c, i) in result.root_causes" :key="i" class="cause-item">
                <div class="cause-head">
                  <el-tag size="small" :type="confidenceType(c.confidence)">置信度 {{ c.confidence || '?' }}</el-tag>
                  <b>{{ c.cause || c }}</b>
                </div>
                <div v-if="c.reason" class="text-muted cause-reason">依据：{{ c.reason }}</div>
              </div>
            </template>
            <el-empty v-else description="模型未给出根因" :image-size="50" />

            <el-divider content-position="left">证据链（点击定位）</el-divider>
            <div v-if="result.evidence?.length" class="evidence-list">
              <div v-for="(e, i) in result.evidence" :key="i" class="evidence-line"
                   :class="{ active: activeEvidence === i }"
                   @click="locate(e)">
                <el-tag size="small" :type="e.type === 'metric' ? 'warning' : 'primary'" effect="plain" style="margin-right:6px">
                  {{ ({apm:'应用',metric:'指标',log:'日志'})[e.type] || e.type }}
                </el-tag>
                <span class="evidence-ref mono">{{ e.ref || '' }}</span>
                <div class="text-muted evidence-summary">{{ e.summary || e }}</div>
              </div>
            </div>
            <div v-else class="text-muted">无</div>

            <el-divider content-position="left">影响范围</el-divider>
            <div class="section-text">{{ result.impact || '未评估' }}</div>

            <el-divider content-position="left">处置建议</el-divider>
            <ol v-if="result.remediation?.length" class="step-list">
              <li v-for="(s, i) in result.remediation" :key="i">{{ typeof s === 'string' ? s : s.step }}</li>
            </ol>
            <div v-else class="text-muted">无</div>

            <el-divider content-position="left">预防建议</el-divider>
            <ol v-if="result.prevention?.length" class="step-list">
              <li v-for="(s, i) in result.prevention" :key="i">{{ typeof s === 'string' ? s : s.step }}</li>
            </ol>
            <div v-else class="text-muted">无</div>
          </template>
          <el-empty v-else-if="alert.analysis_status === 'processing'" description="正在分析中，请稍候…" :image-size="70" />
          <el-empty v-else description="尚未生成分析报告，点击右上角「立即分析」" :image-size="70" />
        </el-card>

        <el-card shadow="never" class="panel" v-loading="scriptLoading">
          <div class="panel-title">
            <el-icon><Document /></el-icon> 故障处理脚本
            <el-tag v-if="scripts" size="small" effect="plain" style="margin-left:6px">
              {{ scripts.source === 'llm' ? 'AI 生成' : '通用模板' }}
            </el-tag>
            <span style="flex:1"></span>
            <el-button v-if="report && auth.has('menu.reports') && auth.has('config.edit')" size="small" type="primary" :loading="scriptLoading"
                       @click="generateScript">{{ scripts ? '重新生成' : '生成脚本' }}</el-button>
          </div>
          <template v-if="scripts">
            <div class="script-toolbar">
              <el-button size="small" :icon="Download" @click="downloadScript('check')">下载检查脚本</el-button>
              <el-button size="small" :icon="Download" @click="downloadScript('fix')">下载修复脚本</el-button>
              <span class="script-hint">下载后到故障服务器执行</span>
            </div>
            <el-alert v-if="scripts.warning" type="warning" :closable="false" show-icon
                      :title="scripts.warning" style="margin-top:10px" />
            <el-tabs v-model="scriptTab" style="margin-top:4px">
              <el-tab-pane label="检查脚本" name="check">
                <pre class="script-pre">{{ scripts.check_script || '（未生成）' }}</pre>
                <div class="script-hint">检查脚本仅包含只读命令，可安全执行。</div>
              </el-tab-pane>
              <el-tab-pane label="修复脚本" name="fix">
                <pre class="script-pre">{{ scripts.fix_script || '（未生成）' }}</pre>
                <div class="script-hint">修复脚本会变更系统，请先备份并在测试环境验证后执行。</div>
              </el-tab-pane>
              <el-tab-pane v-if="scripts.notes?.length" :label="`注意事项（${scripts.notes.length}）`" name="notes">
                <ul class="script-notes">
                  <li v-for="(n, i) in scripts.notes" :key="i">{{ n }}</li>
                </ul>
              </el-tab-pane>
            </el-tabs>
          </template>
          <el-empty v-else :image-size="55"
                    :description="report ? '依据本次根因分析生成检查 / 修复脚本，下载后到故障服务器执行' : '完成 AI 根因分析后可生成检查 / 修复脚本'" />
        </el-card>

        <el-card shadow="never" class="panel" v-loading="kbLoading">
          <div class="panel-title">
            <el-icon><Collection /></el-icon> 相似历史事件
            <el-tag v-if="kbMatches.length" size="small" type="success" effect="plain"
                    style="margin-left:6px">匹配 {{ kbMatches.length }} 条</el-tag>
            <el-tag v-else-if="!kbLoading" size="small" type="info" effect="plain"
                    style="margin-left:6px">无匹配</el-tag>
          </div>
          <template v-if="kbMatches.length">
            <div v-for="m in kbMatches" :key="m.kb_id" class="kb-match-item"
                 @click="$router.push('/kb')">
              <div class="kb-match-head">
                <el-tag size="small" :type="kbSourceTag(m.source_type)" effect="plain">
                  {{ kbSourceLabel(m.source_type) }}
                </el-tag>
                <b class="kb-match-title">{{ m.title }}</b>
                <el-progress :percentage="m.similarity" :stroke-width="8"
                             :show-text="false" class="kb-match-sim"
                             :color="m.similarity >= 60 ? '#f56c6c' : '#409eff'" />
                <span class="kb-match-sim-text">{{ m.similarity }}%</span>
              </div>
              <div v-if="m.root_cause" class="kb-match-line">
                历史根因：{{ m.root_cause }}
              </div>
              <div v-if="m.outcome" class="kb-match-line kb-outcome">
                最终处理结果：{{ m.outcome }}
              </div>
              <div v-if="m.resolution_steps?.length" class="kb-match-line text-muted">
                历史处置：{{ m.resolution_steps.join(' → ') }}
              </div>
            </div>
            <div class="text-muted" style="font-size:12px; margin-top:6px">
              相似知识已在 AI 分析时自动注入参考；<el-link type="primary"
                :underline="false" @click="$router.push('/kb')">到知识库管理</el-link>
            </div>
          </template>
          <el-empty v-else-if="!kbLoading"
                    description="知识库中未匹配到相似历史事件（可在工作台-知识库同步来源）"
                    :image-size="55" />
        </el-card>

        <el-card shadow="never" class="panel">
          <div class="panel-title"><el-icon><Promotion /></el-icon> 通知投递记录</div>
          <el-timeline v-if="notifications.length">
            <el-timeline-item v-for="n in notifications" :key="n.id"
                              :type="n.success ? 'success' : 'danger'"
                              :timestamp="fmtTime(n.sent_at)" placement="top">
              <el-tag size="small" :type="n.success ? 'success' : 'danger'" effect="plain" style="margin-right:6px">
                {{ n.success ? '成功' : '失败' }}
              </el-tag>
              <span class="mono">{{ n.channel }}</span>
              <span class="text-muted" style="margin-left:6px">{{ n.trigger_type === 'auto' ? '自动' : '手动' }}</span>
              <div v-if="n.response" class="text-muted notify-resp">{{ n.response }}</div>
            </el-timeline-item>
          </el-timeline>
          <el-empty v-else description="暂无推送记录" :image-size="50" />
        </el-card>
      </el-col>
    </el-row>

    <!-- 推送对话框 -->
    <el-dialog v-model="notifyVisible" title="推送分析报告" width="420px">
      <el-checkbox-group v-model="notifyChannels">
        <el-checkbox v-for="c in channelOptions" :key="c.provider" :label="c.provider" style="display:block;margin:8px 0">
          {{ c.name }}（{{ c.provider }}）
        </el-checkbox>
      </el-checkbox-group>
      <el-empty v-if="!channelOptions.length" description="尚未配置或启用通知渠道，请先到「系统配置-通知渠道」添加" :image-size="60" />
      <template #footer>
        <el-button @click="notifyVisible = false">取消</el-button>
        <el-button type="primary" :loading="pushing" @click="doNotify">推送</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import ProcessHistory from '../../components/ProcessHistory.vue'
import ImpactMap from '../../components/ImpactMap.vue'
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  ArrowLeft, Bottom, Collection, Coin, Cpu, Document, Download, MagicStick, Monitor, OfficeBuilding, Operation, Promotion, Search, Tickets, TrendCharts, WarningFilled,
} from '@element-plus/icons-vue'
import api from '../../utils/api'
import EChart from '../../components/EChart.vue'
import { alertTag, analysisTag, fmtTime, severityTag } from '../../utils/format'
import { useThemeStore } from '../../stores/theme'
import { useAgentStore } from '../../stores/agent'
import { useAuthStore } from '../../stores/auth'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const theme = useThemeStore()
const agentStore = useAgentStore()

const loading = ref(false)
const analyzing = ref(false)
const alert = reactive({})
const selectedAgentId = ref(null)
const report = ref(null)
const notifications = ref([])
const channelOptions = ref([])
const apmCard = ref()
const metricCard = ref()
const logTable = ref()
const vmware = reactive({ matched: false, vm: null, reason: '', match_type: '' })
const vmwareLoading = ref(false)
const assetItems = ref([])
const assetLoading = ref(false)

// 故障处理脚本：基于本次分析报告生成检查 / 修复脚本，供用户下载到故障服务器执行
const scripts = ref(null)
const scriptLoading = ref(false)
const scriptTab = ref('check')

async function generateScript() {
  if (!report.value?.id) return
  scriptLoading.value = true
  try {
    const { data } = await api.post(`/reports/${report.value.id}/scripts`)
    scripts.value = data
    scriptTab.value = 'check'
    ElMessage.success(data.source === 'llm' ? '脚本已生成' : '已生成通用模板脚本')
  } catch (e) {
    ElMessage.error(e.response?.data?.message || '脚本生成失败')
  } finally {
    scriptLoading.value = false
  }
}

function downloadScript(kind) {
  const content = kind === 'check' ? scripts.value?.check_script : scripts.value?.fix_script
  if (!content) {
    ElMessage.warning('该脚本内容为空')
    return
  }
  const host = (alert.host || alert.host_ip || 'host').replace(/[^\w.-]/g, '_')
  const tag = alert.event_id || report.value?.id || 'report'
  const blob = new Blob([content], { type: 'text/x-shellscript;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `myops-${kind}-${tag}-${host}.sh`
  link.click()
  URL.revokeObjectURL(url)
}

// 报告变化（重新分析 / 切换告警）后旧脚本失效
watch(() => report.value?.id, () => { scripts.value = null })

// 业务影响 + 知识库相似事件
const impact = reactive({
  matched: false, reason: '', host_ci: null, chain: [],
  affected_business_systems: [], owners: [], maintenance: [], missing_links: [],
  computed_ms: 0,
})
const impactLoading = ref(false)
const kbMatches = ref([])
const kbLoading = ref(false)

function kbSourceLabel(t) {
  return { ai_report: 'AI 报告', review: '人工复盘', runbook: 'Runbook', pattern: '告警模式', manual: '手动录入' }[t] || t
}
function kbSourceTag(t) {
  return { ai_report: 'primary', review: 'success', runbook: 'warning', pattern: 'info', manual: '' }[t] || 'info'
}

async function loadImpact() {
  const requestedId = route.params.id
  impactLoading.value = true
  try {
    const { data } = await api.get(`/alerts/${route.params.id}/impact`)
    if (requestedId !== route.params.id) return
    Object.assign(impact, data)
  } catch {
    if (requestedId !== route.params.id) return
    impact.matched = false
    impact.reason = '业务影响计算失败'
  } finally {
    if (requestedId === route.params.id) impactLoading.value = false
  }
}

async function loadKbMatch() {
  kbLoading.value = true
  try {
    const { data } = await api.get(`/alerts/${route.params.id}/kb-match`)
    kbMatches.value = data.matches || []
  } catch {
    kbMatches.value = []
  } finally {
    kbLoading.value = false
  }
}

const visibleSeries = ref([])
const activeEvidence = ref(-1)
const notifyVisible = ref(false)
const notifyChannels = ref([])
const pushing = ref(false)
let pollTimer = null

// 处理状态机：接入 → 认领 → 分析 → 处置 → 恢复 → 复盘
const handling = reactive({
  state: 'new', state_label: '已接入', claimed_by: '',
  review_note: '', order: [], allowed_actions: [], history: [],
})
const stateStep = computed(() => {
  const idx = handling.order.indexOf(handling.state)
  return idx < 0 ? handling.order.length : idx
})
const STATE_LABELS = {
  new: '已接入', claimed: '已认领', analyzed: '已分析', handling: '处置中',
  resolved: '已恢复', reviewed: '已复盘', ignored: '已忽略',
}
const ACTION_LABELS = {
  claim: '认领', release: '放弃认领', ignore: '确认忽略', review: '复盘',
  analysis_success: 'AI 分析完成', remediation: '生成处置计划',
  recovered: '告警恢复', manual_resolve: '手动关闭', reopened: '告警重新触发',
}
function stateLabel(s) {
  return STATE_LABELS[s] || s
}
function actionLabel(a) {
  return ACTION_LABELS[a] || a
}

async function loadState() {
  try {
    const { data } = await api.get(`/alerts/${route.params.id}/state`)
    Object.assign(handling, data)
  } catch {
    // 本地无记录的告警（仅存在于 Zabbix）没有状态机，保持默认
  }
}

async function doStateAction(act) {
  let reason = ''
  try {
    if (act.action === 'review') {
      const { value } = await ElMessageBox.prompt(
        '请填写复盘记录（根因、处理过程与改进措施，至少 5 个字，将记入留痕）：',
        '告警复盘',
        {
          inputType: 'textarea', inputPlaceholder: '根因：…；处理：…；改进：…',
          inputValidator: (v) => (v || '').trim().length >= 5 || '复盘记录至少 5 个字',
          confirmButtonText: '提交复盘',
        })
      reason = value.trim()
    } else if (act.action === 'release') {
      const { value } = await ElMessageBox.prompt(
        '放弃认领原因（将记入留痕）：', '放弃认领',
        { inputPlaceholder: '例如：交接给白班值班' })
      reason = (value || '').trim()
    } else {
      await ElMessageBox.confirm(`确认${act.label}该告警？`, act.label, { type: 'warning' })
    }
  } catch {
    return // 用户取消
  }
  try {
    const { data } = await api.post(`/alerts/${route.params.id}/state`,
                                    { action: act.action, reason })
    Object.assign(handling, data)
    Object.assign(alert, { handling_state: data.state, claimed_by: data.claimed_by })
    ElMessage.success(`已${act.label}`)
  } catch (e) {
    ElMessage.error(e.response?.data?.message || '操作失败')
  }
}

const result = computed(() => report.value?.result || {})
const preview = ref(null)
const isPreview = computed(() => !report.value && !!preview.value)
const metricCtx = computed(() =>
  report.value?.metric_context || preview.value?.metric_context || {})
const series = computed(() => metricCtx.value.series || [])
const logs = computed(() =>
  (report.value?.log_context?.logs || preview.value?.log_context?.logs || [])
    .map((l, i) => ({ ...l, _idx: i }))
)
const logPlatforms = computed(() =>
  report.value?.log_context?.platforms || preview.value?.log_context?.platforms || [])
const seriesStats = computed(() =>
  series.value.filter((s) => visibleSeries.value.includes(s.item_id))
)

const COLORS = ['#409eff', '#67c23a', '#e6a23c', '#f56c6c', '#9b59b6', '#1abc9c', '#e67e22', '#34495e', '#16a085', '#d35400']

const chartOption = computed(() => {
  const picked = seriesStats.value
  const alertTs = alert.occurred_at ? new Date(alert.occurred_at).getTime() : null
  const axisColor = theme.isDark ? '#c9d1d9' : '#606266'
  return {
    tooltip: { trigger: 'axis' },
    legend: { bottom: 0, type: 'scroll', textStyle: { color: axisColor } },
    grid: { left: 48, right: 18, top: 28, bottom: 56 },
    xAxis: {
      type: 'time',
      axisLabel: { color: axisColor, formatter: (v) => fmtTime(v).slice(11, 16) },
      axisLine: { lineStyle: { color: 'var(--el-border-color)' } },
    },
    yAxis: { type: 'value', axisLabel: { color: axisColor }, splitLine: { lineStyle: { color: 'var(--el-border-color-lighter)' } } },
    series: picked.map((s, idx) => ({
      name: s.name,
      type: 'line',
      smooth: true,
      showSymbol: false,
      sampling: 'lttb',
      itemStyle: { color: COLORS[idx % COLORS.length] },
      lineStyle: { width: 2 },
      areaStyle: { opacity: 0.06 },
      data: (s.points || []).map((p) => [p.ts * 1000, p.value]),
      markLine: idx === 0 && alertTs ? {
        symbol: 'none',
        lineStyle: { color: '#f56c6c', type: 'dashed', width: 2 },
        label: { formatter: '告警时刻', color: '#f56c6c', position: 'insideEndTop' },
        data: [{ xAxis: alertTs }],
      } : undefined,
    })),
  }
})

function changeColor(v) {
  if (v == null) return ''
  return v > 0 ? '#f56c6c' : '#67c23a'
}

function logLevelType(level) {
  const l = (level || '').toLowerCase()
  if (['error', 'err', 'fatal', 'crit', '严重', '错误'].some((x) => l.includes(x))) return 'danger'
  if (['warn', 'warning', '警告'].some((x) => l.includes(x))) return 'warning'
  return 'info'
}

function confidenceType(c) {
  const v = String(c || '').toLowerCase()
  if (v.includes('高') || v === 'high') return 'danger'
  if (v.includes('中') || v === 'medium') return 'warning'
  return 'info'
}

async function loadDetail() {
  const requestedId = route.params.id
  loading.value = true
  try {
    const { data } = await api.get(`/alerts/${route.params.id}`)
    if (requestedId !== route.params.id) return
    Object.assign(alert, data)
    report.value = data.report
    notifications.value = data.notifications
    visibleSeries.value = (data.report?.metric_context?.series || []).slice(0, 5).map((s) => s.item_id)
    if (!data.report) loadPreview()
    loadState()
  } finally {
    if (requestedId === route.params.id) loading.value = false
  }
}

// 无 AI 报告时拉取实时证据预览（指标近 5 分钟 / 日志近 1 小时）
async function loadPreview() {
  const requestedId = route.params.id
  try {
    const { data } = await api.get(`/alerts/${route.params.id}/preview`)
    if (requestedId !== route.params.id) return
    preview.value = data
    visibleSeries.value = (data.metric_context?.series || []).slice(0, 5).map((s) => s.item_id)
  } catch {
    if (requestedId !== route.params.id) return
    preview.value = null
  }
}

async function loadChannels() {
  const { data } = await api.get('/configs', { params: { type: 'notify_channel' } })
  channelOptions.value = data.filter((c) => c.enabled)
}

async function loadVmware() {
  const requestedId = route.params.id
  vmwareLoading.value = true
  vmware.reason = ''
  try {
    const { data } = await api.get(`/alerts/${route.params.id}/vmware`)
    if (requestedId !== route.params.id) return
    Object.assign(vmware, data)
  } catch (e) {
    if (requestedId !== route.params.id) return
    vmware.matched = false
    vmware.vm = null
    vmware.reason = e.response?.data?.message || '查询 VMware 信息失败'
  } finally {
    if (requestedId === route.params.id) vmwareLoading.value = false
  }
}

async function loadAsset() {
  const requestedId = route.params.id
  const ip = (alert.host_ip || '').trim()
  const host = (alert.host || '').trim()
  if (!ip && !host) {
    assetItems.value = []
    return
  }
  assetLoading.value = true
  try {
    const { data } = await api.get('/assets/lookup', {
      params: { ip: ip || undefined, hostname: host || undefined },
    })
    if (requestedId !== route.params.id) return
    assetItems.value = data.items || []
  } catch (e) {
    if (requestedId !== route.params.id) return
    assetItems.value = []
  } finally {
    if (requestedId === route.params.id) assetLoading.value = false
  }
}

function envLabel(env) {
  return { prod: '生产', staging: '预发', dev: '测试', office: '办公' }[env] || env
}

function matchLabel(t) {
  return {
    ip: 'IP 精确', 'ip-fuzzy': 'IP 模糊', identity: '身份标识',
    name: '名称', hostname: '主机名', fuzzy: '模糊匹配',
  }[t] || t || '-'
}

function goAsset(row) {
  router.push({ path: '/assets', query: { type: row.type_code, ci:row.id } })
}

async function runAnalyze() {
  analyzing.value = true
  try {
    // 后台异步执行：提交成功后进入轮询，直到 success/failed
    const params = selectedAgentId.value ? { agent_id: selectedAgentId.value } : {}
    await api.post(`/alerts/${route.params.id}/analyze`, null, { params })
    ElMessage.success('分析任务已提交，正在后台执行…')
    await loadDetail()
    startPolling()
  } catch (e) {
    if (e.response?.data?.code === 'analysis_busy') {
      ElMessage.info('分析进行中，页面将自动刷新结果')
      startPolling()
    } else if (e.response?.data?.message) {
      ElMessage.error(e.response.data.message)
    }
  } finally {
    analyzing.value = false
  }
}

function startPolling() {
  stopPolling()
  pollTimer = setInterval(async () => {
    try {
      await loadDetail()
      if (['success', 'failed'].includes(alert.analysis_status)) {
        stopPolling()
        loadState() // 分析完成后刷新处理状态（系统自动推进）
      }
    } catch (e) {
      // 单次轮询失败不致命；连续错误由定时器在下次继续，页面离开时 unmount 清理
    }
  }, 3000)
}
function stopPolling() {
  if (pollTimer) clearInterval(pollTimer)
  pollTimer = null
}

async function exportReport() {
  const resp = await api.get(`/reports/${report.value.id}/export`, { responseType: 'blob' })
  const url = URL.createObjectURL(resp.data)
  const a = document.createElement('a')
  a.href = url
  a.download = `myops-report-${alert.id}.md`
  a.click()
  URL.revokeObjectURL(url)
}

function openNotify() {
  notifyChannels.value = channelOptions.value.map((c) => c.provider)
  notifyVisible.value = true
}

async function doNotify() {
  if (!notifyChannels.value.length) {
    ElMessage.warning('请至少选择一个渠道')
    return
  }
  pushing.value = true
  try {
    await api.post(`/reports/${report.value.id}/notify`, { channels: notifyChannels.value })
    ElMessage.success('推送完成')
    notifyVisible.value = false
    await loadDetail()
  } finally {
    pushing.value = false
  }
}

// 证据链定位
function locate(ev) {
  const type = ev.type
  const ref = String(ev.ref || '')
  if (type === 'apm') {
    apmCard.value?.$el?.scrollIntoView({behavior:'smooth',block:'center'})
    return
  }
  if (type === 'metric') {
    metricCard.value?.$el?.scrollIntoView({ behavior: 'smooth', block: 'start' })
    const target = series.value.find((s) => ref.includes(s.name) || s.name.includes(ref.replace(/^.*?\s/, '')))
    if (target && !visibleSeries.value.includes(target.item_id)) {
      visibleSeries.value = [...visibleSeries.value, target.item_id]
    }
    ElMessage.info('已定位到指标趋势图')
    return
  }
  // 日志：按时间片段或内容片段匹配
  const rows = logTable.value?.$el?.querySelectorAll('.el-table__body tr') || []
  const key = ref.replace(/^L?\d*:?\s*/, '').trim()
  let idx = -1
  const list = logs.value
  for (let i = 0; i < list.length; i++) {
    const l = list[i]
    const hay = `${l.timestamp || fmtTime((l.ts || 0) * 1000)} ${l.message || ''}`
    if (key && hay.includes(key.slice(0, 12))) { idx = i; break }
  }
  if (idx >= 0 && rows[idx]) {
    activeEvidence.value = -1
    rows[idx].scrollIntoView({ behavior: 'smooth', block: 'center' })
    rows[idx].classList.add('log-row-flash')
    setTimeout(() => rows[idx].classList.remove('log-row-flash'), 1700)
    activeEvidence.value = result.value.evidence.indexOf(ev)
    ElMessage.success('已定位到关联日志')
  } else {
    ElMessage.info('该证据为模型引用的概括性信息，未匹配到单条日志')
  }
}

onMounted(async () => {
  await Promise.all([loadDetail(), loadChannels(), agentStore.load().catch(() => {})])
  if (alert.analysis_status === 'processing') startPolling()
  await Promise.all([loadVmware(), loadAsset(), loadImpact(), loadKbMatch()])
})

// 同一路由组件内切换告警时重新加载，避免展示上一条告警的数据
watch(() => route.params.id, async (id) => {
  if (!id) return
  stopPolling()
  Object.keys(alert).forEach((k) => delete alert[k])
  report.value = null
  preview.value = null
  notifications.value = []
  visibleSeries.value = []
  activeEvidence.value = -1
  vmware.matched = false
  vmware.vm = null
  vmware.reason = ''
  assetItems.value = []
  kbMatches.value = []
  Object.assign(impact, {
    matched: false, reason: '', host_ci: null, chain: [],
    affected_business_systems: [], owners: [], maintenance: [], missing_links: [],
    computed_ms: 0,
  })
  await loadDetail()
  if (alert.analysis_status === 'processing') startPolling()
  await Promise.all([loadVmware(), loadAsset(), loadImpact(), loadKbMatch()])
})
onBeforeUnmount(stopPolling)
</script>

<style scoped>
summary { cursor:pointer; margin-top:12px; color:var(--el-color-primary); font-size:13px }
.alert-head {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
.alert-title-row {
  display: flex;
  align-items: center;
  gap: 8px;
}
.alert-title {
  font-size: 17px;
  margin: 8px 0;
}
.alert-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 18px;
  font-size: 13px;
  color: var(--el-text-color-secondary);
}
.alert-meta .el-icon {
  vertical-align: -2px;
  margin-right: 2px;
}
.alert-head-actions {
  display: flex;
  gap: 8px;
  align-items: flex-start;
  flex-shrink: 0;
}
.analysis-error {
  margin-top: 8px;
  color: var(--el-color-danger);
  font-size: 12px;
}
.agent-tag-line {
  margin-bottom: 8px;
  font-size: 12px;
}
.series-chips {
  margin-bottom: 10px;
}
.cause-item {
  padding: 8px 0;
  border-bottom: 1px dashed var(--el-border-color-lighter);
}
.cause-head {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
}
.cause-reason {
  margin-top: 4px;
  font-size: 12px;
  padding-left: 2px;
}
.evidence-list {
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.evidence-line {
  font-size: 13px;
  padding: 6px 8px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 6px;
}
.evidence-line.active {
  border-color: var(--el-color-primary);
}
.evidence-ref {
  font-size: 12px;
}
.evidence-summary {
  margin-top: 2px;
}
.section-text {
  font-size: 13px;
  line-height: 1.7;
}
.step-list {
  margin: 0;
  padding-left: 20px;
  font-size: 13px;
  line-height: 1.9;
}
.notify-resp {
  font-size: 12px;
  word-break: break-all;
}
/* ---------- 业务影响 ---------- */
.impact-summary {
  display: flex;
  flex-wrap: wrap;
  gap: 26px;
  margin-bottom: 6px;
}
.impact-cell {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}
.impact-label {
  font-size: 13px;
  color: var(--el-text-color-secondary);
}
.impact-tag {
  margin-right: 2px;
}
.impact-chain {
  margin-top: 12px;
  padding: 10px 12px;
  background: var(--el-fill-color-lighter);
  border-radius: 8px;
}
.chain-layer {
  display: flex;
  align-items: center;
  gap: 10px;
}
.chain-depth {
  flex-shrink: 0;
  width: 30px;
  font-size: 12px;
  font-weight: 600;
  color: var(--el-text-color-placeholder);
}
.chain-nodes {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.chain-node {
  padding: 6px 10px;
  border: 1px solid var(--el-border-color);
  border-radius: 6px;
  background: var(--el-bg-color);
  min-width: 170px;
}
.chain-node.chain-root {
  border-color: var(--el-color-danger);
}
.chain-node-name {
  font-size: 13px;
  font-weight: 600;
}
.chain-node-detail {
  font-size: 12px;
  color: var(--el-text-color-regular);
  margin-top: 2px;
  word-break: break-all;
}
.chain-node-meta {
  font-size: 12px;
  color: var(--el-text-color-secondary);
  margin-top: 2px;
}
.chain-arrow {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 3px 0 3px 30px;
  font-size: 12px;
  color: var(--el-color-danger);
}
.missing-link {
  font-size: 12px;
  line-height: 1.7;
}
/* ---------- 相似历史事件 ---------- */
.kb-match-item {
  padding: 8px 10px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 6px;
  margin-bottom: 8px;
  cursor: pointer;
  transition: border-color 0.2s;
}
.kb-match-item:hover {
  border-color: var(--el-color-primary);
}
.kb-match-head {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
}
.kb-match-title {
  flex-shrink: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.kb-match-sim {
  margin-left: auto;
  width: 70px;
  flex-shrink: 0;
}
.kb-match-sim-text {
  flex-shrink: 0;
  font-size: 12px;
  color: var(--el-text-color-secondary);
  width: 42px;
  text-align: right;
}
.kb-match-line {
  font-size: 12px;
  color: var(--el-text-color-regular);
  margin-top: 4px;
  line-height: 1.6;
}
.kb-outcome {
  color: var(--el-color-success);
}
/* 故障处理脚本 */
.script-toolbar {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 8px;
}
.script-pre {
  margin: 0;
  padding: 12px;
  max-height: 320px;
  overflow: auto;
  background: var(--el-fill-color-light);
  border-radius: 6px;
  font-size: 12px;
  line-height: 1.65;
  white-space: pre-wrap;
  word-break: break-all;
}
.script-hint {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
.script-notes {
  margin: 0;
  padding-left: 18px;
  line-height: 1.8;
  font-size: 13px;
}
@media (max-width: 768px) {
  .alert-head-actions {
    width: 100%;
  }
  .alert-head-actions .el-button {
    flex: 1;
  }
}
</style>
