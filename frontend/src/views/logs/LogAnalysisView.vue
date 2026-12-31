<template>
  <div class="page-container">
    <div class="page-head">
      <h2 class="page-title">日志分析</h2>
      <div>
        <el-button :disabled="!result" :loading="exporting" @click="exportCsv">导出分析结果</el-button>
        <template v-if="auth.has('analysis.run')">
          <el-button :disabled="submitting" @click="showHistory">分析历史</el-button>
          <el-button type="success" :loading="submitting" @click="runAi">{{ active ? '查看分析进度' : 'AI 分析' }}</el-button>
        </template>
        <el-button type="primary" :loading="loading" @click="run">开始分析</el-button>
      </div>
    </div>

    <el-card shadow="never" class="filter-card">
      <el-form :inline="true" class="filter-form">
        <el-form-item label="日志类型">
          <el-select v-model="form.stream" style="width: 200px" @change="onTypeChange">
            <el-option v-for="t in logTypes" :key="t.value" :label="t.label" :value="t.value" />
          </el-select>
        </el-form-item>
        <el-form-item label="主机">
          <el-select v-model="form.hosts" multiple collapse-tags collapse-tags-tooltip
                     filterable allow-create default-first-option placeholder="全部主机（可按 IP 搜索）"
                     style="width: 220px" v-loading="hostsLoading">
            <el-option v-for="h in hostOptions" :key="h" :label="hostLabel(h)" :value="h" />
          </el-select>
        </el-form-item>
        <el-form-item label="时间范围">
          <el-date-picker v-model="form.range" type="datetimerange"
                          start-placeholder="开始时间" end-placeholder="结束时间"
                          :shortcuts="shortcuts" range-separator="至"
                          style="width: 380px" />
        </el-form-item>
      </el-form>
      <el-alert v-if="result?.truncated" type="warning" :closable="false" show-icon
                title="数据量较大，本次仅分析最近 5000 条日志，建议缩小时间范围以获得完整结果" />
    </el-card>

    <LogAnalysisResult :result="result" />

    <el-drawer v-model="panel" size="min(760px, 100vw)" append-to-body title="日志 AI 分析">
      <div class="ai-toolbar">
        <el-radio-group v-model="tab">
          <el-radio-button value="report" :disabled="!job && !submitting && !error">分析结果</el-radio-button>
          <el-radio-button value="history" @click="loadHistory">历史记录</el-radio-button>
        </el-radio-group>
        <el-button v-if="active" type="primary" plain @click="openJob(active)">查看进行中任务</el-button>
        <el-button v-else-if="job && tab==='report'" :disabled="submitting" @click="retry">按原条件重新分析</el-button>
      </div>
      <el-alert v-if="error" type="error" :closable="false" :title="error" show-icon>
        <el-button link type="primary" @click="showHistory">刷新历史记录</el-button>
      </el-alert>
      <div v-if="tab==='history'" v-loading="historyBusy">
        <p class="ai-meta">仅显示你的最近 30 次分析。查看和下载已有报告不会再次调用模型。</p>
        <el-empty v-if="!history.length && !historyBusy" description="暂无分析记录" />
        <button v-for="row in history" :key="row.id" class="history-item" @click="openJob(row)">
          <div class="ai-head"><strong>{{ row.params.stream }} · {{ scopeText(row) }}</strong>
            <el-tag :type="row.stage==='done'?'success':row.stage==='failed'?'danger':'primary'">{{ stages[row.stage] }}</el-tag>
          </div>
          <div class="range">{{ rangeText(row) }}</div>
          <small>任务 #{{ row.id }} · {{ new Date(row.started).toLocaleString() }} · {{ row.elapsed }} 秒</small>
        </button>
      </div>
      <template v-else>
        <div v-if="job" class="job-context">
          <strong>#{{ job.id }}　{{ job.params.stream }} · {{ scopeText(job) }}</strong>
          <div class="range">{{ rangeText(job) }}</div>
        </div>
        <div v-if="submitting || isRunning(job)" class="job-progress" role="status">
          <div class="ai-head"><b>{{ submitting ? '正在提交' : stages[job.stage] }}</b><span>已用 {{ elapsed }} 秒</span></div>
          <el-progress :percentage="100" :indeterminate="true" :show-text="false" />
          <small>关闭面板后任务继续运行，稍后可从历史记录查看。</small>
        </div>
        <el-alert v-if="job?.stage==='failed'" type="error" show-icon :closable="false"
          :title="'分析失败 · '+job.elapsed+' 秒'" :description="job.error" />
        <el-alert v-if="aiResult?.meta.truncated" title="仅分析最近 5000 条日志，可缩小时间范围进一步排查。" type="warning" :closable="false" />
    <el-card v-if="aiResult" shadow="never" class="ai-card">
      <template #header>
        <div class="ai-head">
          <div class="ai-title">
            <span>AI 分析报告</span>
            <el-tag :type="aiSeverityType(aiResult.report.severity)" size="small" effect="dark">
              {{ aiResult.report.severity }}
            </el-tag>
          </div>
          <el-button link type="primary" @click="downloadAi">下载 Markdown</el-button>
        </div>
      </template>

      <div class="ai-summary">{{ aiResult.report.summary }}</div>
      <div class="ai-meta">
        模型：{{ aiResult.meta.provider || '-' }} / {{ aiResult.meta.model || '-' }} ·
        分析日志：{{ aiResult.meta.log_total }} 条 ·
        耗时：{{ ((aiResult.meta.duration_ms || 0) / 1000).toFixed(1) }}s
      </div>

      <template v-if="(aiResult.report.key_findings || []).length">
        <h4 class="ai-section-title">关键发现</h4>
        <div v-for="(f, i) in aiResult.report.key_findings" :key="i" class="ai-finding">
          <div class="ai-finding-head">
            <el-tag size="small" :type="findingTagType(f.severity)" effect="plain">
              {{ f.severity || '中' }}
            </el-tag>
            <span class="ai-finding-title">{{ f.title }}</span>
          </div>
          <div v-if="f.detail" class="ai-finding-body">{{ f.detail }}</div>
          <div v-if="f.evidence" class="ai-evidence">证据：{{ f.evidence }}</div>
        </div>
      </template>

      <template v-if="(aiResult.report.root_causes || []).length">
        <h4 class="ai-section-title">可能根因</h4>
        <ul class="ai-list">
          <li v-for="(c, i) in aiResult.report.root_causes" :key="i">
            <strong>{{ c.cause }}</strong>
            <span class="ai-cause-meta">（置信度 {{ c.confidence || '-' }}）</span>
            <span v-if="c.reason">：{{ c.reason }}</span>
          </li>
        </ul>
      </template>

      <template v-if="(aiResult.report.recommendations || []).length">
        <h4 class="ai-section-title">处置建议</h4>
        <ol class="ai-list">
          <li v-for="(item, i) in aiResult.report.recommendations" :key="i">{{ item }}</li>
        </ol>
      </template>

      <template v-if="(aiResult.report.prevention || []).length">
        <h4 class="ai-section-title">预防建议</h4>
        <ol class="ai-list">
          <li v-for="(item, i) in aiResult.report.prevention" :key="i">{{ item }}</li>
        </ol>
      </template>
    </el-card>
      </template>
    </el-drawer>
  </div>
