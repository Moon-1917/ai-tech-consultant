import React,{useEffect,useState} from 'react'
import {AlertCircle,ExternalLink,RefreshCw} from 'lucide-react'

export type Source = {url:string,title:string,images?:string[]}
export async function api<T>(path:string, body?:unknown):Promise<T>{
  const response=await fetch('/api/'+path,body===undefined ? {} : {method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify(body)})
  const data=await response.json()
  if(!response.ok){
    const message=data.detail || data.error || data.reason || data.message || response.statusText
    throw new Error(typeof message==='string'?message:JSON.stringify(message))
  }
  return data as T
}
export function useLoad<T>(path:string,version=0){
  const [value,setValue]=useState<T>()
  const [error,setError]=useState('')
  useEffect(()=>{
    let active=true
    setValue(undefined);setError('')
    api<T>(path).then(v=>{if(active)setValue(v)}).catch(e=>{if(active)setError(e.message)})
    return ()=>{active=false}
  },[path,version])
  return {value,error}
}
export function useAction(){
  const [busy,setBusy]=useState(false),[error,setError]=useState('')
  async function perform(fn:()=>Promise<void>){
    setBusy(true);setError('')
    try{await fn()}catch(err){setError(err instanceof Error?err.message:String(err))}finally{setBusy(false)}
  }
  return {busy,error,perform}
}
export function Problem({text}:{text?:string}){
  return text?<p className="problem" role="alert"><AlertCircle size={16}/>{text}</p>:null
}
export function Sources({items}:{items:Source[]}){
  return <ul className="sources">{items.map(s=><li key={s.url}>{/^https?:\/\//i.test(s.url)?<a href={s.url} target="_blank" rel="noreferrer">{s.title} <ExternalLink size={13}/></a>:s.title}
  {s.images?.filter(x=>typeof x==='string'&&/^https?:\/\//i.test(x)).map((x,i)=><a key={x} href={x} target="_blank" rel="noreferrer"> Screenshot {i+1}</a>)}</li>)}</ul>
}
export const label=(s:string)=>s.replaceAll('_',' ').replace(/^[a-z]/,c=>c.toUpperCase())
export function Badge({children}:{children:React.ReactNode}){return <span className="badge">{children}</span>}
export function Refresh({onClick}:{onClick:()=>void}){return <button type="button" className="quiet" onClick={onClick}><RefreshCw size={15}/>Refresh</button>}
export function Fields({value}:{value:unknown}):React.ReactElement{
  if(value===null || value===undefined || value==='')return <span className="muted">—</span>
  if(Array.isArray(value))return value.length?<ul className="structured">{value.map((v,i)=><li key={i}><Fields value={v}/></li>)}</ul>:<span className="muted">None recorded</span>
  if(typeof value==='object')return <dl className="structured">{Object.entries(value).map(([k,v])=><React.Fragment key={k}><dt>{label(k)}</dt><dd><Fields value={v}/></dd></React.Fragment>)}</dl>
  return <span>{String(value)}</span>
}
export function FieldEditor({value,change}:{value:unknown,change:(v:unknown)=>void}):React.ReactElement{
  if(Array.isArray(value))return <div>{value.map((v,i)=><div key={i} className="edit-item"><FieldEditor value={v} change={x=>change(value.map((old,j)=>j===i?x:old))}/></div>)}</div>
  if(value && typeof value==='object')return <div>{Object.entries(value).map(([k,v])=><div key={k}><strong>{label(k)}</strong><FieldEditor value={v} change={x=>change({...value,[k]:x})}/></div>)}</div>
  if(typeof value==='number')return <input aria-label="Numeric value" type="number" value={value} onChange={e=>change(Number(e.target.value))}/>
  if(typeof value==='string')return <textarea aria-label="Field content" rows={2} value={value} onChange={e=>change(e.target.value)}/>
  return <Fields value={value}/>
}

