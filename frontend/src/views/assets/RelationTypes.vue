<template>
  <el-button @click="visible=true">关系类型</el-button>
  <el-drawer v-model="visible" title="自定义关系类型" size="min(720px,96vw)" append-to-body>
    <el-form v-if="auth.isAdmin" label-position="top" @submit.prevent="save">
      <div class="fields">
        <el-form-item label="关系编码"><el-input v-model.trim="form.code" :disabled="editing" maxlength="32" placeholder="hosts" /></el-form-item>
        <el-form-item label="关系名称"><el-input v-model.trim="form.name" maxlength="64" placeholder="承载" /></el-form-item>
        <el-form-item v-for="side in sides" :key="side.key" :label="side.label">
          <el-select v-model="form[side.key]" filterable>
            <el-option v-for="t in types" :key="t.id" :label="t.name" :value="t.id" />
          </el-select>
        </el-form-item>
      </div>
      <el-radio-group v-model="form.cardinality">
        <el-radio-button v-for="c in modes" :key="c" :value="c">{{ c }}</el-radio-button>
      </el-radio-group>
      <p>{{ hints[form.cardinality] }}</p>
      <el-button type="primary" :loading="busy" @click="save">{{ editing ? '保存修改' : '新增关系类型' }}</el-button>
      <el-button v-if="editing" @click="reset">取消</el-button>
    </el-form>
    <el-divider>已配置关系</el-divider>
    <el-table :data="rules" empty-text="暂无自定义关系">
      <el-table-column label="关系">
        <template #default="{row}">{{row.name}} <small>{{row.code}}</small></template>
      </el-table-column>
      <el-table-column label="源 → 目标" min-width="160">
        <template #default="{row}">{{label(row.src_type)}} → {{label(row.dst_type)}} · {{row.cardinality}}</template>
      </el-table-column>
      <el-table-column v-if="auth.isAdmin" label="操作" width="120">
        <template #default="{row}">
          <el-button link @click="edit(row)">编辑</el-button>
          <el-popconfirm title="删除此关系定义？" @confirm="write('delete',row)">
            <template #reference><el-button link type="danger">删除</el-button></template>
          </el-popconfirm>
        </template>
      </el-table-column>
    </el-table>
  </el-drawer>
</template>
<script setup>
import {ref,onMounted} from 'vue'
import {ElMessage} from 'element-plus'
import api from '../../utils/api'
import {useAuthStore} from '../../stores/auth'

const auth=useAuthStore()
const emit=defineEmits(['loaded'])
const types=ref([]),rules=ref([]),visible=ref(false),busy=ref(false),editing=ref(false)
const form=ref({cardinality:'N:N'})
const sides=[{key:'src_type',label:'源模型'},{key:'dst_type',label:'目标模型'}]
const hints={'1:1':'两端各限一个关联。','1:N':'每个目标最多对应一个源。','N:1':'每个源最多对应一个目标。','N:N':'源和目标均可关联多个实例。'}
const modes=Object.keys(hints)
const path='/assets/relation-types'
const label=id=>types.value.find(t=>t.id===id)?.name || '未知模型'
function reset(){ editing.value=false; form.value={cardinality:'N:N'} }
function edit(row){ editing.value=true; form.value={...row} }
async function load(){
  const {data}=await api.get(path)
  rules.value=data
  emit('loaded',data)
}
function save(){
  const f=form.value
  if(!/^[a-z][a-z0-9_]{0,31}$/.test(f.code || '')) return ElMessage.warning('编码以小写字母开头，仅限小写字母、数字和下划线')
  if(!f.name || !f.src_type || !f.dst_type) return ElMessage.warning('请填写名称并选择两端模型')
  return write(editing.value?'put':'post',f)
}
async function write(method,row){
  if(busy.value) return
  busy.value=true
  try{
    if(method==='delete') await api.delete(path+'/'+row.code)
    else if(method==='put') await api.put(path+'/'+row.code,row)
    else await api.post(path,row)
    reset()
    await load()
  }catch(e){ ElMessage.error(e.response?.data?.message || '保存失败，请刷新核对') }
  finally{ busy.value=false }
}
onMounted(async()=>{
  try{
    await load()
    types.value=(await api.get('/assets/types')).data
  }catch{ ElMessage.error('无法读取关系配置') }
})
</script>
<style scoped>
.fields { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:0 16px }
p,small { color:var(--el-text-color-secondary); font-size:13px }
</style>
