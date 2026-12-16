import {test} from 'node:test'
import assert from 'node:assert/strict'
import {prepare} from '../web/app/preparation.ts'

const app={title:'Software Engineer',company:'Demo',events:[],track:'backend_fullstack'}
const ctx={excerpt:'Demo',requirements:[
 {kind:'preferred',name:'Python',status:'met',ids:['B']},
 {kind:'mandatory',name:'PostgreSQL',status:'unknown',ids:[]}
]}

test('Prioriza la brecha obligatoria y conserva el respaldo de los logros',()=>{
 const result=prepare({...app,events:[{stage:'technical'}]},ctx)
 assert.equal(result.questions[0].ref.name,'PostgreSQL')
 assert.match(result.questions[0].en,/query/)
 assert.deepEqual(result.questions.find(q=>q.id==='ownership').ref.ids,['B'])
 assert.equal(ctx.requirements[0].name,'Python')
 assert.match(result.ask[1],/PostgreSQL/)
})
test('Práctica bilingüe y ejercicios por especialidad incluso sin matriz',()=>{
 const exercises=new Set()
 for(const track of ['ai_systems','backend_fullstack','graphics_gpu',null]){
   const {questions}=prepare({...app,track},{requirements:[],excerpt:''})
   assert.match(questions[0].es,/Software Engineer en Demo/)
   assert.ok(questions.every(q=>q.es&&q.en&&q.guide))
   exercises.add(questions.find(q=>q.id==='code').es)
 }
 assert.equal(exercises.size,4)
})
test('La etapa final inicia con preguntas STAR',()=>{
 const {questions}=prepare({...app,events:[{stage:'final'}]},ctx)
 assert.equal(questions[0].section,'Conductual')
 assert.equal(new Set(questions.map(q=>q.id)).size,questions.length)
})