</template>

<script setup>
import { useAuthStore } from '../../stores/auth'
import { computed, onUnmounted, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import api from '../../utils/api'
import LogAnalysisResult from './LogAnalysisResult.vue'

const LOG_TYPES = [
  { value: 'nginx', label: 'Nginx 访问日志' },
  { value: 'linux', label: 'Linux 系统日志' },
  { value: 'windows', label: 'Windows 事件日志' },
  { value: 'default', label: '应用日志' },
]

const form = reactive({
  stream: 'nginx',
  hosts: [],
  range: [new Date(Date.now() - 6 * 3600 * 1000), new Date()],
})
const logTypes = ref([...LOG_TYPES])
const hostOptions = ref([])
const hostIps = ref({})
const hostsLoading = ref(false)
const loading = ref(false)

function hostLabel(h) {
  const ip = hostIps.value[h]
  return ip ? `${h}（${ip}）` : h
}
const exporting = ref(false)
const result = ref(null)
const auth = useAuthStore()
const endpoint = '/logs/analysis/jobs'
const stages = { queued:'等待处理', fetch:'读取日志', stats:'汇总统计', model:'模型分析中', repair:'校验并修复模型输出', render:'生成报告', done:'已完成', failed:'失败' }
const job = ref(null)
const active = ref(null)
const aiResult = computed(() => job.value?.result)
const panel = ref(false)
const tab = ref('report')
const history = ref([])
const error = ref('')
const submitting = ref(false)
const historyBusy = ref(false)
const elapsed = ref(0)
const isRunning = row => row && !['done','failed'].includes(row.stage)
const scopeText = row => row.params.hosts.join('、') || '全部主机'
const rangeText = row => [row.params.start_ts,row.params.end_ts].map(t => new Date(t*1000).toLocaleString()).join(' 至 ')
const request = { _silentError: true, timeout: 15000 }
let timer, ticker, seq = 0, historySeq = 0, disposed = false
function stop() {
  clearTimeout(timer)
  clearInterval(ticker)
  seq++
}
onUnmounted(() => { disposed = true; stop() })

function explain(e) {
  return e.response?.data?.message || '连接中断，请刷新历史记录确认任务状态，避免重复提交。'
}

async function loadHistory() {
  const token = ++historySeq
  historyBusy.value = true
  error.value = ''
  try {
    const { data } = await api.get(endpoint, request)
    if (token !== historySeq || disposed) return
    history.value = data
    active.value = data.find(isRunning) || null
  } catch (e) {
    if (token === historySeq) error.value = explain(e)
  } finally {
    if (token === historySeq) historyBusy.value = false
  }
}
function showHistory() {
  panel.value = true
  tab.value = 'history'
  loadHistory()
}

function openJob(row) {
  stop()
  const token = seq
  panel.value = true
  tab.value = 'report'
  error.value = ''
  job.value = row
  elapsed.value = row.elapsed
  let failures = 0
  if (isRunning(row)) {
    active.value = row
    ticker = setInterval(() => elapsed.value++, 1000)
  }
  async function refresh() {
    if (disposed || seq !== token) return
    try {
      const {data} = await api.get(endpoint + '/' + row.id, request)
      if (disposed || seq !== token) return
      job.value = data
      elapsed.value = data.elapsed
      failures = 0
      error.value = ''
      if (isRunning(data)) {
        timer = setTimeout(refresh, 1800)
        return
      }
      stop()
      if (active.value?.id === row.id) active.value = null
      if (tab.value === 'history') loadHistory()
      if (!panel.value && isRunning(row)) {
        if (data.stage === 'done') ElMessage.success('日志 AI 分析已完成，可在分析历史中查看')
        else ElMessage.error(data.error)
      }
    } catch (e) {
      if (disposed || seq !== token) return
      if (++failures < 3 && !e.response) {
        timer = setTimeout(refresh, 2500)
      } else {
        stop()
        job.value = null
        error.value = explain(e)
      }
    }
  }
  refresh()
}

async function submit(params) {
  if (submitting.value) return
  if (active.value) return openJob(active.value)
  stop()
  historySeq++
  historyBusy.value = false
  tab.value = 'report'
  panel.value = true
  job.value = null
  elapsed.value = 0
  error.value = ''
  submitting.value = true
  try {
    const {data} = await api.post(endpoint, params, request)
    if (!disposed) {
      const wasOpen = panel.value
      openJob(data)
      panel.value = wasOpen
    }
  } catch (e) {
    error.value = explain(e)
  } finally {
    submitting.value = false
  }
}
function retry() {
  const p = job.value.params
  submit({platform:p.platform, stream:p.stream, hosts:p.hosts.join(','), keyword:p.keyword,
    start:new Date(p.start_ts*1000).toISOString(), end:new Date(p.end_ts*1000).toISOString()})
}
function runAi() {
  if (active.value) return openJob(active.value)
  if (form.range?.length !== 2) return ElMessage.warning('请选择时间范围')
  submit(queryParams())
}


function aiSeverityType(severity) {
  if (severity === '严重') return 'danger'
  if (severity === '警告') return 'warning'
  if (severity === '正常') return 'success'
  return 'info'
}

function findingTagType(severity) {
  if (severity === '高') return 'danger'
  if (severity === '中') return 'warning'
  return 'info'
}

const shortcuts = [
  { text: '最近 1 小时', value: () => [new Date(Date.now() - 3600e3), new Date()] },
  { text: '最近 6 小时', value: () => [new Date(Date.now() - 6 * 3600e3), new Date()] },
  { text: '最近 24 小时', value: () => [new Date(Date.now() - 24 * 3600e3), new Date()] },
  { text: '最近 7 天', value: () => [new Date(Date.now() - 7 * 24 * 3600e3), new Date()] },
]

function queryParams() {
  const [start, end] = form.range || []
  return {
    platform: 'openobserve',
    stream: form.stream,
    hosts: form.hosts.join(','),
    start: start ? start.toISOString() : '',
    end: end ? end.toISOString() : '',
  }
}

async function run() {
  if (!form.range || form.range.length !== 2) {
    ElMessage.warning('请选择时间范围')
    return
  }
  loading.value = true
  try {
    const { data } = await api.get('/logs/analysis', { params: queryParams() })
    result.value = data
    if (!data.total) ElMessage.info('所选条件下没有日志数据')
  } catch (err) {
    ElMessage.error(err?.response?.data?.message || '分析失败，请稍后重试')
  } finally {
    loading.value = false
  }
}

function downloadAi() {
  const markdown = aiResult.value?.markdown
  if (!markdown) return
  const blob = new Blob([markdown], { type: 'text/markdown;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `log-ai-report-${aiResult.value.meta.stream}-${job.value.id}-${Date.now()}.md`
  link.click()
  URL.revokeObjectURL(url)
}

async function exportCsv() {
  exporting.value = true
  try {
    const { data } = await api.get('/logs/analysis/export', {
      params: queryParams(),
      responseType: 'blob',
    })
    const url = URL.createObjectURL(new Blob([data], { type: 'text/csv;charset=utf-8' }))
    const link = document.createElement('a')
    link.href = url
    link.download = `log-analysis-${form.stream}-${Date.now()}.csv`
    link.click()
    URL.revokeObjectURL(url)
    ElMessage.success('已导出分析结果')
  } catch (err) {
    ElMessage.error('导出失败，请稍后重试')
  } finally {
    exporting.value = false
  }
}

async function loadStreams() {
  try {
    const { data } = await api.get('/logs/streams', { params: { platform: 'openobserve' } })
    const dynamic = (data.streams || []).map((s) => {
      const known = LOG_TYPES.find((t) => t.value === s)
      return { value: s, label: known ? known.label : s }
    })
    logTypes.value = dynamic.length ? dynamic : [...LOG_TYPES]
    if (dynamic.length && !dynamic.some((t) => t.value === form.stream)) {
      form.stream = dynamic[0].value
    }
  } catch (e) {
    logTypes.value = [...LOG_TYPES]
  }
}

async function loadHosts() {
  hostsLoading.value = true
  try {
    const { data } = await api.get('/logs/filters', {
      params: { platform: 'openobserve', stream: form.stream, hours: 24 },
    })
    hostOptions.value = data.hosts || []
    hostIps.value = data.host_ips || {}
  } catch (e) {
    hostOptions.value = []
  } finally {
    hostsLoading.value = false
  }
}

function onTypeChange() {
  form.hosts = []
  loadHosts()
}

onMounted(async () => {
  if (auth.has('analysis.run')) loadHistory()
  await Promise.all([loadStreams(), loadHosts()])
  run()
})
</script>

<style scoped>
.ai-toolbar, .job-progress, .job-context, .history-item {
  margin-bottom: 16px;
  overflow-wrap: anywhere;
}
.ai-toolbar {display:flex;justify-content:space-between;gap:10px;flex-wrap:wrap}
.history-item,.job-progress,.job-context {
  display:block;width:100%;text-align:left;box-sizing:border-box;
  padding:16px;border-radius:10px;border:1px solid var(--el-border-color-light);
  background:var(--el-fill-color-blank);color:var(--el-text-color-primary);
}
.history-item {cursor:pointer;font:inherit}
.history-item:hover {border-color:var(--el-color-primary)}
.job-context {background:var(--el-fill-color-light)}
.job-progress .el-progress {margin:16px 0}
.range {margin:8px 0;font-size:13px;color:var(--el-text-color-regular)}
small {color:var(--el-text-color-secondary)}
.ai-card {overflow-wrap:anywhere}

.page-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px;
}

.page-head .page-title {
  margin: 0;
}

.filter-card {
  margin-bottom: 12px;
}

.filter-form {
  margin-bottom: -18px;
}

.ai-card {
  margin-top: 12px;
}

.ai-head,
.ai-title {
  display: flex;
  align-items: center;
  gap: 8px;
}

.ai-head {
  justify-content: space-between;
  font-weight: 600;
}

.ai-summary {
  font-size: 15px;
  font-weight: 600;
  line-height: 1.6;
  margin-bottom: 8px;
}

.ai-meta {
  font-size: 12px;
  color: var(--el-text-color-secondary);
  margin-bottom: 12px;
}

.ai-section-title {
  margin: 16px 0 8px;
  font-size: 14px;
}

.ai-finding {
  padding: 8px 12px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 6px;
  margin-bottom: 8px;
}

.ai-finding-head {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 4px;
}

.ai-finding-title {
  font-weight: 600;
}

.ai-finding-body {
  font-size: 13px;
  line-height: 1.6;
}

.ai-evidence {
  margin-top: 4px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.ai-list {
  margin: 0;
  padding-left: 20px;
  line-height: 1.8;
  font-size: 13px;
}

.ai-cause-meta {
  color: var(--el-text-color-secondary);
  font-size: 12px;
}
</style>
