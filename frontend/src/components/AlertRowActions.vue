<template>
  <div class="alert-actions">
    <el-button link type="primary" @click="openDetail">{{ active ? '处置' : '详情' }}</el-button>
    <el-button v-if="active && auth.has('analysis.run')" link type="primary"
               :loading="row._analyzing" @click="runAnalysis">{{ analysisLabel }}</el-button>
    <el-popconfirm v-if="active && auth.has('alert.acknowledge')" width="240"
                   title="确认忽略？此告警将从列表隐藏，不会标记为已恢复。"
                   confirm-button-text="确认忽略" cancel-button-text="取消" @confirm="emit('ignore', row)">
      <template #reference>
        <el-button link :loading="row._acknowledging">忽略</el-button>
      </template>
    </el-popconfirm>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '../stores/auth'

const props = defineProps({ row: { type: Object, required: true }, active: Boolean })
const emit = defineEmits(['ignore', 'analyze'])
const router = useRouter()
const auth = useAuthStore()
const analysisLabel = computed(() => ({
  processing: '看进度', success: '看分析', failed: '重试分析',
})[props.row.analysis_status] || 'AI 分析')
function openDetail() {
  router.push('/alerts/' + encodeURIComponent(props.row.event_id))
}
function runAnalysis() {
  if (['success', 'processing'].includes(props.row.analysis_status)) return openDetail()
  if (!props.row._analyzing) emit('analyze', props.row)
}
</script>

<style scoped>
.alert-actions { display: flex; align-items: center; flex-wrap: wrap; gap: 4px 10px; justify-content: center; }
.alert-actions .el-button { margin: 0; font-size: 13px; }
</style>
