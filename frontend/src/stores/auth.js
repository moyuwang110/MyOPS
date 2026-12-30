import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import api from '../utils/api'

const NAME_KEY = 'itops-username'
const AVATAR_KEY = 'itops-avatar'

export const useAuthStore = defineStore('auth', () => {
  // token 由后端 httpOnly Cookie 管理，前端不再持有；仅缓存用户名/头像用于显示
  const token = ref('')
  const username = ref(localStorage.getItem(NAME_KEY) || '')
  const avatar = ref(localStorage.getItem(AVATAR_KEY) || '')
  // 角色与权限点由 /auth/me 下发，刷新页面后需重新拉取
  const role = ref('')
  const roleName = ref('')
  const permissions = ref([])
  const permissionsLoaded = ref(false)
  const limited = ref(false)

  const isAdmin = computed(() => role.value === 'super_admin')

  /** 是否具备某个权限点；超级管理员恒为 true */
  function has(perm) {
    if (!perm) return true
    if (role.value === 'super_admin') return true
    return permissions.value.includes(perm)
  }

  function setSession(data) {
    token.value = data.access_token || ''
    username.value = data.username || ''
    avatar.value = data.avatar || ''
    localStorage.setItem(NAME_KEY, username.value)
    localStorage.setItem(AVATAR_KEY, avatar.value)
  }

  function applyProfile(data) {
    limited.value = !!data.limited
    username.value = data.username || ''
    avatar.value = data.avatar || ''
    role.value = data.role || ''
    roleName.value = data.role_name || data.role || ''
    permissions.value = Array.isArray(data.permissions) ? data.permissions : []
    permissionsLoaded.value = true
    localStorage.setItem(NAME_KEY, username.value)
    localStorage.setItem(AVATAR_KEY, avatar.value)
  }

  function clearProfile() {
    limited.value = false
    role.value = ''
    roleName.value = ''
    permissions.value = []
    permissionsLoaded.value = false
  }

  async function login(form) {
    // form 可能是 Vue 响应式对象，浅拷贝避免序列化异常
    const payload = { username: form.username, password: form.password }
    const { data } = await api.post('/auth/login', payload)
    setSession(data)
    // 登录后立即拉取角色与权限，供菜单/按钮显隐
    try {
      await fetchProfile()
    } catch (e) {
      // 权限拉取失败不阻断登录，路由守卫会再次尝试
    }
    return data
  }

  async function fetchProfile() {
    const { data } = await api.get('/auth/me')
    applyProfile(data)
    return data
  }

  async function updateProfile(payload) {
    const { data } = await api.put('/auth/profile', payload)
    username.value = data.username || ''
    avatar.value = data.avatar || ''
    if (data.access_token) token.value = data.access_token
    localStorage.setItem(NAME_KEY, username.value)
    localStorage.setItem(AVATAR_KEY, avatar.value)
    return data
  }

  async function changePassword(oldPassword, newPassword) {
    const { data } = await api.put('/auth/password', {
      old_password: oldPassword,
      new_password: newPassword,
    })
    return data
  }

  async function logout() {
    try {
      await api.post('/auth/logout')
    } catch (e) {
      // 忽略服务端退出失败，本地一定清除
    }
    token.value = ''
    username.value = ''
    avatar.value = ''
    clearProfile()
    localStorage.removeItem(NAME_KEY)
    localStorage.removeItem(AVATAR_KEY)
  }

  return {
    limited,
    token, username, avatar, role, roleName, permissions, permissionsLoaded, isAdmin, has,
    login, logout, setSession, fetchProfile, updateProfile, changePassword,
  }
})
