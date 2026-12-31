<template>
  <div class="actions">
    <el-dropdown v-if="views.length" @command="apply">
      <el-button>已存筛选 · {{ views.length }}</el-button>
      <template #dropdown>
        <el-dropdown-menu>
          <el-dropdown-item v-for="v in views" :key="v.name" :command="v">{{ v.name }}</el-dropdown-item>
        </el-dropdown-menu>
      </template>
    </el-dropdown>
    <el-button @click="save">保存筛选</el-button>
    <el-button v-if="views.length" link @click="manage=true">管理筛选</el-button>
    <el-button link @click="apply({filters:{}})">重置条件</el-button>
    <template v-if="selected.length">
      <span>本页已选 {{ selected.length }} 项</span>
      <el-button type="primary" plain :disabled="busy" @click="begin">批量编辑</el-button>
      <el-button type="danger" plain :disabled="busy" @click="remove">批量删除</el-button>
    </template>
  </div>
  <el-dialog v-model="manage" title="本浏览器保存的筛选" width="min(460px,94vw)">
    <div v-for="v in views" :key="v.name" class="actions">
      <el-button link type="primary" @click="apply(v)">{{ v.name }}</el-button>
      <el-button link type="danger" @click="persist(views.filter(item=>item.name!==v.name))">移除</el-button>
    </div>
    <el-empty v-if="!views.length" description="暂无筛选" />
  </el-dialog>
  <el-dialog v-model="editing" :title="'批量编辑 · '+targets.length+' 项资产'" width="min(480px,94vw)">
    <p>留空的字段保持原值。</p>
    <el-form label-width="85px">
      <el-form-item label="状态">
        <el-select v-model="draft.status" clearable>
          <el-option v-for="(v,k) in statuses" :key="k" :label="v" :value="k" />
        </el-select>
      </el-form-item>
      <el-form-item label="环境">
        <el-select v-model="draft.environment" clearable>
          <el-option v-for="(v,k) in environments" :key="k" :label="v" :value="k" />
        </el-select>
      </el-form-item>
      <el-form-item label="责任人"><el-input v-model.trim="draft.owner" maxlength="64" /></el-form-item>
      <el-form-item label="业务系统"><el-input v-model.trim="draft.business_system" maxlength="128" /></el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="editing=false">取消</el-button>
      <el-button type="primary" :loading="busy" @click="submit">保存修改</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import api from '../../utils/api'

const props = defineProps({ scope: String, filters: Object, selected: Array, statuses: Object, environments: Object })
const emit = defineEmits(['apply','refresh'])
const views = ref([]), manage = ref(false), editing = ref(false), busy = ref(false)
const draft = ref({}), targets = ref([])
watch(() => props.scope, key => {
  views.value = []
  try {
    const saved = JSON.parse(localStorage.getItem(key) || '[]')
    if (Array.isArray(saved)) views.value = saved.filter(v => v?.name && v.filters)
  } catch { ElMessage.warning('无法读取本地筛选') }
}, { immediate: true })

function persist(next) {
  try {
    localStorage.setItem(props.scope, JSON.stringify(next))
    views.value = next
  } catch { ElMessage.error('浏览器无法保存筛选') }
}
function apply(view) {
  manage.value = false
  emit('apply', view.filters)
}
async function save() {
  try {
    const {value} = await ElMessageBox.prompt('按账号和模型保存在当前浏览器', '保存筛选', {
      inputValidator: s => (s?.trim()?.length > 0 && s.trim().length <= 40) || '请输入 1 至 40 个字符',
    })
    const name = value.trim()
    if (views.value.some(v => v.name === name)) await ElMessageBox.confirm('覆盖同名筛选？')
    persist([...views.value.filter(v=>v.name!==name), {name, filters:{...props.filters}}])
  } catch { return }
}
function begin() {
  targets.value = props.selected.map(row=>row.id)
  draft.value = {}
  editing.value = true
}
function submit() {
  const fields = Object.fromEntries(Object.entries(draft.value).filter(([,v])=>v))
  if (!Object.keys(fields).length) return ElMessage.warning('请至少填写一个字段')
  return execute('bulk', targets.value, fields)
}
async function remove() {
  const rows = [...props.selected]
  const names = rows.slice(0,3).map(r=>r.name).join('、')
  try {
    await ElMessageBox.confirm('确认软删除 '+names+' 等共 '+rows.length+' 项资产？', '批量删除', {type:'warning', confirmButtonText:'确认删除'})
  } catch { return }
  await execute('bulk-delete', rows.map(r=>r.id), {})
}
async function execute(action, ids, fields) {
  if (busy.value || !ids.length) return
  busy.value = true
  try {
    const {data} = await api.post('/assets/instances/'+action, {ids,...fields})
    const n = data.deleted ?? data.updated
    if (n !== ids.length) ElMessage.warning('已处理 '+n+' 项，跳过 '+(ids.length-n)+' 项')
    else ElMessage.success('已处理 '+n+' 项资产')
    editing.value = false
  } catch (e) { ElMessage.error(e.response?.data?.message || '批量操作失败，请刷新核对') }
  finally { busy.value = false; emit('refresh') }
}
</script>

<style scoped>
.actions { display:flex; align-items:center; gap:12px; flex-wrap:wrap; margin-top:12px; font-size:13px; color:var(--el-text-color-secondary) }
.actions .el-button { margin-left:0 }
</style>
