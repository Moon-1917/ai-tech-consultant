import {createRoot} from 'react-dom/client'
import {useEffect,useState} from 'react'
import {Activity,ArrowUpRight,BookOpen,ChevronRight,FileStack,Inbox as Mail,Layers3,LayoutDashboard,ListChecks,PanelLeft} from 'lucide-react'
import Knowledge from './Knowledge'
import Inbox from './Inbox'
import Meetings from './Meetings'
import {Badge,Problem,useLoad} from './common'
import './style.css'

const pages=[
  {name:'Overview',icon:LayoutDashboard,desc:'Your consulting workspace at a glance.'},
  {name:'Knowledge',icon:BookOpen,desc:'Find product guidance and review the evidence behind each answer.'},
  {name:'Inbox',icon:Mail,desc:'Prepare support replies and review what the agent has learned.'},
  {name:'Meetings',icon:FileStack,desc:'Turn conversations into a reviewed scope, estimate and proposal.'},
  {name:'Evaluations',icon:ListChecks,desc:'Inspect case coverage and the latest recorded model comparison.'},
]
function route(){const p=decodeURIComponent(location.hash.slice(1));return pages.some(x=>x.name===p)?p:'Overview'}
type Settings={configured:boolean,provider:string,model:string,vision:boolean}
function App(){
  const [page,set]=useState(route),[open,menu]=useState(false)
  const settings=useLoad<Settings>('settings')
  useEffect(()=>{const handler=()=>{set(route());menu(false);window.scrollTo(0,0)};window.addEventListener('hashchange',handler);return()=>window.removeEventListener('hashchange',handler)},[])
  const current=pages.find(x=>x.name===page)!
  return <div className="shell"><aside className={open?'open':''}><a href="#Overview" className="brand"><span><Layers3 strokeWidth={2.6}/></span>BusinessLabs</a>
    <div className="workspace-name">CONSULTANT WORKSPACE</div><nav aria-label="Primary navigation">{pages.map(p=><a href={'#'+p.name} className={page===p.name?'active':''} aria-current={page===p.name?'page':undefined} key={p.name}><p.icon size={19}/>{p.name}</a>)}</nav>
    <div className="local"><span className="avatar">BL</span><div><b>Local workspace</b><small>Single operator</small></div></div></aside><main>
    <header><button className="menu" aria-label="Toggle navigation" onClick={()=>menu(!open)}><PanelLeft size={19}/></button><span>Consultant desk</span><ChevronRight size={14}/><b>{page}</b></header>
    <div className="content"><h1>{page==='Overview'?'Consultant desk':page}</h1><p className="lede">{current.desc}</p>
    <Problem text={settings.error}/>{page==='Overview'?<Overview settings={settings.value}/>:page==='Knowledge'?<Knowledge/>:page==='Inbox'?<Inbox/>:page==='Meetings'?<Meetings/>:<Evaluations settings={settings.value}/>}</div></main></div>
}
function Overview({settings}:{settings?:Settings}){
  const kb=useLoad<{articles:number}>('knowledge/ingestion/status'), inbox=useLoad<unknown[]>('inbox/emails'),meet=useLoad<unknown[]>('meetings/meetings')
  const cards=[
    {page:'Knowledge',title:'Knowledge Brain',icon:BookOpen,value:kb.value?.articles,unit:'indexed articles',text:'Search product documentation and publish expert answers.',action:'Open knowledge'},
    {page:'Inbox',title:'Inbox Agent',icon:Mail,value:inbox.value?.length,unit:'emails',text:'Review evidence, edit drafts and approve a simulated send.',action:'Open inbox'},
    {page:'Meetings',title:'Meeting to Scope',icon:FileStack,value:meet.value?.length,unit:'meetings',text:'Review requirements, estimates and changes across meetings.',action:'Open meetings'}
  ]
  return <><div className="cards">{cards.map(c=><a className="card" key={c.page} href={'#'+c.page}><div className="section-icon"><c.icon/></div><h2>{c.title}</h2><p>{c.text}</p><div className="count"><strong>{c.value??'—'}</strong><small>{c.unit}</small></div><div className="card-link">{c.action}<ArrowUpRight size={15}/></div></a>)}</div><Problem text={kb.error||inbox.error||meet.error}/>
    <section className="panel connection"><div className="panel-title"><h2><Activity size={20}/> Model connection</h2><Badge>{settings?(settings.configured?'Key configured':'Key required'):'Loading'}</Badge></div>
    <p>{settings?.configured?'Model requests use the server credential.':'Configure the selected provider on the server to enable live answers, drafting and scoping.'}</p>
    {settings&&<div className="connection-grid"><div><small>Knowledge model</small><code>{settings.model}</code></div><div><small>Screenshot interpretation</small><b>{settings.vision?'Enabled':'Queued'}</b></div></div>}</section></>
}
function Evaluations({settings}:{settings?:Settings}){
  const {value,error}=useLoad<{datasets:{task:string,count:number}[],report:{status:string,reason?:string,counts?:Record<string,number>}|null}>('evaluations')
  return <section className="panel"><div className="panel-title"><h2>Live model evaluation</h2><Badge>{value?.report?.status||(settings?.configured?'Awaiting run':'BLOCKED')}</Badge></div>
    <p>{value?.report?.reason||(!settings?.configured?'Credentials for the selected provider are required to run a live comparison.':'Run the evaluation command described in EVALS.md to record results.')}</p><Problem text={error}/>
    <div className="metrics">{value?.datasets.map(d=><div key={d.task}><strong>{d.count}</strong><small>{d.task.split('-').slice(1).join(' ')} cases</small></div>)}</div>
    {value?.report?.counts&&<div>{Object.entries(value.report.counts).map(([k,v])=><p key={k}>{k} · {v}</p>)}</div>}</section>
}
createRoot(document.getElementById('root')!).render(<App/>)


