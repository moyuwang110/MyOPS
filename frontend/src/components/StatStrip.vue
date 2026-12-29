<template>
  <section class="stats-strip" :class="{six:items.length===6}" aria-label="关键指标">
    <component v-for="c in items" :key="c.label" :is="c.to||c.action?'button':'article'"
      @click="c.action ? c.action() : c.to && $router.push(c.to)">
      <el-icon :size="21" :style="{background:c.bg,color:c.color}"><component :is="c.icon"/></el-icon>
      <div><span>{{c.label}}</span><strong>{{c.value??'—'}}</strong></div>
    </component>
  </section>
</template>
<script setup>
defineProps({items:{type:Array,required:true}})
</script>
<style scoped>
.stats-strip{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:14px}
.six{grid-template-columns:repeat(6,minmax(0,1fr))}
button,article{display:flex;align-items:center;gap:14px;background:var(--el-bg-color);padding:17px;border:1px solid var(--el-border-color-light);border-radius:12px;font:inherit;text-align:left;color:inherit;overflow-wrap:anywhere}
button{cursor:pointer;transition:border-color .18s,box-shadow .18s}
button:hover,button:focus-visible{border-color:var(--el-color-primary);box-shadow:var(--el-box-shadow-light)}
.el-icon{width:42px;height:42px;border-radius:12px;flex:none}
span{font-size:13px;color:var(--el-text-color-regular)}
strong{display:block;font-size:24px;line-height:1.25;margin-top:3px;font-variant-numeric:tabular-nums}
@media(max-width:1430px){.six{grid-template-columns:repeat(3,minmax(0,1fr))}}
@media(max-width:1050px){.stats-strip{grid-template-columns:repeat(2,minmax(0,1fr));gap:9px}}
@media(max-width:600px){button,article{padding:10px;gap:8px}.el-icon{width:30px;height:34px}strong{font-size:20px}}
</style>
