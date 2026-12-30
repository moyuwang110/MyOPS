<template>
  <div class="page-container">
    <h2 class="page-title">用户与权限</h2>
    <ResourceSettings />
    <el-card shadow="never">
      <UsersPanel />
    </el-card>
  </div>
</template>

<script setup>
import ResourceSettings from './ResourceSettings.vue'
import UsersPanel from './settings/UsersView.vue'
</script>
