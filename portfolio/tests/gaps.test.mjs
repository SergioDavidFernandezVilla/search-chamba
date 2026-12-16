import {test} from 'node:test'
import assert from 'node:assert/strict'
import {analyze,companions,opportunities,skillKey,project} from '../web/app/gaps.ts'

const now=Date.parse('2026-12-16T12:00:00Z')
const filters={days:0,minimum:0,track:'',mandatory:false}
const req=(name,status='missing',kind='mandatory')=>({name,status,kind,quote:name,quote_verified:true})
const job=(id,...requirements)=>({id,status:'scored',match_score:85,remote_eligible:'confirmed',
 first_seen_at:'2026-12-15T00:00:00Z',analysis:{track:'ai_systems',decision:'blocked',requirements}})
const analyzeJobs=(jobs,options={})=>analyze(jobs,{...filters,...options},now)

test('Una sola demanda por alias y vacante, sin separar alternativas',()=>{
 const j=job(1,req('AWS','unknown'),req('Amazon Web Services'),req('Go or Python'))
 const {ranked,cohort}=analyzeJobs([j,j])
 assert.equal(cohort.length,1)
 assert.equal(ranked.length,2)
 assert.equal(ranked.find(s=>s.key==='aws').missing,1)
 assert.equal(ranked.find(s=>s.key==='aws').unknown,0)
 assert.equal(skillKey('Go or Python'),'go or python')
 assert.notEqual(skillKey('C++'),skillKey('C#'))
})
test('Distingue la evidencia pendiente, los equivalentes y la prioridad',()=>{
 const {ranked}=analyzeJobs([job(1,req('Redis','missing','preferred'),req('SQL','unknown'),req('Go','equivalent'))])
 assert.deepEqual(ranked.map(s=>s.key),['sql','redis','go'])
 assert.equal(ranked[0].missing,0)
 assert.equal(ranked[0].unknown,1)
 assert.equal(ranked[2].weight,0)
})
test('Excluye vacantes no aplicables, condiciones contractuales y citas sin verificar',()=>{
 const j=job(1,req('Go'))
 const result=analyzeJobs([j,{...j,id:2,status:'submitted'},{...j,id:3,remote_eligible:'incompatible'},
  job(4,req('Visa','missing','contract')),job(5,{...req('Python'),quote_verified:false}),job(6)])
 assert.equal(result.excluded,3)
 assert.deepEqual(result.cohort,[j])
})
test('Filtros de periodo, afinidad, especialidad y obligatoriedad',()=>{
 const j=job(1,req('AWS'),req('Redis','missing','preferred'))
 assert.equal(analyzeJobs([j],{mandatory:true}).ranked.length,1)
 assert.equal(analyzeJobs([j],{minimum:86}).cohort.length,0)
 assert.equal(analyzeJobs([j],{track:'graphics_gpu'}).cohort.length,0)
 assert.equal(analyzeJobs([j],{days:1}).cohort.length,0)
 assert.equal(analyzeJobs([{...j,published_at:'2026-12-16T10:00:00Z'}],{days:1}).cohort.length,1)
})
test('La simulación exige resolver todos los impedimentos sin modificar el puntaje',()=>{
 const a=job(1,req('AWS'),req('Postgres','unknown'))
 a.analysis.blockers=['Amazon Web Services']
 a.analysis.pending=['PostgreSQL']
 const low={...a,id:2,match_score:74}
 const extra={...a,id:3,analysis:{...a.analysis,blockers:['Otra barrera']}}
 const contract=job(4,req('AWS'),req('Visa','unknown','contract'))
 const cohort=[a,low,extra,contract]
 const before=JSON.stringify(cohort)
 assert.equal(opportunities(cohort,new Set(['aws'])).length,0)
 assert.deepEqual(opportunities(cohort,new Set(['aws','postgresql','visa'])),[a])
 assert.equal(JSON.stringify(cohort),before)
})
test('Las recomendaciones conjuntas se basan en las mismas vacantes',()=>{
 const {ranked}=analyzeJobs([job(1,req('K8s'),req('AWS')),job(2,req('Kubernetes'),req('AWS','met')),job(3,req('SQL'))])
 const related=companions(ranked.find(s=>s.key==='kubernetes'),ranked)
 assert.deepEqual(related.map(s=>[s.key,s.count]),[['aws',1]])
 assert.match(project('postgresql','backend_fullstack'),/consulta/)
})
