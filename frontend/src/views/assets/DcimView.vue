<template>
  <div class="page-container">
    <h2 class="page-title">机柜管理</h2>
    <el-card shadow="never">
      <div class="toolbar">
        <el-input v-model="term" clearable placeholder="搜索机房、机柜或设备" style="width:265px"/>
        <span class="stats">{{filtered.length}} 个机柜 · 空闲 {{filtered.reduce((n,r)=>n+r.units-used(r),0)}} U</span>
        <el-button @click="load()">刷新</el-button>
        <el-button v-if="editable" type="primary" @click="edit()">新增机柜</el-button>
      </div>
      <el-empty v-if="!filtered.length" description="暂无匹配机柜"/>
      <div class="cards">
        <button class="rack-card" v-for="r in filtered" :key="r.id" @click="open(r.id)">
          <header><strong>{{r.name}}</strong><span>{{r.units}}U</span></header>
          <p>{{r.room || '未指定机房'}}</p>
          <div class="summary">
            <div class="mini" :style="grid(r,3)">
              <i v-for="d in r.devices" :key="d.start_u" :style="position(r,d)" :class="{masked:!d.ci_id}"></i>
            </div>
            <div class="counts">
              <b>{{r.units-used(r)}}<small> U 空闲</small></b>
              <span>{{r.devices.length}} 台设备</span>
              <span>已用 {{used(r)}} U</span>
              <el-progress :percentage="Math.round(used(r)*100/r.units)" :stroke-width="5" :show-text="false"/>
              <span>占用率 {{Math.round(used(r)*100/r.units)}}%</span>
            </div>
          </div>
        </button>
      </div>
    </el-card>
    <el-drawer v-model="expanded" :title="rack?.name || '机柜详情'" size="min(890px,96vw)" @closed="endDrag">
      <template v-if="rack">
        <div class="toolbar">
          <el-select v-model="selected" style="width:168px" @change="endDrag">
            <el-option v-for="r in racks" :key="r.id" :label="r.name" :value="r.id"/>
          </el-select>
          <template v-if="editable">
            <el-button @click="edit(rack)">编辑机柜</el-button>
            <el-popconfirm title="确认删除此空机柜？" @confirm="run(()=>api.delete(base+'/racks/'+selected))">
              <template #reference><el-button :disabled="!!occupied" type="danger" plain>删除</el-button></template>
            </el-popconfirm>
            <el-button type="primary" @click="mount()">设备上架</el-button>
          </template>
        </div>
        <p class="stats" v-if="editable">拖动设备到目标底部 U 位，绿色可放置，红色表示冲突。松开后确认保存。</p>
        <div class="layout">
          <div class="cabinet" :style="grid(rack,22)" @dragleave="leave" @dragover.prevent="preview" @drop.prevent="drop">
            <button v-for="slot in slots" :key="slot.u" class="slot" :class="{occupied:slot.device}"
                    :style="{gridRow:rack.units-slot.u+1}" :disabled="!editable || !!slot.device"
                    @click="mount(null,slot.u)"><small>{{slot.u}}U</small><span v-if="!slot.device">空闲</span></button>
            <button v-for="d in rack.devices" :key="'d'+d.start_u" class="device" :class="{masked:!d.ci_id}"
                    :style="position(rack,d)" :draggable="editable && !!d.ci_id" :disabled="!editable || !d.ci_id"
                    :title="d.name+' · '+d.start_u+'U'" @dragstart="drag($event,d)" @dragend="endDrag" @click="mount(d)">
              {{d.name}} · {{d.height}}U
            </button>
            <div v-if="dragged && target" class="ghost" :class="{blocked:!allowed}"
                 :style="position(rack,{start_u:target,height:Math.min(dragged.height,rack.units-target+1)})">
              {{allowed?'移至 '+target+'U':'超出容量或已占用'}}
            </div>
          </div>
        <div>
          <h3>{{rack.name}} · {{rack.units}}U</h3>
          <p>{{rack.room || '未指定机房'}} · 占用 {{occupied}}U · 空闲 {{rack.units-occupied}}U</p>
          <el-progress :percentage="Math.round(occupied*100/rack.units)" />
          <el-table :data="rack.devices" empty-text="暂无在架设备">
            <el-table-column label="资产" min-width="140">
              <template #default="{row}"><span v-if="!row.ci_id">已占用</span><router-link v-else :to="{path:'/assets',query:{ci:row.ci_id}}">{{row.name}}</router-link></template>
            </el-table-column>
            <el-table-column label="位置"><template #default="{row}">{{row.start_u}}–{{row.start_u+row.height-1}}U</template></el-table-column>
            <el-table-column v-if="editable" label="操作" width="125">
              <template #default="{row}">
                <el-button v-if="row.ci_id" link type="primary" @click="mount(row)">移位</el-button>
                <el-popconfirm title="下架将释放 U 位，保留资产" @confirm="run(()=>api.delete(base+'/devices/'+row.ci_id,{params:{rack_id:selected}}))">
                  <template #reference><el-button link type="danger">下架</el-button></template>
                </el-popconfirm>
              </template>
            </el-table-column>
          </el-table>
        </div>
      </div>
      </template>
    </el-drawer>
    <el-dialog v-model="visible" :title="title" width="min(460px,95vw)">
      <el-form label-width="90px">
        <template v-if="isRack">
          <el-form-item label="机房"><el-input v-model.trim="form.room" maxlength="128"/></el-form-item>
          <el-form-item label="机柜编号"><el-input v-model.trim="form.name" maxlength="64"/></el-form-item>
          <el-form-item label="总 U 数"><el-input-number v-model="form.units" :min="1" :max="100" :precision="0"/></el-form-item>
        </template>
        <template v-else>
          <el-form-item label="设备">
            <span v-if="form.previous_rack">{{form.name}}</span>
            <el-select v-else v-model="form.ci_id" filterable remote :remote-method="search" placeholder="搜索资产名称或 IP">
              <el-option v-for="o in options" :key="o.id" :label="o.name+' · '+o.type_name+' #'+o.id" :value="o.id"/>
            </el-select>
          </el-form-item>
          <el-form-item label="目标机柜"><el-select v-model="form.rack_id"><el-option v-for="r in racks" :key="r.id" :value="r.id" :label="r.name"/></el-select></el-form-item>
          <el-form-item label="起始 U 位"><el-input-number v-model="form.start_u" :min="1" :max="100" :precision="0"/></el-form-item>
          <el-form-item label="占用 U 数"><el-input-number v-model="form.height" :min="1" :max="100" :precision="0"/></el-form-item>
        </template>
      </el-form>
      <template #footer><el-button @click="visible=false">取消</el-button><el-button type="primary" :loading="busy" @click="save">保存</el-button></template>
    </el-dialog>
  </div>
