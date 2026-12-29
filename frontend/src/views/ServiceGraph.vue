<template>
<div class="shell" ref="shell">
 <div class="toolbar">
  <b>链路拓扑</b><span><i>━━</i> 网络映射　┄┄ 承载 / 归属　→ 服务调用</span>
  <el-button-group><el-button @click="zoom(.8)">缩小</el-button><el-button @click="fit">适应画布</el-button><el-button @click="zoom(1.25)">放大</el-button><el-button @click="fullscreen">全屏</el-button></el-button-group>
 </div>
 <div class="workspace">
  <svg ref="canvas" class="canvas" @pointerdown="begin($event)" @pointermove="move" @pointerup="stop" @pointercancel="stop" @wheel.prevent="zoom($event.deltaY<0?1.1:.91,$event)">
   <defs><marker id="apm-arr" markerWidth="7" markerHeight="7" refX="6" refY="3" orient="auto"><path d="M0,0 L6,3 L0,6" fill="context-stroke"/></marker></defs>
   <g :transform="'translate('+pan.x+','+pan.y+') scale('+scale+')'">
    <g v-for="e in graph.edges" :key="e.id" class="link" @pointerdown.stop @click="pick(e)">
     <path :d="line(e)" fill="none" stroke="transparent" stroke-width="20"/>
     <path :d="line(e)" fill="none" :stroke="e.color" :stroke-dasharray="e.type==='host'?'6 4':''" :stroke-width="focus?.id===e.id?4:2" :marker-end="e.type==='host'?'':'url(#apm-arr)'"/>
     <text :x="mid(e).x" :y="mid(e).y-5" text-anchor="middle">{{e.label}}</text>
    </g>
    <g v-for="n in graph.nodes" :key="n.id" :transform="'translate('+pos(n).x+','+pos(n).y+')'" class="vertex" @pointerdown.stop="begin($event,n)" tabindex="0" @keydown.enter="pick(n)">
     <rect width="184" height="82" rx="11" fill="var(--el-bg-color)" :stroke="focus?.id===n.id?'#247af1':n.color" :stroke-width="focus?.id===n.id?3:1.6"/>
     <circle cx="16" cy="18" r="5" :fill="n.color"/>
     <text x="28" y="22" font-size="12" :fill="n.color">{{n.label}}</text>
     <text x="12" y="46" font-size="15" font-weight="600" fill="var(--el-text-color-primary)">{{short(n.name)}}</text>
     <text x="12" y="68" font-size="12" fill="var(--el-text-color-secondary)">{{short(n.note)}}</text><title>{{n.name}} · {{n.note}}</title>
    </g>
   </g>
  </svg>
  <aside><b>{{focus?.name||'节点详情'}}</b>
   <p v-if="!focus">点击节点或连线查看详情。拖动空白区域平移，滚轮缩放，节点可拖动。</p>
   <template v-if="focus"><p>{{focus.note}}</p>
    <div v-for="(v,k) in focus.fields" :key="k" class="pair"><small>{{k}}</small><div>{{v??'暂无数据'}}</div></div>
    <el-button v-if="focus.item" type="primary" link @click="inspect">查看调用记录 →</el-button>
   </template>
   <p v-if="info.notes?.length">{{info.notes.join(' · ')}}</p>
   <p v-if="!info.relations?.some(r=>r.rel==='connected_to')">未确认物理交换机端口。网段与网关表示配置关系。</p>
  </aside>
 </div>
