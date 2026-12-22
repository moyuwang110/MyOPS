<template>
  <div class="page-container">
    <div class="page-head">
      <h2 class="page-title">日志分析</h2>
      <div>
        <el-button :disabled="!result" :loading="exporting" @click="exportCsv">导出分析结果</el-button>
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
                     filterable allow-create default-first-option placeholder="全部主机"
                     style="width: 220px" v-loading="hostsLoading">
            <el-option v-for="h in hostOptions" :key="h" :label="h" :value="h" />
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
const hostsLoading = ref(false)
const loading = ref(false)
const exporting = ref(false)
const result = ref(null)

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
</style>