</template>
<script setup>
import {occupied as used,fits} from './assetGraph'
import {ref,computed,onMounted} from 'vue'
import {ElMessage} from 'element-plus'
import api from '../../utils/api'
import {useAuthStore} from '../../stores/auth'
import {useRoute} from 'vue-router'
const route=useRoute()
const auth=useAuthStore(), base='/assets/dcim'
const racks=ref([]),selected=ref(),options=ref([]),visible=ref(false),busy=ref(false)
const title=ref(''),form=ref({}),isRack=ref(false)
const rack=computed(()=>racks.value.find(r=>r.id===selected.value))
const expanded=ref(false),term=ref(''),dragged=ref(null),target=ref(null)
const editable=computed(()=>!auth.limited && auth.isAdmin)
const filtered=computed(()=>racks.value.filter(r=>[r.room,r.name,...r.devices.map(d=>d.name)]
  .some(v=>v?.toLowerCase().includes(term.value.trim().toLowerCase()))))
const grid=(r,size)=>({gridTemplateRows:'repeat('+r.units+','+size+'px)'})
const position=(r,d)=>({gridRow:(r.units-d.start_u-d.height+2)+' / span '+d.height})
const allowed=computed(()=>fits(rack.value,dragged.value,target.value))
function open(id){selected.value=id;expanded.value=true}
function drag(event,d){
  if(!editable.value || !d.ci_id || busy.value)return event.preventDefault()
  dragged.value=d
  event.dataTransfer.effectAllowed='move'
  event.dataTransfer.setData('text/plain',String(d.ci_id))
}
function endDrag(){dragged.value=null;target.value=null}
function leave(e){if(!e.currentTarget.contains(e.relatedTarget))target.value=null}
function preview(event){
  if(!dragged.value)return
  const box=event.currentTarget.querySelector('.slot').getBoundingClientRect()
  const u=rack.value.units-Math.floor((event.clientY-box.top)/box.height)
  target.value=u>=1 && u<=rack.value.units ? u : null
}
function drop(event){
  if(!dragged.value)return
  preview(event)
  const d=dragged.value,u=target.value
  if(!allowed.value)ElMessage.warning('目标 U 位已占用或超出机柜容量')
  else if(u!==d.start_u){
    mount(d)
    form.value.start_u=u
    title.value='确认移位 · '+d.start_u+'U → '+u+'U'
  }
  endDrag()
}
const occupied=computed(()=>rack.value?.devices.reduce((n,d)=>n+d.height,0)||0)
const slots=computed(()=>Array.from({length:rack.value.units},(_,i)=>{
  const u=rack.value.units-i
  return {u,device:rack.value.devices.find(d=>d.start_u<=u && u<d.start_u+d.height)}
}))
async function load(id=selected.value){
  try{
    racks.value=(await api.get(base+'/racks')).data
    selected.value=racks.value.some(r=>r.id===id)?id:racks.value[0]?.id
    if(id && id!==selected.value)expanded.value=false
  }catch{ElMessage.error('读取机柜失败')}
}
async function search(keyword=''){
  options.value=(await api.get('/assets/instances',{params:{keyword,page_size:50}})).data.items
}
function edit(r){
  isRack.value=true
  form.value=r?{id:r.id,name:r.name,room:r.room,units:r.units}:{units:42}
  title.value=r?'编辑机柜':'新增机柜'
  visible.value=true
}
function mount(d,u=1){
  if(auth.limited || !auth.isAdmin) return
  isRack.value=false
  form.value={rack_id:selected.value,start_u:u,height:1,...d,previous_start:d?.start_u,previous_height:d?.height,previous_rack:d?selected.value:null}
  title.value=d?'设备移位':'设备上架'
  if(!d) search()
  visible.value=true
}
function save(){
  const f=form.value
  if(isRack.value){
    if(!f.name) return ElMessage.warning('请输入机柜编号')
    return run(()=>f.id?api.put(base+'/racks/'+f.id,f):api.post(base+'/racks',f))
  }
  if(!f.ci_id) return ElMessage.warning('请选择设备')
  return run(()=>api.put(base+'/devices/'+f.ci_id,f),f.rack_id)
}
async function run(action,id){
  if(busy.value)return
  busy.value=true
  try{
    const {data}=await action()
    visible.value=false
    await load(data.id||id||selected.value)
  }catch(e){ElMessage.error(e.response?.data?.message||'未能保存，请核对输入')}
  finally{busy.value=false}
}
onMounted(async()=>{
  const id=Number(route.query.rack)
  await load(id)
  if(id && selected.value===id)open(id)
})
</script>
<style scoped>
.toolbar,.rack-card header,.summary{display:flex;align-items:center;gap:12px}
.toolbar{flex-wrap:wrap}
.stats,.rack-card p,.counts{color:var(--el-text-color-regular);font-size:13px}
.stats{margin-right:auto}
.cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,240px));gap:16px;margin-top:16px}
.rack-card{text-align:left;background:var(--el-bg-color);border:1px solid var(--el-border-color);border-radius:10px;padding:15px;cursor:pointer;color:var(--el-text-color-primary)}
.rack-card:hover,.rack-card:focus-visible{border-color:var(--el-color-primary);box-shadow:0 5px 16px #24548316}
.rack-card header{justify-content:space-between;font-size:16px}
.rack-card header span{color:var(--el-color-primary);font-size:13px}
.rack-card p{margin:5px 0 12px}
.summary{gap:18px}
.mini,.cabinet{display:grid;background:#28384e;border-radius:6px;position:relative}
.mini{width:76px;padding:6px;max-height:160px;overflow:hidden}
.mini i{grid-column:1;background:#74c9ce;border-bottom:1px solid #28384e}
.counts{display:grid;gap:7px;flex:1}
.counts b{font-size:22px;color:var(--el-text-color-primary)}
.counts small{font-size:12px;font-weight:400}
.layout{display:grid;grid-template-columns:minmax(232px,34%) minmax(0,1fr);gap:24px;margin-top:14px}
.cabinet{padding:7px;height:max-content}
.slot,.device,.ghost{grid-column:1;min-width:0;font-size:12px;cursor:pointer;border:0;border-radius:3px;white-space:nowrap;text-overflow:ellipsis;overflow:hidden}
.slot{display:flex;align-items:center;gap:18px;background:#374b63;color:#c8d4e3;border-bottom:1px solid #28384e}
.slot small{width:29px;text-align:right}
.device,.ghost{z-index:1;margin:1px 0 1px 42px;background:#b2e9e4;color:#114842}
.device:enabled{cursor:grab}
.slot:disabled,.device:disabled{cursor:default}
.device:enabled:hover,.slot:enabled:hover{outline:1px solid #71bbff}
.mini .masked,.masked{background:#708197;color:white}
.ghost{display:grid;place-items:center;z-index:2;pointer-events:none;background:#138a62;color:white}
.blocked{background:#c74450}
@media(max-width:760px){.layout{grid-template-columns:1fr}}
</style>
