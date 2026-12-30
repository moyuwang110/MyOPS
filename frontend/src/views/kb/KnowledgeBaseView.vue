<template>
  <div class="page-container">
    <!-- 统计 + 操作 -->
    <el-card shadow="never">
      <div class="stats-row">
        <div class="stat-item">
          <span class="stat-num">{{ stats.total }}</span>
          <span class="stat-label">知识总数</span>
        </div>
        <div class="stat-item">
          <span class="stat-num stat-approved">{{ stats.by_status?.approved || 0 }}</span>
          <span class="stat-label">已审核</span>
        </div>
        <div class="stat-item">
          <span class="stat-num stat-draft">{{ stats.by_status?.draft || 0 }}</span>
          <span class="stat-label">待审核</span>
        </div>
        <div class="stat-item">
          <span class="stat-num stat-archived">{{ stats.by_status?.archived || 0 }}</span>
          <span class="stat-label">已归档</span>
        </div>
        <span style="flex:1"></span>
        <el-button v-if="auth.has('kb.edit')" type="danger" plain :disabled="!selected.length || loading" :loading="deleting" @click="deleteSelected">批量删除（{{ selected.length }}）</el-button>
        <el-button :icon="Refresh" :loading="syncing" @click="doSync">同步知识来源</el-button>
        <el-button type="primary" :icon="Plus" @click="openCreate">手动录入</el-button>
      </div>
    </el-card>

    <!-- 搜索区 -->
    <el-card shadow="never" style="margin-top: 14px">
      <el-form inline :model="query" @submit.prevent="doSearch">
        <el-form-item label="关键词">
          <el-input v-model="query.keyword" placeholder="标题 / 症状 / 处置步骤" clearable
                    style="width: 220px" @keyup.enter="doSearch" />
        </el-form-item>
        <el-form-item label="主机">
          <el-input v-model="query.host" placeholder="主机名" clearable style="width: 150px"
                    @keyup.enter="doSearch" />
        </el-form-item>
        <el-form-item label="业务/服务">
          <el-input v-model="query.service" placeholder="业务系统 / 服务名" clearable
                    style="width: 150px" @keyup.enter="doSearch" />
        </el-form-item>
        <el-form-item label="错误特征">
          <el-input v-model="query.error_signature" placeholder="错误码 / 异常关键字" clearable
                    style="width: 170px" @keyup.enter="doSearch" />
        </el-form-item>
        <el-form-item label="来源">
          <el-select v-model="query.source_type" clearable placeholder="全部" style="width: 130px">
            <el-option v-for="(label, key) in SOURCE_LABELS" :key="key" :label="label" :value="key" />
          </el-select>
        </el-form-item>
        <el-form-item label="状态">
          <el-select v-model="query.status" clearable placeholder="全部" style="width: 110px">
            <el-option v-for="(label, key) in STATUS_LABELS" :key="key" :label="label" :value="key" />
          </el-select>
        </el-form-item>
        <el-form-item>
          <el-button type="primary" :icon="Search" :loading="loading" @click="doSearch">搜索</el-button>
          <el-button @click="resetQuery">重置</el-button>
        </el-form-item>
      </el-form>
    </el-card>

    <!-- 列表 -->
    <el-card shadow="never" style="margin-top: 14px" v-loading="loading">
      <el-table :data="items" size="default" border @selection-change="rows => selected = rows">
        <el-table-column v-if="auth.has('kb.edit')" type="selection" width="46" />
        <el-table-column label="标题" min-width="220" show-overflow-tooltip>
          <template #default="{ row }">
            <el-link type="primary" @click="openDetail(row)">{{ row.title }}</el-link>
          </template>
        </el-table-column>
        <el-table-column label="来源" width="100" align="center">
          <template #default="{ row }">
            <el-tag size="small" :type="sourceTag(row.source_type)" effect="plain">
              {{ SOURCE_LABELS[row.source_type] || row.source_type }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="92" align="center">
          <template #default="{ row }">
            <el-tag size="small" :type="statusTag(row.status)">
              {{ STATUS_LABELS[row.status] || row.status }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="host" label="主机" width="120" show-overflow-tooltip>
          <template #default="{ row }">{{ row.host || '-' }}</template>
        </el-table-column>
        <el-table-column prop="service" label="业务/服务" width="120" show-overflow-tooltip>
          <template #default="{ row }">{{ row.service || '-' }}</template>
        </el-table-column>
        <el-table-column prop="error_signature" label="错误特征" min-width="130" show-overflow-tooltip>
          <template #default="{ row }">{{ row.error_signature || '-' }}</template>
        </el-table-column>
        <el-table-column prop="version" label="版本" width="64" align="center">
          <template #default="{ row }">v{{ row.version }}</template>
        </el-table-column>
        <el-table-column prop="match_count" label="命中次数" width="88" align="center" sortable />
        <el-table-column label="更新时间" width="150">
          <template #default="{ row }">{{ fmtTime(row.updated_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="190" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click="openDetail(row)">详情</el-button>
            <el-button link type="primary" size="small" @click="openEdit(row)">编辑</el-button>
            <el-button v-if="row.status !== 'approved'" link type="success" size="small"
                       @click="doReview(row, 'approve')">通过</el-button>
            <el-button v-if="row.status !== 'archived'" link type="warning" size="small"
                       @click="doReview(row, 'archive')">归档</el-button>
          </template>
        </el-table-column>
      </el-table>
      <el-pagination v-model:current-page="query.page" :page-size="query.page_size"
                     :total="total" layout="total, prev, pager, next"
                     style="margin-top: 12px; justify-content: flex-end"
                     @current-change="load" />
    </el-card>

    <!-- 详情抽屉 -->
    <el-drawer v-model="detailVisible" size="46%" :title="detail?.title || '知识详情'">
      <template v-if="detail">
        <el-descriptions :column="2" size="small" border>
          <el-descriptions-item label="来源">
            <el-tag size="small" effect="plain">{{ SOURCE_LABELS[detail.source_type] || detail.source_type }}</el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="状态">
            <el-tag size="small" :type="statusTag(detail.status)">{{ STATUS_LABELS[detail.status] }}</el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="主机">{{ detail.host || '-' }}</el-descriptions-item>
          <el-descriptions-item label="业务/服务">{{ detail.service || '-' }}</el-descriptions-item>
          <el-descriptions-item label="错误特征" :span="2">{{ detail.error_signature || '-' }}</el-descriptions-item>
          <el-descriptions-item label="症状" :span="2">{{ detail.symptom || '-' }}</el-descriptions-item>
          <el-descriptions-item label="审核人">{{ detail.approved_by || '-' }}</el-descriptions-item>
          <el-descriptions-item label="命中次数">{{ detail.match_count }}</el-descriptions-item>
        </el-descriptions>

        <el-divider content-position="left">内容</el-divider>
        <div class="kb-content">
          <div v-if="detail.content?.root_cause" class="kb-block">
            <div class="kb-block-title">根因</div>
            <div>{{ detail.content.root_cause }}</div>
          </div>
          <div v-if="detail.content?.outcome" class="kb-block">
            <div class="kb-block-title">最终处理结果</div>
            <div>{{ detail.content.outcome }}</div>
          </div>
          <div v-if="detail.content?.impact" class="kb-block">
            <div class="kb-block-title">影响范围</div>
            <div>{{ detail.content.impact }}</div>
          </div>
          <div v-if="(detail.content?.resolution_steps || []).length" class="kb-block">
            <div class="kb-block-title">处置步骤</div>
            <ol class="kb-steps">
              <li v-for="(s, i) in detail.content.resolution_steps" :key="i">{{ s }}</li>
            </ol>
          </div>
          <div v-if="(detail.content?.prevention || []).length" class="kb-block">
            <div class="kb-block-title">预防建议</div>
            <ol class="kb-steps">
              <li v-for="(s, i) in detail.content.prevention" :key="i">{{ s }}</li>
            </ol>
          </div>
          <div v-if="detail.content?.pattern" class="kb-block">
            <div class="kb-block-title">模式说明</div>
            <div>{{ detail.content.pattern }}</div>
          </div>
          <el-empty v-if="!kbContentBlocks(detail).length" description="无结构化内容"
                    :image-size="50" />
        </div>

        <el-divider content-position="left">版本历史（当前 v{{ detail.version }}）</el-divider>
        <el-timeline v-if="detail.versions?.length">
          <el-timeline-item v-for="v in detail.versions" :key="v.id"
                            :timestamp="`v${v.version} · ${fmtTime(v.created_at)} · ${v.operator}`"
                            :type="v.version === detail.version ? 'primary' : 'info'">
            <b>{{ v.title }}</b>
            <div v-if="v.change_note" class="text-muted" style="font-size:12px">{{ v.change_note }}</div>
            <div v-if="(v.content?.resolution_steps || []).length" class="text-muted"
                 style="font-size:12px; margin-top:2px">
              处置 {{ v.content.resolution_steps.length }} 步
            </div>
          </el-timeline-item>
        </el-timeline>
        <div v-else class="text-muted">暂无版本记录</div>
      </template>
    </el-drawer>

    <!-- 新建 / 编辑对话框 -->
    <el-dialog v-model="editVisible" :title="editing ? '编辑知识条目' : '手动录入知识'" width="560px">
      <el-form :model="form" label-width="86px">
        <el-form-item label="标题" required>
          <el-input v-model="form.title" maxlength="200" />
        </el-form-item>
        <el-form-item label="症状">
          <el-input v-model="form.symptom" type="textarea" :rows="2" placeholder="症状描述 / 关键词" />
        </el-form-item>
        <el-form-item label="主机">
          <el-input v-model="form.host" placeholder="关联主机（可选）" />
        </el-form-item>
        <el-form-item label="业务/服务">
          <el-input v-model="form.service" placeholder="业务系统 / 服务名（可选）" />
        </el-form-item>
        <el-form-item label="错误特征">
          <el-input v-model="form.error_signature" placeholder="错误码 / 异常关键字（可选）" />
        </el-form-item>
        <el-form-item label="根因">
          <el-input v-model="form.root_cause" type="textarea" :rows="2" />
        </el-form-item>
        <el-form-item label="处置步骤">
          <el-input v-model="form.steps_text" type="textarea" :rows="3"
                    placeholder="每行一个步骤" />
        </el-form-item>
        <el-form-item label="最终结果">
          <el-input v-model="form.outcome" type="textarea" :rows="2" placeholder="最终处理结果（可选）" />
        </el-form-item>
        <el-form-item v-if="editing" label="修改说明">
          <el-input v-model="form.change_note" placeholder="本次修改说明（记入版本历史）" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="editVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="doSave">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Plus, Refresh, Search } from '@element-plus/icons-vue'
import api from '../../utils/api'
import { fmtTime } from '../../utils/format'

import { useAuthStore } from '../../stores/auth'
const auth = useAuthStore()
const selected = ref([])
const deleting = ref(false)
async function deleteSelected() {
  const ids = selected.value.map(row => row.id)
  if (!ids.length || deleting.value) return
  try {
    await ElMessageBox.confirm(`确认删除选中的 ${ids.length} 条知识？删除后不再参与搜索和告警匹配，同步来源也不会恢复这些条目。`, '批量删除', {
      type: 'warning', confirmButtonText: '确认删除', cancelButtonText: '取消'
    })
  } catch { return }
  deleting.value = true
  try {
    const { data } = await api.post('/kb/batch-delete', { ids })
    ElMessage.success(`已删除 ${data.deleted} 条知识`)
    selected.value = []
    if (items.value.length === ids.length && query.page > 1) query.page--
    await Promise.all([load(), loadStats()])
  } finally { deleting.value = false }
}

const SOURCE_LABELS = {
  ai_report: 'AI 报告', review: '人工复盘', runbook: 'Runbook',
  pattern: '告警模式', manual: '手动录入',
}
const STATUS_LABELS = { draft: '待审核', approved: '已审核', archived: '已归档' }

const stats = ref({ total: 0, by_status: {}, by_source: {} })
const items = ref([])
const total = ref(0)
const loading = ref(false)
const syncing = ref(false)
const query = reactive({
  keyword: '', host: '', service: '', error_signature: '',
  source_type: '', status: '', page: 1, page_size: 20,
})

const detailVisible = ref(false)
const detail = ref(null)
const editVisible = ref(false)
const editing = ref(null)
const saving = ref(false)
const form = reactive({
  title: '', symptom: '', host: '', service: '', error_signature: '',
  root_cause: '', steps_text: '', outcome: '', change_note: '',
})

function sourceTag(t) {
  return { ai_report: 'primary', review: 'success', runbook: 'warning', pattern: 'info', manual: '' }[t] || 'info'
}
function statusTag(s) {
  return { draft: 'warning', approved: 'success', archived: 'info' }[s] || 'info'
}

function kbContentBlocks(d) {
  const c = d?.content || {}
  return ['root_cause', 'outcome', 'impact', 'resolution_steps', 'prevention', 'pattern']
    .filter((k) => c[k] && (!Array.isArray(c[k]) || c[k].length))
}

async function loadStats() {
  try {
    const { data } = await api.get('/kb/stats')
    stats.value = data
  } catch { /* 忽略统计失败 */ }
}

async function load() {
  loading.value = true
  try {
    const { data } = await api.get('/kb', { params: { ...query } })
    items.value = data.items
    total.value = data.total
  } finally {
    loading.value = false
  }
}

function doSearch() {
  query.page = 1
  load()
}

function resetQuery() {
  Object.assign(query, {
    keyword: '', host: '', service: '', error_signature: '',
    source_type: '', status: '', page: 1,
  })
  load()
}

async function doSync() {
  syncing.value = true
  try {
    const { data } = await api.post('/kb/sync', { sources: [] })
    const parts = []
    for (const key of ['ai_report', 'review', 'runbook', 'pattern']) {
      const r = data[key]
      if (r) parts.push(`${SOURCE_LABELS[key]} 新增${r.created}/更新${r.updated}`)
    }
    ElMessage.success(`知识来源整合完成：${parts.join('；')}`)
    await Promise.all([load(), loadStats()])
  } finally {
    syncing.value = false
  }
}

async function openDetail(row) {
  try {
    const { data } = await api.get(`/kb/${row.id}`)
    detail.value = data
    detailVisible.value = true
  } catch { /* 拦截器已提示 */ }
}

function openCreate() {
  editing.value = null
  Object.assign(form, {
    title: '', symptom: '', host: '', service: '', error_signature: '',
    root_cause: '', steps_text: '', outcome: '', change_note: '',
  })
  editVisible.value = true
}

function openEdit(row) {
  editing.value = row
  const c = row.content || {}
  Object.assign(form, {
    title: row.title,
    symptom: row.symptom || '',
    host: row.host || '',
    service: row.service || '',
    error_signature: row.error_signature || '',
    root_cause: c.root_cause || '',
    steps_text: (c.resolution_steps || []).join('\n'),
    outcome: c.outcome || '',
    change_note: '',
  })
  editVisible.value = true
}

function buildPayload() {
  const steps = form.steps_text.split('\n').map((s) => s.trim()).filter(Boolean)
  // 编辑时以原内容为基础合并，允许覆盖并清除清空的字段
  const content = editing.value ? { ...(editing.value.content || {}) } : {}
  if (form.root_cause.trim()) content.root_cause = form.root_cause.trim()
  else delete content.root_cause
  if (steps.length) content.resolution_steps = steps
  else delete content.resolution_steps
  if (form.outcome.trim()) content.outcome = form.outcome.trim()
  else delete content.outcome
  return {
    title: form.title.trim(),
    symptom: form.symptom.trim(),
    host: form.host.trim(),
    service: form.service.trim(),
    error_signature: form.error_signature.trim(),
    content,
    change_note: form.change_note.trim(),
  }
}

async function doSave() {
  if (!form.title.trim()) {
    ElMessage.warning('标题不能为空')
    return
  }
  saving.value = true
  try {
    const payload = buildPayload()
    if (editing.value) {
      await api.put(`/kb/${editing.value.id}`, payload)
      ElMessage.success('已保存（版本 +1）')
    } else {
      await api.post('/kb', payload)
      ElMessage.success('已创建，待审核后参与自动匹配')
    }
    editVisible.value = false
    await Promise.all([load(), loadStats()])
  } finally {
    saving.value = false
  }
}

async function doReview(row, action) {
  const labels = { approve: '通过审核', archive: '归档' }
  try {
    await ElMessageBox.confirm(`确认「${labels[action] || action}」知识条目「${row.title}」？`, '审核确认',
      { type: 'warning' })
  } catch {
    return
  }
  await api.post(`/kb/${row.id}/review`, { action })
  ElMessage.success('操作成功')
  await Promise.all([load(), loadStats()])
}

onMounted(async () => {
  await Promise.all([load(), loadStats()])
})
</script>

<style scoped>
.stats-row {
  display: flex;
  align-items: center;
  gap: 26px;
  flex-wrap: wrap;
}
.stat-item {
  display: flex;
  align-items: baseline;
  gap: 6px;
}
.stat-num {
  font-size: 22px;
  font-weight: 700;
  color: var(--el-color-primary);
}
.stat-approved { color: var(--el-color-success); }
.stat-draft { color: var(--el-color-warning); }
.stat-archived { color: var(--el-text-color-placeholder); }
.stat-label {
  font-size: 13px;
  color: var(--el-text-color-secondary);
}
.kb-content {
  font-size: 13px;
  line-height: 1.7;
}
.kb-block {
  margin-bottom: 12px;
}
.kb-block-title {
  font-weight: 600;
  color: var(--el-text-color-regular);
  margin-bottom: 4px;
}
.kb-steps {
  margin: 0;
  padding-left: 20px;
}
</style>