</div>
</template>
<script setup>
import {ref,computed,nextTick,onMounted,onUnmounted,watch} from 'vue'
const props=defineProps(['object','info','root','deps','tone'])
const emit=defineEmits(['inspect'])
const canvas=ref(),shell=ref(),pan=ref({x:0,y:0}),scale=ref(1),coords=ref({}),selected=ref('')
const short=s=>Array.from(String(s||'')).length>19?Array.from(String(s)).slice(0,18).join('')+'…':s
const pct=v=>v==null?'暂无数据':v+'%'
const graph=computed(()=>{
 const o=props.object||{},a=props.info||{},net=a.subnet||{},local=a.local||{},vm=a.vm||{},mon=a.monitor||{},nodes=[],edges=[]
 const blue='#397bdd',gray='#8795a7',red='#d44848'
 function node(id,x,y,label,name,note,fields,color=blue,item){const n={id,x,y,label,name,note,fields,color,item};nodes.push(n);return n}
 function link(from,to,label,type='host',fields={},item=null){
  if(!from||!to)return
  edges.push({from,to,label,id:from.id+'~'+to.id,type,fields:{关系:label,...fields},item,color:type==='call'?to.color:type==='net'?blue:gray,name:from.name+' → '+to.name,note:label})
 }
 const perf=d=>({调用次数:d.n,失败次数:d.errors,'平均耗时（毫秒）':d.mean,'P95（毫秒）':d.p95,最近调用:d.last})
 const app=node('app',870,220,o.kind==='http'?'拨测目标':'应用服务',o.name,props.root.n?props.root.n+' 次 · P95 '+props.root.p95+' ms':'窗口内暂无请求',perf(props.root),props.tone(props.root)['--tone'],props.root)
 const alerts=a.alerts||[]
 const host=o.ip&&node('host',290,220,vm.name||local.model?.includes('VMware')?'虚拟服务器':'关联主机',o.ip,vm.name||o.host,
 {来源:'Zabbix / 资产中心',主机:o.host,系统:mon.os||a.asset?.os,主机可用性:mon.available_label,处理器:pct(mon.cpu),内存:pct(mon.memory),磁盘:pct(mon.disk),虚拟机:vm.name,电源:vm.power==='poweredOn'?'已开机':vm.power,当前告警:alerts.map(r=>r.name).join('；')||'未取得活动告警'},alerts.length||mon.available==='2'?red:mon.available==='1'?'#16996a':gray)
 if(host){
  if(vm.esxi)link(node('esxi',290,55,'物理宿主机',vm.esxi,'VMware ESXi',{来源:'vCenter',集群:vm.cluster,虚拟机:vm.name,处理器:pct(a.hypervisor?.cpu),内存:pct(a.hypervisor?.memory),监控状态:a.hypervisor?.available_label}),host,'承载')
  const gw=local.gateway||net.gateway
  if(gw||net.cidr){
   const network=node('network',0,220,'网络归属',net.cidr||gw,local.device||net.name,{来源:local.ip?'宿主机快照 / IPAM':'IPAM',网关:gw,网段:net.cidr,名称:net.name,网卡:local.device,虚拟局域网:net.vlan,流量及丢包:mon.traffic?.map(t=>t.key+' '+t.value+' '+t.unit+' · '+new Date(Number(t.clock)*1000).toLocaleTimeString('zh-CN')).join('；')||'暂无已采集数据'})
   link(network,host,net.vlan?'VLAN '+net.vlan:'网段归属','host',network.fields)
  }
  if(a.entry){
   const front=node('entry',580,220,'容器入口','Nginx',a.entry+' → 80',{来源:'Docker Compose 快照',前端容器:local.services?.frontend,后端容器:local.services?.backend,采集时间:new Date(local.time*1000).toLocaleString('zh-CN')})
   link(host,front,'端口映射','net',front.fields)
   link(front,app,o.kind==='http'?'健康检查':'反向代理','net',{来源:'前端 Nginx 配置',上游:'backend:8000'})
   if(o.kind==='local'){
    const proc=node('proc',580,395,'后端容器',local.services.backend,'FastAPI · 8000',{来源:'Docker Compose 快照',运行节点:o.ip})
    link(host,proc,'承载');link(proc,app,'运行服务')
   }
  }else link(host,app,'主机关联','host',{来源:'监控对象配置'})
  ;(a.mappings||[]).forEach((m,i)=>{const p=node('map'+i,0,395+i*110,'网络映射',m.public||m.name,'外部端口 '+m.port,{来源:'资产中心',外部端口:m.port,内部地址:m.private,内部端口:m.inside});link(p,host,'端口映射','net',p.fields)})
  ;(a.relations||[]).forEach((r,i)=>{const n=node('rel'+i,290,530+i*110,'关联资产',r.name,r.source==='manual'?'手工登记':'推断关系',{来源:'资产中心',置信度:r.confidence});link(r.inbound?n:host,r.inbound?host:n,({runs_on:'运行于',connected_to:'连接',depends_on:'依赖'})[r.rel]||'关联','host',n.fields)})
 }
 props.deps.forEach((d,i)=>{
  const n=node(d.kind+':'+d.target,1160,Math.max(0,220-(props.deps.length-1)*59)+i*118,({db:'数据库',mq:'消息中间件',http:'外部接口'})[d.kind]||'下游',d.target,'P95 '+d.p95+' ms',perf(d),props.tone(d)['--tone'],d)
  link(app,n,d.n+' 次','call',perf(d),d)
 })
 return {nodes,edges}
})
const focus=computed(()=>[...graph.value.nodes,...graph.value.edges].find(n=>n.id===selected.value))
function pick(n){selected.value=n.id}
async function inspect(){if(document.fullscreenElement)await document.exitFullscreen();emit('inspect',focus.value.item)}
const pos=n=>coords.value[n.id]||n
function ends(e){const a=pos(e.from),b=pos(e.to),dx=b.x-a.x,dy=b.y-a.y
 return !dx?[a.x+92,a.y+(dy>0?82:0),b.x+92,b.y+(dy>0?0:82)]:[a.x+(dx>0?184:0),a.y+41,b.x+(dx>0?0:184),b.y+41]}
