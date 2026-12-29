<template>
  <div class="login-page">
    <div class="login-card">
      <div class="brand">
        <img src="/favicon.png" alt="MYOPS" class="brand-logo" />
        <h1>MYOPS 运维平台</h1>
      </div>
      <el-form ref="formRef" :model="form" :rules="rules" label-position="top" @submit.prevent="submit" size="large">
        <el-form-item prop="username" label="账号">
          <el-input v-model="form.username" placeholder="本地账号或域账号" autocomplete="username" name="username" :prefix-icon="User" />
        </el-form-item>
        <el-form-item prop="password" label="密码">
          <el-input v-model="form.password" type="password" show-password
                    placeholder="请输入密码" autocomplete="current-password" name="password" :prefix-icon="Lock" />
        </el-form-item>
        <el-button type="primary" class="login-btn" :loading="loading" native-type="submit">
          登录
        </el-button>
      </el-form>
    </div>
  </div>
</template>

<script setup>
import { reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Lock, User } from '@element-plus/icons-vue'
import { useAuthStore } from '../stores/auth'

const auth = useAuthStore()
const router = useRouter()
const route = useRoute()
const formRef = ref()
const loading = ref(false)

const form = reactive({ username: '', password: '' })
const rules = {
  username: [{ required: true, message: '请输入账号', trigger: 'blur' }],
  password: [{ required: true, message: '请输入密码', trigger: 'blur' }],
}

async function submit() {
  if (loading.value) return
  loading.value = true
  try {
    form.username = form.username.trim()
    await formRef.value.validate()
    await auth.login(form)
    ElMessage.success('登录成功')
    router.replace(route.query.redirect || '/dashboard')
  } catch (e) {
    // 拦截器已提示错误
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
.login-page {
  box-sizing: border-box;
  min-height: 100vh;
  min-height: 100dvh;
  display: grid;
  place-items: center;
  padding: 20px;
  background:
    radial-gradient(ellipse at 8% 0%, var(--el-color-primary-light-8), transparent 62%),
    radial-gradient(ellipse at 100% 98%, #14b8a61a, transparent 55%),
    radial-gradient(var(--el-border-color-light) .8px, transparent 1px) 0 0 / 22px 22px,
    var(--el-bg-color-page);
}

.login-card {
  box-sizing: border-box;
  width: min(100%, 400px);
  padding: clamp(24px, 6vw, 40px);
  border: 1px solid var(--el-border-color-extra-light);
  border-radius: 20px;
  background: var(--el-bg-color);
  box-shadow: 0 20px 60px #132e5612, 0 4px 12px #132e5608;
}

.brand {
  display: flex;
  justify-content: center;
  align-items: center;
  gap: 12px;
  margin-bottom: 30px;
}

.brand-logo { width: 40px; height: 40px; object-fit: contain; }
.brand h1 { margin: 0; font-size: clamp(18px, 5vw, 22px); color: var(--el-text-color-primary); }
.login-card :deep(.el-form-item__label) { font-weight: 500; }
.login-card :deep(.el-input__wrapper) { min-height: 44px; border-radius: 10px; }
.login-btn {
  width: 100%;
  height: 46px;
  margin-top: 6px;
  border-radius: 10px;
  font-weight: 600;
  box-shadow: 0 5px 14px var(--el-color-primary-light-8);
}
</style>
