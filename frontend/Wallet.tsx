import {secureFetch} from "./access"
import React,{useState,useEffect} from 'react'

const rupee=(v:number)=>"₹"+v/100
export default function Wallet({api}:{api:string}){
 const [w,set]=useState<any>(), [busy,B]=useState(false), [error,E]=useState("")
 const [mode,M]=useState("local")
 const url=api+"/api/wallet"
 async function refresh(){
  const r=await secureFetch(url)
  if(!r.ok)throw Error("Wallet service unavailable")
  set(await r.json())
 }
 useEffect(()=>{
  const poll=()=>refresh().catch(()=>E("Wallet offline. Check the backend."))
  poll();const id=setInterval(poll,2500);return()=>clearInterval(id)
 },[])
 async function send(action:string,data:any={}){
  B(true);E("")
  try{
   const r=await secureFetch(url+"/"+action,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(data)})
   const result=await r.json()
   if(!r.ok)throw Error(String(result.detail))
   if(result?.order_id){
    if(!(window as any).Razorpay)await new Promise<void>((ok,fail)=>{
     const s=document.createElement("script");s.src="https://checkout.razorpay.com/v1/checkout.js"
     s.onload=()=>ok();s.onerror=()=>fail(Error("Razorpay checkout unavailable"));document.head.appendChild(s)})
    new (window as any).Razorpay({...result,recurring:"1",name:w.store,
     description:"Test mandate only",handler:()=>send("confirm")}).open()
   }
   await refresh()
  }catch(e:any){E(e.message)}finally{B(false)}
 }
 const run=w?.runs[0]
 const active=run?.day===w?.today && !!run
 return <section className="my-5 border rounded-2xl p-5">
 <div className="flex justify-between items-center gap-3 flex-wrap">
 <div><small>AGENT WALLET · TEST ONLY</small><h2>Daily milk delivery</h2></div>
 <b>{w?.enabled?"Active · "+(w.mode==="local"?"Local simulation":"Razorpay Test"):"Off"}</b>
 </div>
 <p>1 × Amul Full Cream Milk · 1 L · Indiranagar · {w?.store}</p>
 <p>₹70/L milk cap · ₹120 delivered limit · One order per IST day at this store</p>
 <p className="my-3 text-sm">First run 8 seconds after activation, then daily at 7 AM IST for up to 30 days. Runs require the backend. No real payment or delivery.</p>
 {w&&(!w.enabled?<div>
 <select aria-label="Payment provider" className="border rounded-lg p-2 mr-3" value={mode} onChange={e=>M(e.target.value)}>
 <option value="local">Simulated debit</option>{!(window as any).hosted&&<option value="razorpay">Razorpay Test · UPI AutoPay</option>}</select>
 <button className="bag" disabled={busy} onClick={()=>send("activate",{mode,consent:true})}>{mode==="local"?"Authorize simulated plan":"Authorize test plan · ₹1 registration"}</button>
 {mode==="razorpay"&&<p className="mt-3 text-sm">Requires a test-enabled merchant. Uses a synthetic customer and a ₹120 maximum mandate. Never enter live UPI credentials.</p>}
 {w.registering&&<button className="underline mt-3" disabled={busy} onClick={()=>send("confirm")}>Check test mandate</button>}
 </div>:<button className="bag" disabled={busy} onClick={()=>send("pause")}>Pause future debits</button>)}
 {w?.expires&&<p className="mt-2 text-sm">Plan expires {new Date(w.expires*1000).toLocaleString()}. Pausing stops new submissions here. It does not revoke a provider mandate.</p>}
 <p role="status" className="text-red-700">{error||w?.problem}</p>
 {w?.runs.map((r:any,i:number)=><div key={r.day} className="mt-4 border-t pt-4">
 <small>{r.day} · {r.mode==="local"?"Local simulation":"Razorpay Test"}</small>
 <h3 className="font-bold">{r.state.replaceAll("_"," ")} · {rupee(r.offer.total)}</h3>
 <p>Milk {rupee(r.offer.milk)} + delivery and handling {rupee(r.offer.total-r.offer.milk)}</p>
 {r.events.map(([t,s,msg]:any,j:number)=><div key={j} className="text-sm mt-1">{new Date(t*1000).toLocaleTimeString()} · {msg}</div>)}
 {r.payment&&<p className="break-all text-sm">Receipt · {r.payment}</p>}
 {i===0&&active&&w.enabled&&r.state==="PENDING_APPROVAL"&&<div className="mt-3">
 <button disabled={busy} className="bag mr-4" onClick={()=>send("decision",{approve:true,quote:r.quote})}>Approve once · {rupee(r.offer.total)}</button>
 <button disabled={busy} onClick={()=>send("decision",{approve:false,quote:r.quote})}>Skip today</button></div>}
 </div>)}
 </section>
}
