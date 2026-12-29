import { ElMessage } from 'element-plus'
import { useRouter } from 'vue-router'
import api from '../utils/api'

export function useAlertActions(reload, selectedIds, batchLoading) {
  const router = useRouter()

  async function analyze(row){
    row._analyzing = true
    try {
      // 提交后跳转到工作台，由工作台轮询查看进度
      await api.post(`/alerts/${row.event_id}/analyze`)
      ElMessage.success('分析任务已提交，正在后台执行…')
      router.push(`/alerts/${row.event_id}`)
    } catch (e) {
      if (e.response?.data?.code === 'analysis_busy') {
        ElMessage.warning('该告警正在分析中，进入工作台查看')
        router.push(`/alerts/${row.event_id}`)
      } else {
        ElMessage.error(e.response?.data?.message || '提交分析失败，请重试')
      }
    } finally {
      row._analyzing = false
    }
  }

  async function refreshAfterConfirmation() {
    try {
      await reload()
    } catch {
      ElMessage.warning('确认请求已完成，列表刷新失败，请手动刷新')
    }
  }

  async function acknowledge(row) {
    if (row._acknowledging) return
    row._acknowledging = true
    try {
      await api.post(`/alerts/${row.event_id}/acknowledge`)
      ElMessage.success('已确认忽略该告警')
      await refreshAfterConfirmation()
    } catch (e) {
      ElMessage.error(e.response?.data?.message || '确认失败，请重试')
    } finally {
      row._acknowledging = false
    }
  }

  async function acknowledgeBatch() {
    if (batchLoading.value || !selectedIds.value.length) return
    const ids = [...new Set(selectedIds.value)]
    batchLoading.value = true
    try {
      const { data } = await api.post('/alerts/acknowledge-batch', { event_ids: ids })
      const missing = data.not_found?.length || 0
      const previous = ids.length - data.acknowledged - missing
      const message = `本次确认 ${data.acknowledged} 条`
      if (missing || previous) {
        ElMessage.warning(`${message}，此前已确认 ${previous} 条，未找到 ${missing} 条`)
      } else {
        ElMessage.success(message)
      }
      await refreshAfterConfirmation()
    } catch (e) {
      ElMessage.error(e.response?.data?.message || '批量确认失败，请重试')
    } finally {
      batchLoading.value = false
    }
  }

  return { analyze, acknowledge, acknowledgeBatch }
}
