<template>
  <el-dropdown v-if="links.length" trigger="click" @command="go">
    <el-button link type="primary" aria-label="关联查询">关联查询<el-icon><ArrowDown /></el-icon></el-button>
    <template #dropdown>
      <el-dropdown-menu>
        <el-dropdown-item v-for="link in links" :key="link.path" :command="link">
          {{ link.label }} · {{ link.query.keyword || link.query.ip }}
        </el-dropdown-item>
      </el-dropdown-menu>
    </template>
  </el-dropdown>
</template>

<script setup>
import { computed } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { lookupLinks } from '../utils/assetLookup'

const props = defineProps({ row: { type: Object, required: true } })
const router = useRouter()
const route = useRoute()
const links = computed(() => lookupLinks(props.row, route.path))
function go({ path, query }) {
  router.push({ path, query })
}
</script>
