<template>
  <div class="tools">
    <span>{{ models.length }} 个模型</span>
    <el-button link type="primary" @click="open()">＋ 新建分组</el-button>
  </div>
  <el-alert v-if="failed" type="error" :closable="false">
    分组读取失败 <el-button link @click="load">重试</el-button>
  </el-alert>
  <el-empty v-if="!models.length" :description="searching ? '没有匹配的模型' : '暂无模型'" :image-size="56" />
  <section v-for="group in sections" :key="group.id" class="section">
    <div class="tools">
      <strong>{{ group.name }} · {{ group.items.length }}</strong>
      <div v-if="group.id">
        <el-button link @click="open(group)">编辑</el-button>
        <el-button link type="danger" :disabled="occupied(group.id)" title="仅空组可删除" @click="remove(group)">删除</el-button>
      </div>
    </div>
    <div class="cards">
      <div v-for="model in group.items" :key="model.id" class="card" :class="{ selected: active === model.id }">
        <button class="choose" :aria-pressed="active === model.id" @click="$emit('select', model.id)">
          <b>{{ model.name }}</b>
          <small>{{ model.code }} · {{ model.instance_count ?? 0 }} 个实例</small>
        </button>
        <el-dropdown trigger="click" :disabled="failed || busy" @command="move(model.id, $event)">
          <el-button link size="small" :aria-label="'移动分组 ' + model.name">移动</el-button>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item v-for="g in choices" :key="g.id" :command="g.id" :disabled="g.id === group.id">{{ g.name }}</el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
      </div>
    </div>
  </section>
  <el-dialog v-model="show" :title="form.id ? '编辑分组' : '新建分组'" width="min(420px,92vw)" append-to-body>
    <el-form label-position="top" @submit.prevent="save">
      <el-form-item label="分组名称"><el-input v-model="form.name" maxlength="64" /></el-form-item>
      <el-form-item label="排序值（小的在前）"><el-input-number v-model="form.position" :min="0" :max="999999" :precision="0" /></el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="show=false">取消</el-button>
      <el-button type="primary" :loading="busy" @click="save">保存</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { computed, ref, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import api from '../../utils/api'

const props = defineProps({ models: Array, active: Number, searching: Boolean })
defineEmits(['select'])
const groups = ref([]), membership = ref({}), form = ref({})
const show = ref(false), busy = ref(false), failed = ref(false)
const path = '/assets/model-groups'
const choices = computed(() => [...groups.value, { id: 0, name: '未分组' }])
const sections = computed(() => {
  const buckets = new Map(choices.value.map(g => [g.id, { ...g, items: [] }]))
  for (const m of props.models) {
    const bucket = buckets.get(membership.value[m.id]) ?? buckets.get(0)
    bucket.items.push(m)
  }
  return [...buckets.values()].filter(g => g.items.length || (!props.searching && g.id))
})
const occupied = id => Object.values(membership.value).includes(id)
async function load() {
  try {
    const { data } = await api.get(path)
    groups.value = data.groups
    membership.value = data.membership
    failed.value = false
  } catch { failed.value = true }
}
function open(group) {
  form.value = group ? { id: group.id, name: group.name, position: group.position } : { name: '', position: 0 }
  show.value = true
}
async function write(action) {
  if (busy.value) return
  busy.value = true
  try {
    await action()
    show.value = false
    await load()
  } catch (e) {
    const detail = e.response?.data?.detail
    ElMessage.error(typeof detail === 'string' ? detail : '分组操作失败，请检查权限或刷新重试')
    await load()
  } finally { busy.value = false }
}
function save() {
  const { id, name, position } = form.value
  if (!name.trim() || name.trim() === '未分组' || !Number.isInteger(position)) return ElMessage.warning('请填写有效名称和排序值')
  const body = { name: name.trim(), position }
  return write(() => id ? api.put(path + '/' + id, body) : api.post(path, body))
}
async function remove(group) {
  try { await ElMessageBox.confirm('删除空分组「' + group.name + '」？', '删除分组') }
  catch { return }
  await write(() => api.delete(path + '/' + group.id))
}
function move(id, group) {
  return write(() => api.put('/assets/types/' + id + '/group', { group_id: group || null }))
}
onMounted(load)
</script>

<style scoped>
.tools,.card { display:flex; align-items:center; justify-content:space-between; gap:6px }
.tools { margin:12px 0; font-size:13px; color:var(--el-text-color-secondary) }
strong,b,small { overflow-wrap:anywhere; color:var(--el-text-color-primary) }
.tools div { flex-shrink:0 }
.cards { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(156px,100%),1fr)); gap:8px }
.card { padding:0 10px; border:1px solid var(--el-border-color); border-radius:8px }
.card:hover,.selected { border-color:var(--el-color-primary); background:var(--el-color-primary-light-9) }
.choose { flex:1; padding:12px 0; background:none; border:none; cursor:pointer; text-align:left }
.selected b { color:var(--el-color-primary) }
small { display:block; margin-top:5px; color:var(--el-text-color-secondary) }
</style>
