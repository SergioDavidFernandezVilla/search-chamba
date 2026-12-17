import {test} from 'node:test'
import assert from 'node:assert/strict'
import {agenda,queue,localDay,offsetDay,updateTask} from '../web/app/agenda.ts'
const now=new Date(2026,11,31,23,45)
const ago=hours=>new Date(now.getTime()-hours*3600000).toISOString()
const job=(id,status='ready_for_review',decision='clear',priority=80)=>({
 id,status,analysis:{decision,priority},match_score:85,published_at:ago(24),first_seen_at:ago(1)
})
const app=(id,due,stage='technical')=>({
 id,submitted_at:ago(200),events:[{id:31,stage,due,next_action:'Preparar preguntas'}]
})

test('Orden por prioridad y exclusión de bloqueadas y enviadas',()=>{
 const rows=queue([job(1),job(2,'submitted'),job(3,'scored','blocked'),job(4,'skipped'),
   job(5,'ready_for_review','clear',96),job(6,'rejected_filter')],now)
 assert.deepEqual(rows.map(r=>r.job.id),[5,1])
 assert.ok(rows.every(r=>r.category==='ready'))
})

test('Fecha válida de publicación, límite de 24 horas y detección alternativa',()=>{
 const rows=queue([job(1),{...job(2),published_at:ago(23.99)},
   {...job(3),published_at:ago(-1)},{...job(4),published_at:null}],now)
 assert.deepEqual(rows.filter(r=>r.recent).map(r=>r.job.id),[3,4,2])
 assert.equal(rows.find(r=>r.job.id===3).known,false)
})

test('Separación de CV fallidos, revisión, crecimiento y preparación',()=>{
 const broken=job(1,'scored')
 broken.analysis.cv_report={errors:['Error']}
 const rows=queue([broken,job(2,'scored','review'),job(3,'scored','below'),job(4,'scored'),
   {...job(5,'scored','below'),match_score:54}],now)
 assert.deepEqual(rows.map(r=>r.category),['review','review','growth','waiting'])
})

test('Agenda local en el cambio de año y exclusión de cierres',()=>{
 assert.equal(localDay(now),'2026-12-31')
 assert.equal(offsetDay(now,1),'2027-01-01')
 const apps=[app(1,'2026-12-31'),app(2,'2026-12-30'),app(3,'2027-01-07'),app(4,'2027-01-08'),
   app(5,null),...['withdrawn','hired','rejected'].map(stage=>app(6,'2026-12-31',stage))]
 assert.deepEqual(agenda(apps,now).map(t=>t.group),['late','today','upcoming','later','undated'])
})

test('Completar y aplazar conservan etapa y revisión',()=>{
 const [item]=agenda([app(1,localDay(now))],now)
 const done=updateTask(item,null)
 assert.equal(done.stage,'technical')
 assert.equal(done.revision,31)
 assert.equal(done.next_action,'')
 assert.equal(done.due,null)
 const later=updateTask(item,offsetDay(now,1))
 assert.equal(later.next_action,item.action)
 assert.equal(later.due,'2027-01-01')
})

test('Sugerencias tras siete días naturales y descarte persistente',()=>{
 const a={id:1,events:[],submitted_at:ago(168)}
 const [item]=agenda([a,{...a,id:2,submitted_at:ago(144)}],now)
 assert.equal(item.group,'suggested')
 const dismissed=updateTask(item,null)
 assert.equal(dismissed.revision,0)
 assert.equal(dismissed.stage,'submitted')
 assert.deepEqual(agenda([{...a,events:[dismissed]}],now),[])
})

test('La cola diaria excluye cierres y separa comprobaciones pendientes',()=>{
 const list=queue(['closed','expired','active','unknown','unavailable'].map((availability,i)=>({...job(i),availability})),now)
 assert.deepEqual(list.map(row=>row.category),['ready','review','review'])
})

test('La selección de proyectos obsoleta pasa a revisión',()=>{
 const j=job(1)
 j.analysis.strategy={review:true,reason:'Revisar proyectos'}
 const [item]=queue([j],now)
 assert.equal(item.category,'review')
 assert.equal(item.reason,'Revisar proyectos')
})

test('Sugerir seguimiento tras una entrevista sin próxima acción y respetar descartes',()=>{
 const interview={id:10,stage:'screen',recorded_at:ago(192),note:'',next_action:''}
 const a={id:1,events:[interview],submitted_at:ago(240)}
 const [item]=agenda([a],now)
 assert.equal(item.group,'suggested')
 assert.equal(updateTask(item,null).stage,'screen')
 assert.deepEqual(agenda([{...a,events:[{...interview,note:'Sugerencia descartada'}]}],now),[])
})