function mid(e){const [x,y,u,v]=ends(e);return {x:(x+u)/2,y:(y+v)/2}}
function line(e){const [x,y,u,v]=ends(e),m=(x+u)/2;return 'M'+x+' '+y+' C'+m+' '+y+' '+m+' '+v+' '+u+' '+v}
let drag,observer
function begin(e,n){canvas.value.setPointerCapture(e.pointerId);if(n)pick(n);drag={n,start:n?pos(n):pan.value,x:e.clientX,y:e.clientY}}
function move(e){if(!drag)return;const {n,start,x,y}=drag,k=n?scale.value:1,p={x:start.x+(e.clientX-x)/k,y:start.y+(e.clientY-y)/k};if(n)coords.value[n.id]=p;else pan.value=p}
function stop(){drag=null}
function zoom(f,e){const r=canvas.value.getBoundingClientRect(),x=e?e.clientX-r.left:r.width/2,y=e?e.clientY-r.top:r.height/2,k=Math.min(2.5,Math.max(.15,scale.value*f))/scale.value;pan.value={x:x-(x-pan.value.x)*k,y:y-(y-pan.value.y)*k};scale.value*=k}
function fit(){
 if(!canvas.value)return
 coords.value={}
 const X=graph.value.nodes.map(n=>n.x),Y=graph.value.nodes.map(n=>n.y),x=Math.min(...X),y=Math.min(...Y),w=Math.max(...X)+184-x,h=Math.max(...Y)+82-y
 const r=canvas.value.getBoundingClientRect(),k=Math.max(.35,Math.min(1.2,(r.width-36)/w,(r.height-40)/h))
 scale.value=k;pan.value={x:(r.width-w*k)/2-x*k,y:Math.max(20,(r.height-h*k)/2)-y*k}
}
function fullscreen(){
 if(document.fullscreenElement)document.exitFullscreen()
 else if(shell.value.requestFullscreen)shell.value.requestFullscreen()
}
watch(()=>graph.value.nodes.map(n=>n.id).join('|'),()=>nextTick(fit))
watch(()=>props.object?.id,()=>{selected.value=''})
onMounted(()=>{observer=new ResizeObserver(fit);observer.observe(canvas.value)})
onUnmounted(()=>observer?.disconnect())
</script>
<style scoped>
.shell{background:var(--el-bg-color);padding:14px;border:1px solid var(--el-border-color-light);border-radius:10px;margin-top:16px}
.toolbar{display:flex;align-items:center;flex-wrap:wrap;gap:16px;margin-bottom:12px}.toolbar span{font-size:12px;flex:1;color:var(--el-text-color-secondary)}i{color:#397bdd}
.workspace{display:grid;grid-template-columns:minmax(0,1fr) 230px}.canvas{width:100%;height:455px;background:radial-gradient(var(--el-border-color) 1px,transparent 1px) 0 0/18px 18px;cursor:grab;touch-action:none;user-select:none}
aside{padding:14px;border-left:1px solid var(--el-border-color-light);max-height:455px;overflow:auto;overflow-wrap:anywhere}
.shell:fullscreen .canvas,.shell:fullscreen aside{height:88vh;max-height:88vh}
p,small{color:var(--el-text-color-secondary);font-size:12px;line-height:1.7}.pair{margin:10px 0;font-size:13px}
.vertex,.link{cursor:pointer}.vertex:hover rect{stroke-width:3}.link text{font-size:12px;fill:var(--el-text-color-regular);stroke:var(--el-bg-color);stroke-width:5;paint-order:stroke}
@media(max-width:850px){.workspace{display:block}aside{max-height:180px}.canvas{height:330px}}
</style>
