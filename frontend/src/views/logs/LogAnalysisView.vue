<template>
  <div class="page-container">
    <div class="page-head">
      <h2 class="page-title">日志分析</h2>
      <div>
        <el-button :disabled="!result" :loading="exporting" @click="exportCsv">导出分析结果</el-button>
        <el-button type="success" :loading="aiLoading" @click="runAi">AI 分析</el-button>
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
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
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
const aiLoading = ref(false)
const aiResult = ref(null)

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
  aiResult.value = null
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

async function runAi() {
  if (!form.range || form.range.length !== 2) {
    ElMessage.warning('请选择时间范围')
    return
  }
  aiLoading.value = true
  aiResult.value = null
  try {
    const [start, end] = form.range
    const { data } = await api.post('/logs/analysis/ai', {
      platform: 'openobserve',
      stream: form.stream,
      hosts: form.hosts.join(','),
      start: start ? start.toISOString() : '',
      end: end ? end.toISOString() : '',
    }, { timeout: 180000 })
    aiResult.value = data
  } catch (err) {
    ElMessage.error(err?.response?.data?.message || 'AI 分析失败，请稍后重试')
  } finally {
    aiLoading.value = false
  }
}

function downloadAi() {
  const markdown = aiResult.value?.markdown
  if (!markdown) return
  const blob = new Blob([markdown], { type: 'text/markdown;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `log-ai-report-${form.stream}-${Date.now()}.md`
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
  aiResult.value = null
  loadHosts()
}

onMounted(async () => {
  await Promise.all([loadStreams(), loadHosts()])
  run()
})
</script>

<style scoped>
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
