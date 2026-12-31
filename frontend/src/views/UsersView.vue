<template>
  <div class="page-container">
    <h2 class="page-title">用户与权限</h2>
    <el-card shadow="never">
      <el-tabs v-model="active">
        <el-tab-pane label="用户管理" name="users"><UsersPanel v-if="active==='users'" /></el-tab-pane>
        <el-tab-pane label="角色管理" name="roles"><RolesPanel v-if="active==='roles'" /></el-tab-pane>
      </el-tabs>
    </el-card>
  </div>
</template>

<script setup>
import UsersPanel from './settings/UsersView.vue'
import RolesPanel from "./settings/RolesPanel.vue"
import {ref} from "vue"
const active=ref("users")
</script>
