<template>
  <el-card shadow="never">
    <div class="toolbar">
      <el-input v-model="filters.host" placeholder="主机 / IP / 描述 / 事件 ID" clearable
                style="width: 220px" @keyup.enter="reload()" :prefix-icon="Search" />
      <el-select v-model="filters.severities" placeholder="级别（可多选）" multiple collapse-tags
                 collapse-tags-tooltip clearable style="width: 200px" @change="reload()">
        <el-option v-for="s in SEVERITY_OPTIONS" :key="s.value" :label="s.label" :value="s.value" />
      </el-select>
      <el-button type="primary" :icon="Search" @click="reload()">查询</el-button>
      <el-button :icon="Refresh" @click="reset">重置</el-button>
      <span class="flex-grow" />
      <el-button :icon="RefreshRight" :loading="loading" @click="reload(page)">刷新</el-button>
      <span class="text-muted" style="margin-left:8px;font-size:12px">
        共 {{ total }} 条
      </span>
      <el-popconfirm v-if="canIgnore && selectedIds.length"
                     :title="`确认忽略选中的 ${selectedIds.length} 条告警？`"
                     @confirm="acknowledgeBatch">
        <template #reference>
          <el-button type="success" :icon="Check" :loading="batchLoading">
            批量忽略 ({{ selectedIds.length }})
          </el-button>
        </template>
      </el-popconfirm>
    </div>

    <el-table :data="rows" v-loading="loading" stripe style="width: 100%"
              @selection-change="onSelectionChange" ref="tableRef">
      <el-table-column v-if="canIgnore" type="selection" width="48" align="center" />
      <el-table-column label="主机" min-width="120" show-overflow-tooltip>
        <template #default="{ row }">
          <el-link type="primary" @click="$router.push(`/alerts/${row.event_id}`)">
            {{ row.host || '-' }}
          </el-link>
        </template>
      </el-table-column>
      <el-table-column label="主机 IP" width="140" show-overflow-tooltip>
        <template #default="{ row }">
          <span class="mono">{{ row.host_ip || '-' }}</span>
        </template>
      </el-table-column>
      <el-table-column label="问题描述" min-width="230">
        <template #default="{ row }">
          <div>{{ row.title }}</div>
          <span class="text-muted">事件 {{ row.event_id }}</span>
        </template>
      </el-table-column>
      <el-table-column label="处理状态" width="100" align="center">
        <template #default="{ row }">
          <el-tooltip v-if="row.claimed_by" :content="`处理人：${row.claimed_by}`"
                      placement="top">
            <el-tag size="small" :type="handlingTag(row.handling_state).type" effect="plain">
              {{ handlingTag(row.handling_state).label }}
            </el-tag>
          </el-tooltip>
          <el-tag v-else size="small" :type="handlingTag(row.handling_state).type" effect="plain">
            {{ handlingTag(row.handling_state).label }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="级别" width="92">
        <template #default="{ row }">
          <el-tag :type="severityTag(row.severity)" size="small">{{ row.severity || '未分级' }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column v-if="showNoise" label="降噪" width="120" align="center">
        <template #default="{ row }">
          <el-tag v-if="row.suppressed" type="info" size="small" effect="plain"
                  :title="row.suppress_reason">已抑制</el-tag>
          <el-tag v-else-if="row.dedup_count" type="warning" size="small" effect="plain">
            去重 {{ row.dedup_count }}
          </el-tag>
          <span v-else class="text-muted" style="font-size:12px">-</span>
        </template>
      </el-table-column>
      <el-table-column label="发生时间" width="170">
        <template #default="{ row }">{{ fmtTime(row.occurred_at) }}</template>
      </el-table-column>
      <el-table-column v-if="showRecoveredAt" label="恢复时间" width="170">
        <template #default="{ row }">{{ fmtTime(row.recovered_at) }}</template>
      </el-table-column>
      <el-table-column label="操作" :width="showAcknowledge ? 188 : 76" fixed="right">
        <template #default="{ row }">
          <AlertRowActions :row="row" :active="showAcknowledge" @ignore="acknowledge" @analyze="analyze" />
        </template>
      </el-table-column>
      <template #empty>
        <el-empty :description="emptyText" />
      </template>
    </el-table>
    <div class="pager" v-if="total > pageSize">
      <el-pagination :current-page="page" :page-size="pageSize" :total="total" :pager-count="5"
                     layout="prev, pager, next" @current-change="reload" />
    </div>
  </el-card>
</template>

<script setup>
import AlertRowActions from './AlertRowActions.vue'
import { useAuthStore } from '../stores/auth'
import { computed, onMounted, reactive, ref } from 'vue'
import { useAlertActions } from '../composables/useAlertActions'
import { Check, Refresh, RefreshRight, Search } from '@element-plus/icons-vue'
import api from '../utils/api'
import { fmtTime, severityTag, SEVERITY_OPTIONS } from '../utils/format'

// 处理状态机标签（与后端 alert_state_service STATE_META 对应）
const HANDLING_TAG = {
  new: { label: '已接入', type: 'info' },
  claimed: { label: '已认领', type: 'primary' },
  analyzed: { label: '已分析', type: 'primary' },
  handling: { label: '处置中', type: 'warning' },
  resolved: { label: '已恢复', type: 'success' },
  reviewed: { label: '已复盘', type: 'success' },
  ignored: { label: '已忽略', type: 'info' },
}

function handlingTag(state) {
  return HANDLING_TAG[state] || { label: state || '已接入', type: 'info' }
}

const props = defineProps({
  hostIp: {type:String,default:''},
  status: { type: String, default: 'problem' },
  // 是否显示"降噪"列（未恢复告警列表）
  showNoise: { type: Boolean, default: false },
  // 是否显示"恢复时间"列（已恢复告警列表）
  showRecoveredAt: { type: Boolean, default: false },
  // 是否显示确认/分析/批量确认等处置操作
  showAcknowledge: { type: Boolean, default: false },
  emptyText: { type: String, default: '暂无告警' },
  extraHint: { type: String, default: '' },
})

const auth = useAuthStore()
const canIgnore = computed(() => props.showAcknowledge && auth.has('alert.acknowledge'))
const page = ref(1)
const pageSize = 50
let requestId = 0
const rows = ref([])
const total = ref(0)
const loading = ref(false)
const filters = reactive({ host: '', severities: [] })
const tableRef = ref(null)
const selectedIds = ref([])
const batchLoading = ref(false)

function onSelectionChange(selection) {
  selectedIds.value = selection.map((r) => r.event_id)
}

async function reload(target = 1) {
  const id = ++requestId
  loading.value = true
  try {
    const params = { status: props.status, page: target, page_size: pageSize,
      sort: props.status === 'problem' ? 'severity' : undefined }
    if (props.hostIp) params.host_ip = props.hostIp
    if (filters.host.trim()) params.host = filters.host.trim()
    if (filters.severities && filters.severities.length) {
      params.severities = filters.severities
    }
    const { data } = await api.get('/alerts', { params })
    if (id !== requestId) return
    const last = Math.max(1, Math.ceil(data.total / pageSize))
    if (target > last) return reload(last)
    page.value = target
    rows.value = data.items.map((r) => ({ ...r, _analyzing: false, _acknowledging: false }))
    total.value = data.total
    selectedIds.value = []
    tableRef.value?.clearSelection()
  } finally {
    if (id === requestId) loading.value = false
  }
}

function reset() {
  Object.assign(filters, { host: '', severities: [] })
  reload()
}

const { analyze, acknowledge, acknowledgeBatch } = useAlertActions(
  () => reload(page.value), selectedIds, batchLoading,
)

onMounted(reload)
</script>
