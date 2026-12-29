<template>
  <el-card class="panel" shadow="never">
    <template #header>
      <div class="card-header-flex">
        <span>历史进程 · Top 10</span>
        <div class="controls">
          <el-radio-group v-model="recent" size="small" @change="load">
            <el-radio-button :label="false">告警前后 15 分钟</el-radio-button>
            <el-radio-button :label="true">最近 15 分钟</el-radio-button>
          </el-radio-group>
          <el-button size="small" :loading="loading" @click="load">刷新</el-button>
        </div>
      </div>
    </template>
    <div v-loading="loading" class="content">
      <el-alert v-if="recent" type="info" :closable="false" title="当前主机近况，仅供对照，不作为历史告警的分析证据。" />
      <template v-if="data.count">
        <div class="controls summary">
          <strong>{{ data.host }}</strong>
          <span>{{ stamp(data.start) }} 至 {{ stamp(data.end) }} · {{ data.count }} 个快照</span>
        </div>
        <div class="controls">
          <el-radio-group v-model="field" size="small">
            <el-radio-button v-for="col in fields" :key="col.key" :label="col.key">{{ col.name }}</el-radio-button>
          </el-radio-group>
          <el-select v-model="selected" size="small" style="width:215px" aria-label="选择采样时间">
            <el-option label="窗口峰值" :value="0" />
            <el-option v-for="frame in data.frames" :key="frame.ts" :value="frame.ts" :label="stamp(frame.ts)" />
          </el-select>
        </div>
        <el-table :data="rows" stripe size="small" empty-text="此项没有正值样本" style="margin-top:12px">
          <el-table-column label="进程" prop="name" min-width="138" show-overflow-tooltip />
          <el-table-column prop="pid" label="PID" width="82" />
          <el-table-column v-for="col in fields" :key="col.key" :label="col.title" width="108" align="right">
            <template #default="{row}">
              <span :class="{ focus: field === col.key }">{{ display(row[col.key], col.scale) }}</span>
            </template>
          </el-table-column>
          <el-table-column label="线程" prop="threads" width="70" align="right" />
          <el-table-column label="采样时间" width="176">
            <template #default="{row}">{{ stamp(row.ts) }}</template>
          </el-table-column>
        </el-table>
        <p class="text-muted">按所选指标排序，其他数值来自同一采样时刻。CPU 按单核计，可超过 100%。Windows 读写包含非磁盘操作。未入榜不代表用量为零。</p>
      </template>
      <el-empty v-else-if="!loading" :description="data.reason || '没有进程快照'" :image-size="52" />
    </div>
  </el-card>
</template>
<script setup>
import { ref, computed, watch } from 'vue'
import api from '../utils/api'

const props = defineProps({ eventId: { type: [String, Number], required: true } })
const recent = ref(false)
const loading = ref(false)
const selected = ref(0)
const field = ref('cpu_pct')
const data = ref({})
const fields = [
  { key: 'cpu_pct', name: 'CPU', title: 'CPU %' },
  { key: 'rss_mb', name: '内存', title: '内存 MiB' },
  { key: 'read_bps', name: '读取', title: '读 KiB/s', scale: 1024 },
  { key: 'write_bps', name: '写入', title: '写 KiB/s', scale: 1024 },
]
const stamp = ts => new Date(ts * 1000).toLocaleString('zh-CN', { hour12: false })
const display = (value, scale = 1) => value == null ? '—' : (value / scale).toFixed(2)
const rows = computed(() => {
  const key = field.value
  if (!selected.value) return data.value.ranks?.[key] || []
  const frame = data.value.frames?.find(f => f.ts === selected.value)
  return (frame?.rows || []).filter(r => r[key] > 0).sort((a,b) => b[key] - a[key]).slice(0,10)
})
let request = 0
async function load() {
  const id = ++request
  loading.value = true
  data.value = {}
  selected.value = 0
  try {
    const response = await api.get('/alerts/' + encodeURIComponent(props.eventId) + '/processes',
      { params: { recent: recent.value } })
    if (id === request) data.value = response.data
  } catch {
    if (id === request) data.value = { reason: '无法获取进程快照，请检查权限或重试' }
  } finally {
    if (id === request) loading.value = false
  }
}
watch(() => props.eventId, () => { recent.value = false; load() }, { immediate: true })
</script>
<style scoped>
.controls { display:flex; gap:10px; flex-wrap:wrap; align-items:center }
.content { min-height:90px }
.summary { font-size:13px; margin-bottom:14px; color:var(--el-text-color-regular) }
.focus { color:var(--el-color-primary); font-weight:600 }
.el-alert { margin-bottom:12px }
</style>
