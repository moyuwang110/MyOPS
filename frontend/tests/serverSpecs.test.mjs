import test from 'node:test'
import assert from 'node:assert/strict'
import {choices,spec,capacity,sizeValue,items,changed} from '../src/views/assets/serverSpecs.js'
test('常用系统优先并尊重模型枚举',()=>{
 const os=choices('os',{data_type:'enum',enum_options:['Debian','Ubuntu','Rocky Linux 10']})
 assert.deepEqual(os,['Rocky Linux 10','Ubuntu','Debian'])
 assert.equal(spec('ve_feiliservers','feilios'),'os')
 assert.equal(spec('ve_switch','ram_size'),'')
 assert.ok(choices('os',{}).includes('Windows Server 2022'))
})
test('容量单位、同容量磁盘及端口不丢失',()=>{
 assert.deepEqual(['100','16G','1.47TB','unknown','0'].map(capacity),['100G','16G','1.47TB','unknown','0'])
 assert.deepEqual(['50g','100GB','1.5TB','0','-1',''].map(sizeValue),['50','100','1.5TB',null,null,null])
 assert.deepEqual(items('["100","100"]'),['100','100'])
 assert.deepEqual(items(['UDP1434','SQL5022']),['UDP1434','SQL5022'])
})
test('只提交改动的属性，保留显式清空',()=>{
 const old={os_version:'legacy',vdisk:['100','100'],firewallPort:['80']}
 assert.deepEqual(changed({...old,vdisk:['100','100'],firewallPort:[],cpu_count:8},old),{firewallPort:[],cpu_count:8})
})
