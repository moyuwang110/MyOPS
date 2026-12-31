<template>
  <el-dialog :model-value="true" width="min(510px,94vw)" title="菜单授权"
             :close-on-click-modal="false" @close="emit('close')">
    <b>{{ user.display_name || user.username }}</b> · {{ user.role_name || user.role }}
    <p class="hint">勾选后可访问对应页面。资产中心、日志中心和运维知识库始终保留，数据范围和操作权限仍按原授权执行。</p>
    <el-alert v-if="failed" type="error" title="菜单读取失败，请关闭后重试" :closable="false"/>
    <div v-else v-loading="!ready" class="choices">
      <div v-for="item in items" :key="item.key" class="choice">
        <el-checkbox v-model="item.checked" :disabled="!!item.reason || saving">{{ item.label }}</el-checkbox>
        <small v-if="item.reason">{{ item.reason }}</small>
        <small v-else-if="item.key==='intel'">含首页晨检摘要</small>
      </div>
    </div>
    <template #footer>
      <el-button :disabled="!ready || saving" @click="reset">恢复默认</el-button>
      <el-button @click="emit('close')">取消</el-button>
      <el-button type="primary" :disabled="!ready" :loading="saving" @click="save">保存授权</el-button>
    </template>
  </el-dialog>
</template>
<script setup>
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import api from '../../utils/api'
const props = defineProps({ user: { type: Object, required: true } })
const emit = defineEmits(['close'])
const url = '/users/' + props.user.id + '/menu-access'
const items = ref([]), ready = ref(false), saving = ref(false), failed = ref(false)
onMounted(async () => {
  try {
    items.value = (await api.get(url)).data.items
    ready.value = true
  } catch { failed.value = true }
})
function reset() {
  for (const item of items.value) if (!item.reason) item.checked = item.default
}
async function save() {
  saving.value = true
  try {
    await api.put(url, { menus: items.value.filter(i => i.checked && !i.reason).map(i => i.key) })
    ElMessage.success('菜单授权已更新，用户刷新页面后可见')
    emit('close')
  } finally { saving.value = false }
}
</script>
<style scoped>
.hint, small { color: var(--el-text-color-secondary); line-height: 1.7 }
.choices { min-height: 150px }
.choice { display: flex; align-items: center; flex-wrap: wrap; justify-content: space-between; padding: 6px 0; border-bottom: 1px solid var(--el-border-color-lighter) }
</style>
