<template>
  <div class="links">
    <router-link v-if="asset.rack" :to="{path:'/assets/dcim',query:{rack:asset.rack.id}}">
      机柜 {{asset.rack.name}} · {{asset.rack.start}}–{{asset.rack.start+asset.rack.height-1}}U
    </router-link>
    <div v-for="ip in asset.ips" :key="ip" class="links">
      <strong>{{ip}}</strong>
      <router-link :to="{path:'/ipam',query:{ip}}">IPAM · {{status(ip)}}</router-link>
      <router-link v-if="!auth.limited && auth.has('alert.view')" :to="{path:'/alerts',query:{ip}}">告警</router-link>
      <router-link :to="{path:'/logs',query:{ip}}">日志</router-link>
      <router-link v-for="o in objects.filter(o=>o.ip===ip)" :key="o.id" :to="{path:'/apm',query:{source:o.id}}">APM · {{o.name}}</router-link>
    </div>
    <small v-if="failed">APM 对象读取失败</small>
  </div>
</template>
<script setup>
import {onMounted,ref} from 'vue'
import api from '../../utils/api'
import {useAuthStore} from '../../stores/auth'
const props=defineProps({asset:Object})
const auth=useAuthStore(),objects=ref([]),failed=ref(false)
function status(ip){
  const labels={used:'已使用',free:'空闲',unknown:'未知',reserved:'预留',conflict:'冲突'}
  return props.asset.addresses?.filter(a=>a.ip===ip).map(a=>labels[a.status]||a.status).join(' / ')||'未登记'
}
onMounted(async()=>{
  if(auth.limited || !auth.has('log.view') || !props.asset.ips?.length) return
  try{ objects.value=(await api.get('/apm/objects')).data }
  catch{ failed.value=true }
})
</script>
<style scoped>
.links{display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin:6px 0;font-size:13px}
a{color:var(--el-color-primary);text-decoration:none}
</style>
