'use client'
import {useEffect,useState} from 'react'
import {Layers3,ArrowLeft,Moon,Sun} from 'lucide-react'
import Daily from './Daily'
import Tracking from './Tracking'
import Skills from './Skills'
import {Requirements} from './Requirements'
import type {GapJob} from './gaps'

const tracks={ai_systems:'Sistemas de IA',backend_fullstack:'Backend y full-stack',graphics_gpu:'Gráficos y GPU'}
type DemoJob=GapJob&{description:string}

async function request(path:string,method='GET',data?:unknown){
 const res=await fetch('/api'+path,{method,cache:'no-store',headers:{'Content-Type':'application/json','X-Demo':'1'},body:JSON.stringify(data)})
 if(!res.ok) throw Error('No se pudo completar la operación. Actualiza la vista e inténtalo de nuevo.')
 return res.json()
}

export default function Page(){
 const [jobs,load]=useState<DemoJob[]|null>(null)
 const [screen,go]=useState('Hoy')
 const [selected,select]=useState<number>()
 const [job,detail]=useState<number>()
 const [error,fail]=useState('')
 const [dark,theme]=useState(false)
 useEffect(()=>{
   theme(document.documentElement.dataset.theme==='dark')
   request('/jobs').then(load).catch(e=>fail(e.message))
 },[])
 const current=jobs?.find(j=>j.id===job)
 function openJob(id:number){detail(id);window.scrollTo(0,0)}
 function openCase(id?:number){select(id);detail(undefined);go('Seguimiento');window.scrollTo(0,0)}
 return <>
 <header><div className="shell flex items-center gap-6">
  <div className="brand"><Layers3 size={26}/>Search Chamba</div>
  <nav>{['Hoy','Seguimiento','Brechas'].map(s=><button key={s} aria-current={s===screen?'page':undefined} onClick={()=>{go(s);select(undefined);detail(undefined)}}>{s}</button>)}</nav>
  <div className="ml-auto flex items-center gap-3"><a href="/docs">API</a>
   <button aria-label="Cambiar tema" onClick={()=>{document.documentElement.dataset.theme=dark?'light':'dark';theme(!dark)}}>{dark?<Sun/>:<Moon/>}</button>
  </div>
 </div></header>
 <main className="shell">
  <aside className="demo-note"><b>DEMO LOCAL</b> Datos ficticios · Usa solo ejemplos. Los cambios se borran al reiniciar el servidor.</aside>
  {error&&<p role="alert">{error}</p>}
  {!jobs?<p>{error?'':'Cargando demo…'}</p>:current?<section className="demo-job">
    <button onClick={()=>detail(undefined)}><ArrowLeft size={16}/> Volver a {screen}</button>
    <h1>{current.title}</h1><strong>{current.company} · Afinidad {current.match_score}/100</strong>
    <p>{current.description}</p><Requirements a={current.analysis}/>
   </section>:screen==='Hoy'?<Daily jobs={jobs} request={request} openJob={openJob} openCase={openCase}/>:
   screen==='Seguimiento'?<Tracking request={request} tracks={tracks} initial={selected}/>:<Skills jobs={jobs} tracks={tracks} openJob={openJob}/>}
 </main></>
}

