import test from 'node:test'
import assert from 'node:assert/strict'
import {branches,fits,occupied} from '../src/views/assets/assetGraph.js'
test('隐藏人员管理，保留部门和业务上下游',()=>{
 const rows=['ve_rel_134','ve_rel_137','ve_rel_135'].map((relation_type,i)=>({src_id:i+5,src_type:i===2?'ve_bu':'ve_employee',dst_id:1,dst_type:'vm',relation_type}))
 rows.push({src_id:1,dst_id:9,src_type:'vm',dst_type:'app',relation_type:'contains'})
 assert.equal(branches(rows,1,{},{}).length,2)
 assert.equal(branches(rows,1,{},{} ,'in')[0].items[0].id,7)
 assert.equal(branches(rows,1,{},{} ,'out')[0].items[0].id,9)
})
test('移位保留高度，允许与自身重叠，拒绝越界和占用位',()=>{
 const d={ci_id:2,start_u:3,height:3}
 const r={units:10,devices:[d,{ci_id:null,start_u:7,height:1}]}
 assert.equal(occupied(r),4)
 assert.deepEqual([0,1,4,5,7,8,9].map(u=>fits(r,d,u)),[false,true,true,false,false,true,false])
})
