<template>
  <div class="users-panel">
    <div class="toolbar">
      <el-input v-model="keyword" placeholder="搜索用户名/姓名/邮箱" clearable style="width: 260px"
                @keyup.enter="loadUsers" @clear="loadUsers" />
      <el-button type="primary" :icon="Search" @click="loadUsers">查询</el-button>
      <div class="spacer" />
      <el-button type="primary" :icon="Plus" @click="openCreate">新建用户</el-button>
    </div>

    <el-table :data="users" v-loading="loading" size="small" border>
      <el-table-column label="用户名" min-width="170">
        <template #default="{ row }">
          <div class="user-cell">
            <div class="name-line">
              <b>{{ row.display_name || row.username }}</b>
              <el-tag v-if="row.auth_source === 'ad'" size="small" type="warning" effect="plain">AD</el-tag>
            </div>
            <span class="mono text-muted">{{ row.username }}</span>
          </div>
        </template>
      </el-table-column>
      <el-table-column label="角色" width="130">
        <template #default="{ row }">
          <el-tag :type="roleTagType(row.role)" size="small">{{ row.role_name || row.role }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="权限概览" min-width="220">
        <template #default="{row}">
          <span v-if="row.role==='super_admin'">全部权限</span>
          <span v-else>可选菜单 {{row.menu_count}} · 模型 {{row.asset_count}} · {{row.limited?'指定主机':'角色范围'}}</span>
        </template>
      </el-table-column>
      <el-table-column prop="email" label="邮箱" min-width="180" show-overflow-tooltip />
      <el-table-column label="状态" width="100">
        <template #default="{ row }">
          <el-switch :model-value="row.enabled" :disabled="row.username === auth.username"
                     @change="(v) => toggleEnabled(row, v)" />
        </template>
      </el-table-column>
      <el-table-column label="最近登录" width="170">
        <template #default="{ row }">{{ formatTime(row.last_login_at) }}</template>
      </el-table-column>
      <el-table-column label="操作" width="260" fixed="right">
        <template #default="{ row }">
          <el-button v-if="row.role !== 'super_admin'" link type="primary" @click="accessUser=row">权限设置</el-button>
          <el-button link type="primary" @click="openEdit(row)">编辑</el-button>
          <el-button v-if="row.auth_source !== 'ad'" link type="warning"
                     @click="openResetPassword(row)">重置密码</el-button>
          <span v-else class="text-muted">密码由域控管理</span>
        </template>
      </el-table-column>
    </el-table>
    <AccessDrawer @saved="loadUsers" v-if="accessUser" :user="accessUser" @close="accessUser=null" />

    <div class="pager">
      <el-pagination v-model:current-page="page" :page-size="pageSize" :total="total"
                     layout="total, prev, pager, next" small @current-change="loadUsers" />
    </div>

    <el-collapse class="role-doc">
      <el-collapse-item name="roles" title="角色与权限说明（对齐 Zabbix 告警通知权限模型）">
        <div v-for="r in roles" :key="r.code" class="role-row">
          <div class="role-head">
            <el-tag size="small" :type="roleTagType(r.code)">{{ r.name }}</el-tag>
            <span class="text-muted">{{ r.description }}</span>
          </div>
          <div class="perm-tags">
            <el-tag v-for="p in r.permissions" :key="p" size="small" type="info" effect="plain">
              {{ permLabel(p) }}
            </el-tag>
          </div>
        </div>
      </el-collapse-item>
    </el-collapse>

    <!-- 新建 / 编辑 -->
    <el-dialog v-model="dialogOpen" :title="editing ? '编辑用户' : '新建用户'" width="480px">
      <el-form :model="form" label-width="90px">
        <el-form-item label="用户名" required>
          <el-input v-model="form.username" :disabled="editing" placeholder="登录名，创建后不可修改" />
        </el-form-item>
        <el-form-item v-if="!editing" label="初始密码" required>
          <el-input v-model="form.password" type="password" show-password placeholder="至少 6 位" />
        </el-form-item>
        <el-form-item label="姓名">
          <el-input v-model="form.display_name" placeholder="显示名称，可留空" />
        </el-form-item>
        <el-form-item label="邮箱">
          <el-input v-model="form.email" placeholder="用于通知接收，可留空" />
        </el-form-item>
        <el-form-item label="角色" required>
          <el-select v-model="form.role" style="width: 100%">
            <el-option v-for="r in roles" :key="r.code" :value="r.code"
                       :label="`${r.name}（${r.code}）`">
              <span>{{ r.name }}</span>
              <span class="text-muted" style="margin-left:8px">{{ r.code }}</span>
            </el-option>
          </el-select>
        </el-form-item>
        <el-form-item label="启用">
          <el-switch v-model="form.enabled" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogOpen = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="save">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import AccessDrawer from "./AccessDrawer.vue"
import { onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Plus, Search } from '@element-plus/icons-vue'
import api from '../../utils/api'
import { useAuthStore } from '../../stores/auth'

const auth = useAuthStore()
const accessUser = ref(null)
const users = ref([])
const roles = ref([])
const labelMap = ref({})
const keyword = ref('')
const loading = ref(false)
const saving = ref(false)
const page = ref(1)
const pageSize = ref(20)
const total = ref(0)

const dialogOpen = ref(false)
const editing = ref(false)
const editId = ref(null)
const form = reactive({
  username: '', password: '', display_name: '', email: '', role: 'guest', enabled: true,
})

function roleTagType(code) {
  return { super_admin: 'danger', admin: 'warning', ops: 'success' }[code] || 'info'
}

function permLabel(code) {
  return labelMap.value[code] || code
}

function formatTime(v) {
  if (!v) return '-'
  return String(v).replace('T', ' ').slice(0, 19)
}

async function loadRoles() {
  try {
    const { data } = await api.get('/users/roles')
    roles.value = data.items || []
    const map = {}
    for (const g of data.permission_groups || []) {
      for (const it of g.items || []) map[it.code] = it.label
    }
    labelMap.value = map
  } catch (e) {
    // 权限不足时由接口返回提示
  }
}

async function loadUsers() {
  loading.value = true
  try {
    const { data } = await api.get('/users', {
      params: { keyword: keyword.value, page: page.value, page_size: pageSize.value },
    })
    users.value = data.items || []
    total.value = data.total || 0
  } catch (e) {
    users.value = []
  } finally {
    loading.value = false
  }
}

function openCreate() {
  editing.value = false
  editId.value = null
  Object.assign(form, {
    username: '', password: '', display_name: '', email: '', role: 'ops', enabled: true,
  })
  dialogOpen.value = true
}

function openEdit(row) {
  editing.value = true
  editId.value = row.id
  Object.assign(form, {
    username: row.username,
    password: '',
    display_name: row.display_name || '',
    email: row.email || '',
    role: row.role,
    enabled: row.enabled,
  })
  dialogOpen.value = true
}

async function save() {
  saving.value = true
  try {
    if (editing.value) {
      await api.put(`/users/${editId.value}`, {
        display_name: form.display_name,
        email: form.email,
        role: form.role,
        enabled: form.enabled,
      })
      ElMessage.success('已保存')
    } else {
      await api.post('/users', { ...form })
      ElMessage.success('用户已创建')
    }
    dialogOpen.value = false
    await loadUsers()
  } finally {
    saving.value = false
  }
}

async function toggleEnabled(row, enabled) {
  const action = enabled ? '启用' : '禁用'
  try {
    await ElMessageBox.confirm(`确定${action}用户「${row.username}」吗？`, '确认')
  } catch (e) {
    return
  }
  await api.put(`/users/${row.id}`, { enabled })
  ElMessage.success(`已${action}`)
  await loadUsers()
}

async function openResetPassword(row) {
  try {
    const { value } = await ElMessageBox.prompt(
      `为「${row.username}」设置新密码（至少 6 位）`, '重置密码',
      { inputType: 'password', inputPattern: /^.{6,}$/, inputErrorMessage: '密码至少 6 位' },
    )
    await api.put(`/users/${row.id}/password`, { new_password: value })
    ElMessage.success('密码已重置')
  } catch (e) {
    // 取消操作
  }
}

onMounted(async () => {
  await loadRoles()
  await loadUsers()
})
</script>

<style scoped>
.users-panel { padding: 4px 2px; }
.toolbar { display: flex; gap: 10px; align-items: center; margin-bottom: 12px; }
.spacer { flex: 1; }
.user-cell { display: flex; flex-direction: column; line-height: 1.3; }
.name-line { display: flex; align-items: center; gap: 6px; }
.pager { display: flex; justify-content: flex-end; margin-top: 12px; }
.role-doc { margin-top: 18px; }
.role-row { padding: 6px 0; border-bottom: 1px dashed var(--el-border-color-lighter); }
.role-row:last-child { border-bottom: none; }
.role-head { display: flex; gap: 8px; align-items: center; margin-bottom: 6px; flex-wrap: wrap; }
.perm-tags { display: flex; flex-wrap: wrap; gap: 6px; }
</style>
