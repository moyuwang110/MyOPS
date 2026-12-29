<template>
      <el-menu :default-active="activeMenu" :collapse="collapsed" :collapse-transition="false"
               router @select="$emit('select')" class="side-menu" background-color="transparent">
        <template v-for="item in items" :key="item.title">
          <el-sub-menu v-if="item.children" :index="item.title">
            <template #title>
              <el-icon><component :is="item.icon" /></el-icon>
              <span>{{ item.title }}</span>
            </template>
            <el-menu-item v-for="c in item.children" :key="c.path" :index="c.path">
              <el-icon><component :is="c.icon || item.icon" /></el-icon>
              <span>{{ c.title }}</span>
            </el-menu-item>
          </el-sub-menu>
          <el-menu-item v-else :index="item.path">
            <el-icon><component :is="item.icon" /></el-icon>
            <span>{{ item.title }}</span>
          </el-menu-item>
        </template>
      </el-menu>
</template>
<script setup>
defineProps({ items:Array, activeMenu:String, collapsed:Boolean })
defineEmits(['select'])
</script>
