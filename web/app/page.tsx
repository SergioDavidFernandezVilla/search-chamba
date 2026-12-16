'use client'
import {Requirements,decisions,type Assessment} from './Requirements'
import {Positioning} from './Positioning'
import {StrategyReport} from './Strategy'
import type {Strategy} from './agenda'
import {Projects} from './Projects'
import {FinalReview} from './FinalReview'
import {FormAnswers,type Saved} from './FormAnswers'
import {CVReport,type Report} from './CVReport'
import Skills from './Skills'
import {Review,Privacy} from './LocalReview'
import {Discards,Status,availability} from './Discards'
import Daily from './Daily'
import Network from './Network'
import {Channel} from './Channel'
import Tracking from './Tracking'
import {useState,useEffect,useRef} from 'react'
import {ChartNoAxesColumn,Users,CalendarDays,Inbox,Building2,Sun,Moon,RefreshCw,History,ArrowUpRight,ArrowLeft,MapPin,Clock3,TriangleAlert,Globe2,Download,Check,PenLine,FileText,Info,X,Plus,ChevronDown,Search,Layers3} from 'lucide-react'

const api=process.env.NEXT_PUBLIC_API_URL||'http://127.0.0.1:8000'
const states:Record<string,string>={ready_for_review:'Listas para revisar',scored:'Evaluadas',new:'Nuevas',submitted:'Enviadas',skipped:'Omitidas',rejected_filter:'Descartadas',all:'Todos los estados'}
const boards=['greenhouse','lever','ashby','workable','smartrecruiters']
const geo:Record<string,string>={confirmed:'Confirmada',likely:'Probable',uncertain:'Incierta',incompatible:'Incompatible'}
const bands:Record<string,string>={priority:'Afinidad 85–100',recommended:'Afinidad 75–84',review_manual:'60–74 Revisión manual',stretch:'Aspiracional',low:'Baja'}
const tracks:Record<string,string>={ai_systems:'Sistemas de IA',backend_fullstack:'Backend y full-stack',graphics_gpu:'Gráficos y GPU'}
type Job={id:number;availability:string;checked_at?:string;company:string;ats:string;title:string;location:string;first_seen_at:string;published_at:string;match_score:number|null;remote_eligible:string|null;status:string;analysis:Assessment&{narrative_mode?:string;strategy?:Strategy;cv_report?:Report;track?:string;suggested_track?:string;band?:string;geo_evidence?:string;core_stack_match?:number;domain_and_systems_match?:number;seniority_and_scope_fit?:number;nice_to_have_and_bonus?:number;summary:string;red_flags?:string[];missing_keywords?:string[]}}
type Detail=Job&{cause?:string;closed_at?:string;last_seen?:string;revision:string;url:string;description:string;notes:string;answers:Saved[];answers_revision:string;pdf:boolean;can_open:boolean}
type Board={name:string;ats:string;board_token:string;active:boolean}
type Activity={running:boolean;browser:number|null;logs:string[];error:string|null}
async function request(path:string,method='GET',data?:unknown){
 const res=await fetch(api+path,{method,headers:method==='GET'?{}:{'X-Chamba':'1','Content-Type':'application/json'},body:JSON.stringify(data)})
 if(!res.ok){const d=(await res.json()).detail;throw Error(typeof d==='string'?d:'Revisa los datos e inténtalo de nuevo.')}
 return res.json()
}
function age(j:Job){
 const hours=Math.max(0,Math.floor((Date.now()-Date.parse(j.published_at||j.first_seen_at))/3600000))
 return (j.published_at?'Hace ':'Detectada hace ')+(hours<1?'menos de 1 h':hours<24?hours+' h':Math.floor(hours/24)+' d')
}
function Brand({name}:{name:string}){
 const n=name.toLowerCase()
 return <span aria-hidden className={'monogram '+n.replace(/[^a-z]/g,'')}>{n==='elevenlabs'?<i/>:name[0]}</span>
}
function Select({label,value,change,items}:{label:string;value:string;change:(s:string)=>void;items:Record<string,string>}){
 return <label className="select"><select aria-label={label} value={value} onChange={e=>change(e.target.value)}>{Object.entries(items).map(([v,t])=><option key={v} value={v}>{t}</option>)}</select><ChevronDown size={15}/></label>
}
const atsOptions=Object.fromEntries([...boards,'wwr','himalayas','getonbrd'].map(b=>[b,b[0].toUpperCase()+b.slice(1)]))
export default function Page(){
 const [jobs,setJobs]=useState<Job[]|null>(null),[companies,setCompanies]=useState<Board[]>([])
 const [screen,go]=useState('today'),[dark,theme]=useState(false),[error,fail]=useState(''),[message,tell]=useState('')
 const [activity,update]=useState<Activity>({running:false,browser:null,logs:[],error:null})
 const [logs,show]=useState(false),[state,filter]=useState('auto'),[ats,portal]=useState(''),[min,minimum]=useState(''),[query,search]=useState('')
 const [person,setPerson]=useState<number>()
 const [caseId,setCase]=useState<number>()
 const [current,choose]=useState<number>(),[detail,display]=useState<Detail>(),[tab,open]=useState('Análisis'),[mobile,expand]=useState(false)
 const drafts=useRef<Record<number,string>>({}), last=useRef<number|undefined>(undefined)
 const [dismiss,hide]=useState<string|null>(null)
 const [notes,note]=useState(''),[busy,lock]=useState(false)
 const [decision,decide]=useState('')
 const [region,setRegion]=useState(''),[tier,setTier]=useState('')
 const previous=useRef(false),wasOpen=useRef(false)
 function problem(e:unknown){fail(e instanceof Error&&!(e instanceof TypeError)?e.message:'No se pudo conectar. Comprueba la API local y vuelve a intentar.')}
 async function refresh(){setJobs(await request('/jobs')); setCompanies(await request('/companies'))}
 useEffect(()=>{
  theme(document.documentElement.dataset.theme==='dark')
  refresh().catch(problem)
  const timer=setInterval(async()=>{try{
    const a:Activity=await request('/activity');update(a)
    if(previous.current&&!a.running){await refresh();tell('Ciclo terminado. Consulta el registro.')}
    if(wasOpen.current&&!a.browser)await refresh()
    wasOpen.current=!!a.browser
    previous.current=a.running
  }catch(e){problem(e)}},2000)
  return ()=>clearInterval(timer)
 },[])
 useEffect(()=>{if(message){const t=setTimeout(()=>tell(''),4000);return()=>clearTimeout(t)}},[message])
 useEffect(()=>{
  if(screen!=='today')return
  let live=true
  async function renew(){
    if(document.hidden)return
    try{
      const next=await request('/jobs')
      if(live)setJobs(next)
    }catch(e){if(live)problem(e)}
  }
  renew()
  const timer=setInterval(renew,300000)
  document.addEventListener('visibilitychange',renew)
  return()=>{live=false;clearInterval(timer);document.removeEventListener('visibilitychange',renew)}
 },[screen])
 const auto=jobs?.some(j=>j.status==='ready_for_review')?'ready_for_review':jobs?.some(j=>j.status==='scored')?'scored':'new'
 const active=state==='auto'?auto:state
 const fresh=(j:Job)=>{const hours=(Date.now()-Date.parse(j.published_at))/3600000;return hours>=0&&hours<72}
 const rows=(jobs||[]).filter(j=>(!decision||decision===j.analysis.decision)&&(!region||j.remote_eligible===region)&&(!tier||j.analysis.band===tier)&&(active==='all'||j.status===active)&&(!ats||ats===j.ats)&&(!min||Number(min)===0||(j.match_score!==null&&j.match_score>=Number(min)))&&(j.title+' '+j.company).toLowerCase().includes(query.toLowerCase())).sort((a,b)=>(b.analysis.priority??-1)-(a.analysis.priority??-1)||Number(fresh(b))-Number(fresh(a))||(b.match_score??-1)-(a.match_score??-1))
 const selected=rows.find(j=>j.id===current)||rows[0]
 const id=screen==='jobs'?selected?.id:undefined
 useEffect(()=>{
  let valid=true
  if(last.current!==id){display(undefined);open('Análisis');last.current=id}
  if(id) request('/jobs/'+id).then(d=>{if(valid){display(d);note(drafts.current[d.id]??d.notes??'')}}).catch(problem)
  return()=>{valid=false}
 },[id,jobs])
 async function action(fn:()=>Promise<void>){lock(true);fail('');try{await fn()}catch(e){problem(e)}finally{lock(false)}}
 function save(status:string){action(async()=>{
  await request('/jobs/'+id,'PUT',{status,notes});expand(false);await refresh()
  tell(d?.status==='submitted'?'Notas guardadas':status==='submitted'?'Envío registrado localmente':'Vacante omitida')
 })}
 function openJob(value:number){
     filter('all');decide('');setRegion('');setTier('');portal('');minimum('');search('')
     choose(value);expand(true);open('Análisis');go('jobs')
     requestAnimationFrame(()=>{document.querySelector('.job[aria-pressed=true]')?.scrollIntoView({block:'nearest'});window.scrollTo(0,0)})
      }
 const occupied=busy||activity.running||!!activity.browser
 const d=detail?.id===id?detail:undefined
 const toggle=()=>{const next=dark?'light':'dark';document.documentElement.dataset.theme=next;localStorage.theme=next;theme(!dark)}
 return <>
 <header><div className="shell flex items-center gap-6">
 <div className="brand"><Layers3 size={26} strokeWidth={2.6}/>Chamba</div>
 <nav>{[['today','Hoy'],['jobs','Vacantes'],['tracking','Seguimiento'],['network','Red'],['skills','Brechas'],['companies','Empresas']].map(([key,name])=><button key={key} aria-current={screen===key?'page':undefined} onClick={()=>{go(key);setPerson(undefined);setCase(undefined);expand(false)}}>{key==='today'?<CalendarDays/>:key==='jobs'?<Inbox/>:key==='tracking'?<History/>:key==='network'?<Users/>:key==='skills'?<ChartNoAxesColumn/>:<Building2/>}{name}</button>)}</nav>
 <div className="ml-auto flex items-center gap-2">
 <button className="icon" aria-label="Registro de actividad" title="Registro de actividad" onClick={()=>show(!logs)}><History/></button>
 <button className="icon" aria-label={dark?'Modo claro':'Modo oscuro'} onClick={toggle}>{dark?<Sun/>:<Moon/>}</button>
 <button className="primary" disabled={occupied} onClick={()=>action(async()=>{update(await request('/sync','POST'));previous.current=true;show(true)})}><RefreshCw className={activity.running?'animate-spin':''}/>{activity.running?'Sincronizando':'Sincronizar'}</button>
 </div></div></header>
 <main className="shell">
 <Privacy request={request}/>
 {logs&&<section className="log"><button className="icon float-right" aria-label="Cerrar registro" onClick={()=>show(false)}><X/></button><h3 aria-live="polite">{activity.running?'Sincronizando vacantes':'Registro de actividad'}</h3><div>{activity.logs.length?[...activity.logs].reverse().map((l,i)=><p key={i}>{l}</p>):'Sin actividad en esta sesión.'}</div></section>}
 {(error||(activity.error&&activity.error!==dismiss))&&<div role="alert" className="warn">{error||activity.error}<button onClick={()=>{fail('');hide(activity.error);if(!jobs)action(refresh)}}>{jobs?'Cerrar':'Reintentar'}</button></div>}
 {message&&<div role="status" className="toast">{message}</div>}
 {activity.browser&&<p className="notice">Chromium abierto. Revisa el formulario y cierra la pestaña al terminar.</p>}
 {screen==='network'?<Network request={request} jobs={jobs} initial={person}/>:screen==='discards'?<Discards jobs={jobs} request={request} refresh={refresh} tell={tell} busy={occupied}/>:screen==='today'?<Daily jobs={jobs} request={request}
   openContact={value=>{setPerson(value);go('network')}}
   openCase={value=>{setCase(value);go('tracking')}}
   openJob={openJob}/>:screen==='skills'?<Skills jobs={jobs} tracks={tracks} openJob={openJob}/>:screen==='tracking'?<Tracking request={request} tracks={tracks} initial={caseId}/>:screen==='companies'?<>
 <h1>Empresas</h1><p>{companies.filter(b=>b.active).length} portales activos de {companies.length}</p>
 <form className="flex gap-3 flex-wrap my-6" onSubmit={e=>{e.preventDefault();const f=e.currentTarget;const data=Object.fromEntries(new FormData(f));action(async()=>{setCompanies(await request('/companies','PUT',{...data,active:true}));f.reset();tell('Portal guardado')})}}>
 <input name="name" aria-label="Empresa" placeholder="Empresa" required/><select aria-label="Plataforma" name="ats">{boards.map(b=><option key={b}>{b}</option>)}</select><input required name="board_token" aria-label="Identificador del portal" placeholder="Identificador del portal" pattern="[a-zA-Z0-9_\-]+"/><button className="primary" disabled={busy||activity.running}><Plus/>Agregar</button></form>
 <section>{companies.map(b=><div key={b.ats+b.board_token} className="company"><Brand name={b.name}/><strong>{b.name}</strong><span>{atsOptions[b.ats]} · {b.board_token}</span><button role="switch" aria-label={b.name} aria-checked={b.active} disabled={busy||activity.running} onClick={()=>action(async()=>setCompanies(await request('/companies','PUT',{...b,active:!b.active})))}>{b.active?'Activa':'Inactiva'}<i/></button></div>)}</section></>:
 <div className={mobile?'expanded':''}>
 <div className="overview">
 <div className="flex items-center gap-3 mb-5"><h1>Cola de vacantes</h1><span className="total">{rows.length}</span><button className="audit-open" onClick={()=>go('discards')}>Auditar descartes</button></div>
 <div className="filters">
 <label className="search"><Search/><input aria-label="Buscar vacantes" placeholder="Buscar puesto o empresa" value={query} onChange={e=>search(e.target.value)}/></label>
 <Select label="Estado" value={active} change={filter} items={states}/>
 <Select label="ATS" value={ats} change={portal} items={{'':'Todos los ATS',...atsOptions}}/>
 <Select label="Desde México" value={region} change={setRegion} items={{'':'Desde México',...geo}}/>
 <Select label="Banda" value={tier} change={v=>{setTier(v);if(v==='review_manual'){filter('scored');minimum('')}}} items={{'':'Todas las bandas',...bands}}/>
 <Select label="Decisión" value={decision} change={v=>{decide(v);if(v)filter('all')}} items={{'':'Toda decisión',...decisions}}/>
 <label className="scoreInput">Puntaje mín.<input aria-label="Puntaje mínimo" type="number" min="0" max="100" placeholder="0" value={min} onChange={e=>minimum(e.target.value)}/></label>
 </div>
 {jobs&&state==='auto'&&auto!=='ready_for_review'&&<div className="notice"><Info/>No hay vacantes listas para revisar. Mostrando {auto==='scored'?'las evaluadas':'las nuevas'}.</div>}
 </div>
 {!jobs?<section className="empty">Cargando vacantes…</section>:!id?<section className="empty"><Inbox size={32}/><h3>No hay coincidencias</h3><button onClick={()=>{filter('all');decide('');setRegion('');setTier('');portal('');minimum('');search('')}}>Ver todas las vacantes</button></section>:
 <div className="workspace">
 <section className="queue">{rows.map(j=><button key={j.id} className="job" aria-pressed={j.id===id} onClick={()=>{choose(j.id);expand(true);requestAnimationFrame(()=>{if(innerWidth<=920){window.scrollTo(0,0);document.querySelector<HTMLButtonElement>(".back")?.focus()}})}}>
 <Brand name={j.company}/><span className="min-w-0"><span className="corp">{j.company}</span><strong>{j.title}</strong>{j.availability!=='active'&&!['submitted','skipped'].includes(j.status)&&<small>{availability[j.availability]}</small>}<small>{atsOptions[j.ats]} · {age(j)} {fresh(j)&&<b className="fresh">Fresh &lt;72h</b>}</small>{j.remote_eligible!==null&&<small className={j.remote_eligible==='confirmed'?'eligible':'restricted'}><Globe2 size={13}/>{geo[j.remote_eligible]+' · México'}</small>}{j.analysis.cv_report?.errors.length?<small className="flags">Revisar CV</small>:j.analysis.decision&&<small>{j.analysis.priority!=null?'Prioridad '+j.analysis.priority:decisions[j.analysis.decision]}</small>}</span>
 <span className="rating">{j.match_score??'—'}{j.match_score!==null&&<i><b style={{width:j.match_score+'%'}}/></i>}</span></button>)}</section>
 <section className="detail">
 <button className="back" onClick={()=>{expand(false);requestAnimationFrame(()=>document.querySelector<HTMLButtonElement>(".job[aria-pressed=true]")?.focus())}}><ArrowLeft/>Volver a la cola</button>
 {!d?<p>Cargando detalle…</p>:<>
 <div className="flex items-center gap-3"><Brand name={d.company}/><strong>{d.company}</strong><span className="muted">· {atsOptions[d.ats]}</span>{/^https:\/\//.test(d.url)&&<a className="ml-auto" href={d.url} target="_blank" rel="noreferrer">Ver oferta <ArrowUpRight/></a>}</div>
 <h2>{d.title}</h2><div className="metadata"><span><MapPin/>{d.location||'Sin ubicación'}</span><span><Clock3/>{age(d)}</span></div>
 <div className="tabs">{['Análisis','Descripción','CV y respuestas','Proyectos','Notas',...(d.status==='ready_for_review'?['Revisión final']:[])].map(t=><button key={t} aria-pressed={tab===t} onClick={()=>open(t)}>{t}</button>)}</div>
 <div className="reading" key={tab}>
  {tab==='Proyectos'?<Projects key={d.id} id={d.id} request={request} tracks={tracks} changed={()=>refresh().catch(problem)}/>:tab==='Revisión final'&&d.status==='ready_for_review'?<FinalReview key={d.id+'-'+d.answers_revision} id={d.id} request={request} disabled={occupied} canOpen={d.can_open} edit={open}
  launch={revision=>action(async()=>{hide(null);update(await request('/jobs/'+id+'/autofill','POST',{revision,confirmed:true}));wasOpen.current=true})}/>:tab==='Análisis'?<>
 {!['submitted','skipped'].includes(d.status)&&<Status job={d} busy={occupied} run={op=>action(async()=>{
   const result=await request('/jobs/'+d.id+'/revalidate','POST',{action:op})
   await refresh();tell('Vigencia · '+availability[result.state])
 })}/>}
 <div className="metrics"><div><small>Afinidad técnica</small><strong>{d.match_score??'—'}<small> / 100</small></strong></div>
 <div><small>Trabajo remoto desde México</small><span className={d.remote_eligible==='confirmed'?'yes':'no'}><Globe2/>{d.remote_eligible===null?'Sin evaluar':geo[d.remote_eligible]}</span></div></div>
 {d.analysis.band&&<><h3>{bands[d.analysis.band]} · {tracks[d.analysis.track||'']}</h3>
 <p>Stack {d.analysis.core_stack_match}/40 · Sistemas {d.analysis.domain_and_systems_match}/25 · Alcance {d.analysis.seniority_and_scope_fit}/20 · Extras {d.analysis.nice_to_have_and_bonus}/15</p>
 <h3>Ubicación y restricciones</h3><p>{d.analysis.geo_evidence||'Sin evidencia geográfica explícita'}</p></>}
 {d.analysis.track&&<Positioning key={d.id+'-'+d.revision} track={d.analysis.track} tracks={tracks}
   suggested={d.analysis.suggested_track} position={d.analysis.cv_report?.positioning} busy={occupied}
   ready={d.status==='ready_for_review'} editable={['scored','ready_for_review'].includes(d.status)&&!!d.analysis.requirements?.length}
   mode={d.analysis.narrative_mode} save={(track,mode)=>action(async()=>{
    await request('/jobs/'+d.id+'/positioning','PUT',{track,mode,revision:d.revision})
    filter('scored');choose(d.id);await refresh()
    tell('Enfoque guardado para el próximo ciclo.')
   })}/>}
 <StrategyReport value={d.analysis.strategy} base={d.analysis.priority}/>
 <Channel key={d.id} id={d.id} request={request} saved={()=>refresh().catch(problem)}/>
 <Requirements a={d.analysis}/>
 <Review key={d.revision} job={d} request={request} busy={occupied} save={values=>action(async()=>{
   await request('/jobs/'+d.id+'/review','POST',values)
   decide('');await refresh();tell('Decisión guardada. El próximo ciclo procesará las vacantes aptas.')
 })}/>
 {!!d.analysis.cv_report?.errors.length&&<CVReport report={d.analysis.cv_report}/> }
 {['scored','ready_for_review'].includes(d.status)&&<button disabled={occupied} onClick={()=>{
   if(window.confirm('¿Volver a evaluar en el próximo ciclo? Se retirará el análisis actual y el CV dejará de estar disponible hasta que se genere otro.'))
     action(async()=>{await request('/jobs/'+d.id+'/reevaluate','POST');expand(false);await refresh();tell('Pendiente de reevaluación en el próximo ciclo.')})
 }}>Reevaluar en el próximo ciclo</button>}
 <h3>Motivo del puntaje</h3><p>{d.analysis.summary||'Esta vacante aún no se ha evaluado.'}</p>
 {!!d.analysis.red_flags?.length&&<><h3 className="flags"><TriangleAlert/>Alertas</h3><ul>{d.analysis.red_flags.map((r,i)=><li key={i}>{r}</li>)}</ul></>}
 {!!d.analysis.missing_keywords?.length&&<><h3>Competencias faltantes</h3><p>{d.analysis.missing_keywords.join(' · ')}</p></>}
 </>:tab==='Descripción'?<p className="whitespace-pre-line">{d.description||'Consulta el anuncio original.'}</p>:tab==='Notas'?<label>Notas personales<textarea maxLength={5000} value={notes} onChange={e=>{drafts.current[d.id]=e.target.value;note(e.target.value)}} placeholder="Se guardan al omitir o marcar como enviada."/></label>:
 <>{d.analysis.cv_report?<CVReport report={d.analysis.cv_report}/>:d.pdf&&<p>CV anterior sin informe de validación.</p>}
 {d.pdf?<><a href={api+'/jobs/'+id+'/pdf'} download onClick={e=>{e.preventDefault();action(async()=>{
  const res=await fetch(api+'/jobs/'+id+'/pdf')
  if(!res.ok)throw Error('No se pudo descargar el CV.')
  const link=document.createElement('a')
  link.href=URL.createObjectURL(await res.blob());link.download='CV-'+id+'.pdf';link.click()
  setTimeout(()=>URL.revokeObjectURL(link.href),30000)
 })}}><Download/>Descargar CV</a><iframe title="CV adaptado" src={api+'/jobs/'+id+'/pdf'}/><FormAnswers key={d.id} id={d.id} revision={d.answers_revision} answers={d.answers} disabled={occupied} editable={d.status==="ready_for_review"&&!["closed","expired"].includes(d.availability)} request={request} saved={data=>display(old=>old?.id===d.id?{...old,...data}:old)}/></>:!d.analysis.cv_report&&<p>El CV se prepara cuando la vacante supera las comprobaciones de elegibilidad y afinidad.</p>}</>}
 </div>
 <button className="blockCompany" disabled={occupied||d.analysis.summary==='custom_blocked'} onClick={()=>{if(window.confirm('¿Bloquear '+d.company+' y descartar sus vacantes pendientes? Se conservarán los envíos anteriores.'))action(async()=>{await request('/jobs/'+id+'/block','POST');await refresh();expand(false);tell('Empresa bloqueada')})}}>Bloquear empresa</button>
 <footer>{d.status==='submitted'&&<button className="primary" onClick={()=>{setCase(d.id);go('tracking')}}>Seguimiento</button>}{d.status!=='submitted'&&<button disabled={busy||d.status==='skipped'} onClick={()=>save('skipped')}><X/>Omitir</button>}<button title="Solo registra el estado local" disabled={busy} onClick={()=>{if(d.status==='submitted'||window.confirm('¿Ya enviaste la candidatura en el portal? Esto solo registra el envío localmente.'))save('submitted')}}><Check/>{d.status==='submitted'?'Guardar notas':'Marcar como enviada'}</button>
 {d.status==='ready_for_review'&&tab!=='Revisión final'&&<button className="primary" disabled={occupied} onClick={()=>open('Revisión final')}><PenLine/>Revisión final</button>}</footer>
 </>}</section></div>}
 </div>}
 </main></>
}


















