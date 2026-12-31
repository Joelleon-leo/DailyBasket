import {secureFetch} from "./access"
import React,{useState,useEffect} from 'react'

async function sdk(){
 if((window as any).Razorpay) return
 await new Promise<void>((resolve,reject)=>{
   const s=document.createElement("script")
   s.src="https://checkout.razorpay.com/v1/checkout.js"
   s.onload=()=>resolve()
   s.onerror=()=>reject(Error("Cannot load Razorpay. Check your connection."))
   document.head.appendChild(s)
 })
}
export function Checkout({api,area,lines,total,store,clear}:any){
 const [history,H]=useState<any[]>([]),[msg,M]=useState(""),[busy,B]=useState(false)
 const quantities=Object.fromEntries(lines.map((l:any)=>[l.skuId,l.n]))
 const token="checkout:"+JSON.stringify([area,quantities,total])
 async function call(path:string,data?:any){
  const r=await secureFetch(api+"/api/"+path,data===undefined?{}:{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(data)})
  const result=await r.json()
  if(!r.ok)throw Error(typeof result.detail==="string"?result.detail:"Request failed")
  return result
 }
 async function refresh(){H(await call("orders"))}
 useEffect(()=>{refresh().catch(()=>M("Cannot load order history."))},[])
 async function verify(id:string,proof:any=null){
  B(true)
  try{
   const row=await call("orders/"+id+"/verify",proof)
   if(row.state==="PAID"||row.state==="REVIEW"){
    if(localStorage.getItem(token)===id){localStorage.removeItem(token);clear()}
    M(row.state==="PAID"?"Test payment verified. Order confirmed.":"Payment captured but stock changed. Review required. Do not pay again.")
   }else M(row.state==="FAILED"?"Test payment failed. Retry the same order.":"Awaiting confirmation. Check status before retrying.")
   await refresh()
  }catch(e:any){M(e.message)}finally{B(false)}
 }
 async function pay(){
  if(busy)return
  B(true);M("")
  try{
   const attempt=localStorage.getItem(token)||crypto.randomUUID()
   localStorage.setItem(token,attempt)
   await sdk()
   const row=await call("checkout",{area,quantities,total,attempt})
   await refresh()
   if(["PAID","REVIEW"].includes(row.state)){await verify(attempt);return}
   const checkout=new (window as any).Razorpay({
    key:row.key,order_id:row.provider_id,name:store,amount:row.amount,currency:"INR",
    description:"Simulator · test payment only",
    handler:(proof:any)=>verify(attempt,proof),
    modal:{ondismiss:()=>verify(attempt)}
   })
   checkout.open()
  }catch(e:any){M(e.message);B(false)}
 }
 return <section className="mt-5">
 {!(window as any).hosted&&total>0&&<button className="bag w-full" disabled={busy} onClick={pay}>{busy?"Checking…":"Pay ₹"+total/100+" · Razorpay Test"}</button>}
 <p className="text-sm my-3">Test mode only · No real money or delivery</p>
 <p role="status" className="font-semibold">{msg}</p>
 {!!history.length&&<h3 className="mt-5 font-bold">Test order history</h3>}
 {history.map(r=><div key={r.id} className="border-b py-3 text-sm">
 <strong>₹{r.amount/100} · {r.state}</strong> · {r.area}
 <div>{new Date(r.created).toLocaleString()}</div>
 <div>{r.provider_id}</div>{r.payment&&<div>{r.payment}</div>}
 {["PENDING","FAILED"].includes(r.state)&&<button className="underline" disabled={busy} onClick={()=>verify(r.id)}>Check payment status</button>}
 </div>)}</section>
}
