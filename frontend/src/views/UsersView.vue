<template>
  <div class="page-container">
    <h2 class="page-title">用户与权限</h2>
    <el-card shadow="never">
      <UsersPanel />
    </el-card>
  </div>
</template>

<script setup>
import UsersPanel from './settings/UsersView.vue'
</script>
