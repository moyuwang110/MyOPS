<template>
  <div class="bar">
    <el-input v-model="search" clearable placeholder="搜索角色名称或编码" style="width:260px"/>
    <el-button type="primary" :disabled="!ready" @click="open('new')">新增角色</el-button>
  </div>
  <p>角色决定可执行的操作。菜单、资产模型和主机范围在用户管理中单独授权。内置角色可复制后调整。</p>
  <el-table :data="filtered" v-loading="busy" stripe>
    <el-table-column label="角色" min-width="180">
      <template #default="{row}"><b>{{row.name}}</b><br/><small>{{row.code}}</small></template>
    </el-table-column>
    <el-table-column label="类型" width="100">
      <template #default="{row}"><el-tag :type="row.builtin?'info':'success'" effect="plain">{{row.builtin?'内置':'自定义'}}</el-tag></template>
    </el-table-column>
    <el-table-column prop="description" label="说明" min-width="180" show-overflow-tooltip/>
    <el-table-column label="权限数" width="80"><template #default="{row}">{{row.permissions.length}}</template></el-table-column>
    <el-table-column label="关联用户" width="100"><template #default="{row}">
      <el-button link type="primary" @click="members(row)">{{row.members}} 人</el-button>
    </template></el-table-column>
    <el-table-column label="操作" width="245" fixed="right"><template #default="{row}">
      <el-button link type="primary" @click="open(row.builtin?'view':'edit',row)">{{row.builtin?'查看权限':'编辑权限'}}</el-button>
      <el-button link type="primary" @click="open('copy',row)">复制角色</el-button>
      <el-button link type="primary" @click="members(row)">关联用户</el-button>
    </template></el-table-column>
  </el-table>
  <el-drawer v-model="visible" :title="title" size="min(660px,100vw)" :close-on-click-modal="false">
    <el-form label-position="top" :disabled="readonly||saving">
      <el-form-item label="角色名称" required><el-input v-model="form.name" maxlength="64" placeholder="例如 SQL 数据库管理员"/></el-form-item>
      <el-form-item label="角色编码" required><el-input v-model="form.code" :disabled="mode==='edit'" maxlength="32" placeholder="例如 sql_admin，创建后不可修改"/></el-form-item>
      <el-form-item label="说明"><el-input v-model="form.description" maxlength="500"/></el-form-item>
      <el-alert v-if="!readonly" type="info" :closable="false" title="基础查看权限固定保留。用户与权限管理仅限超级管理员，复制时自动排除。"/>
      <section v-for="g in groups" :key="g.group">
        <b>{{g.group}}</b>
        <el-checkbox-group v-model="form.permissions">
          <el-checkbox v-for="i in g.items" :key="i.code" :value="i.code"
            :disabled="required.includes(i.code)||i.code==='user.manage'">{{i.label}}</el-checkbox>
        </el-checkbox-group>
      </section>
    </el-form>
    <template #footer>
      <span class="count">已选 {{form.permissions.length}} 项权限</span>
      <el-button @click="visible=false">{{readonly?'关闭':'取消'}}</el-button>
      <el-button v-if="!readonly" type="primary" :loading="saving" @click="save">保存角色</el-button>
    </template>
  </el-drawer>
  <el-dialog v-model="showMembers" :title="selected+' · 关联用户'" width="min(600px,94vw)">
    <el-table :data="people" max-height="440" empty-text="暂无关联用户">
      <el-table-column prop="username" label="账号"/>
      <el-table-column prop="display_name" label="姓名"/>
      <el-table-column prop="auth_source" label="来源"/>
      <el-table-column label="状态"><template #default="{row}">{{row.enabled?'启用':'停用'}}</template></el-table-column>
    </el-table>
  </el-dialog>
</template>
<script setup>
import {ref,computed,onMounted} from 'vue'
import {ElMessage,ElMessageBox} from 'element-plus'
import api from '../../utils/api'
const base='/users/roles'
const roles=ref([]),groups=ref([]),required=ref([]),search=ref('')
const ready=ref(false),busy=ref(false),visible=ref(false),saving=ref(false)
const mode=ref('new'),form=ref({permissions:[]}),affected=ref(0)
const showMembers=ref(false),people=ref([]),selected=ref('')
const readonly=computed(()=>mode.value==='view')
const title=computed(()=>({new:'新增角色',copy:'复制角色',edit:'编辑权限',view:'查看权限'})[mode.value])
const filtered=computed(()=>roles.value.filter(r=>(r.name+' '+r.code).toLowerCase().includes(search.value.trim().toLowerCase())))
async function load(){
  busy.value=true
  try{
    const {data}=await api.get(base)
    roles.value=data.items
    groups.value=data.permission_groups
    required.value=data.required
    ready.value=true
  }finally{busy.value=false}
}
onMounted(load)
function open(action,r){
  mode.value=action
  affected.value=r?.members||0
  form.value={
    name:action==='copy'?r.name+' 副本':r?.name||'',
    code:action==='copy'?'':r?.code||'',
    description:r?.description||'',
    permissions:(r?.permissions||required.value).filter(p=>action==='view'||p!=='user.manage')
  }
  visible.value=true
}
async function members(r){
  const {data}=await api.get(base+'/'+r.code+'/members')
  people.value=data
  selected.value=r.name
  showMembers.value=true
}
async function save(){
  const f=form.value
  if(!f.name.trim())return ElMessage.warning('请输入角色名称')
  if(!/^[a-z][a-z0-9_]{1,31}$/.test(f.code))return ElMessage.warning('编码为 2 至 32 位小写字母、数字或下划线，以字母开头')
  saving.value=true
  try{
    if(mode.value==='edit'){
      if(affected.value)await ElMessageBox.confirm('修改后会影响该角色关联的 '+affected.value+' 个账号，确认保存？','编辑角色')
      await api.put(base+'/'+f.code,f)
    }else await api.post(base,f)
    visible.value=false
    search.value=''
    ElMessage.success('角色已保存，可在用户管理中分配')
    await load()
  }finally{saving.value=false}
}
</script>
<style scoped>
.bar{display:flex;align-items:center;justify-content:space-between;gap:12px}
p,small,.count{color:var(--el-text-color-secondary);font-size:13px}
section{padding:14px 0;border-bottom:1px solid var(--el-border-color-lighter)}
section b{display:block;margin-bottom:6px}
.count{margin-right:16px}
</style>
