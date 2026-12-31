import {hosted} from "./access"
import Wallet from "./Wallet"
import {Checkout} from "./Checkout"
import React,{useState,useEffect} from "react"
import {createRoot} from "react-dom/client"
import {ShoppingBag,Leaf,MapPin,Search,Plus,Minus,X,ShoppingBasket as Basket,ArrowRight} from "lucide-react"

const api = (window as Window & {API_URL:string}).API_URL.replace(/\/$/, "")
type Pack={skuId:string,quantityDescription:string,pricePaise:number,stock:number}
type Product={productId:string,brand:string,displayName:string,category:string,icon:string,variations:Pack[]}
type Line=Pack & {title:string,icon:string,n:number}
type Cart=Record<string,Line>
const money=(p:number)=>"₹"+p/100
const categories=["All","Dairy","Fruit","Vegetables","Bakery","Pantry"]
function App(){
 const [access,unlock]=useState(!hosted||!!sessionStorage.getItem("demo"))
 const [denied,D]=useState(false)
 const [area,setArea]=useState("Indiranagar"),[q,Q]=useState(""),[category,C]=useState("All")
 const [list,L]=useState<Product[]>([]),[name,N]=useState(""),[error,E]=useState("")
 const [cart,B]=useState<Cart>(()=>JSON.parse(localStorage.getItem("cart")||"{}"))
 const [open,O]=useState(false),[bill,F]=useState<any>(),[choices,V]=useState<Record<string,string>>({})
 const lines=Object.values(cart), count=lines.reduce((s,l)=>s+l.n,0),fresh=name==="FreshMart"
 useEffect(()=>{
   let active=true
   async function load(){
    let offset=0, rows:Product[]=[]
    do{
      const params=new URLSearchParams({area,q,category:category==="All"?"":category,offset:String(offset)})
      const r=await fetch(api+"/api/products?"+params)
      if(!r.ok) throw Error()
      const data=await r.json()
      if(!active)return
      rows.push(...data.products)
      offset=data.nextOffset
      N(data.store); document.title=data.store
    }while(offset)
    L(rows); E("")
   }
   const id=setTimeout(()=>load().catch(()=>active&&E("Could not load products. Refresh to retry.")),130)
   return ()=>{active=false;clearTimeout(id)}
 },[q,category,area])
 useEffect(()=>{
   localStorage.setItem("cart",JSON.stringify(cart))
   let active=true
   F(undefined)
   if(lines.length)fetch(api+"/api/preview",{method:"POST",headers:{"Content-Type":"application/json"},
    body:JSON.stringify({area,quantities:Object.fromEntries(lines.map(l=>[l.skuId,l.n]))})})
    .then(r=>r.json()).then(b=>active&&F(b)).catch(()=>active&&F({detail:"Cannot load total"}))
   return ()=>{active=false}
 },[cart,area])
 useEffect(()=>{const esc=(e:KeyboardEvent)=>{if(e.key==="Escape")O(false)}
 window.addEventListener("keydown",esc);return ()=>window.removeEventListener("keydown",esc)},[])
 function step(l:Line){
  const n=cart[l.skuId]?.n||0
  function change(by:number){
   const next={...cart}
   if(n+by===0)delete next[l.skuId]
   else next[l.skuId]={...l,n:n+by}
   B(next)
  }
  return n?<div className="step flex items-center gap-2"><button aria-label="Decrease" onClick={()=>change(-1)}><Minus size={15}/></button>{n}<button aria-label="Increase" disabled={n>=l.stock} onClick={()=>change(1)}><Plus size={15}/></button></div>:
  <button className="add" disabled={!l.stock} onClick={()=>change(1)}>{l.stock?"Add +":"Sold out"}</button>
 }
 return <div className={fresh?"fresh":"daily"}>
 <header><div className="wrap flex items-center gap-5 flex-wrap py-4">
 <strong className="flex gap-2 items-center text-2xl tracking-tight">{fresh?<Leaf/>:<Basket/>}{name}</strong>
 <label className="flex items-center gap-1 text-sm"><MapPin size={16}/><select aria-label="Delivery area" value={area} onChange={e=>{
 if(count&&!confirm("Switch area and clear this basket?"))return
 setArea(e.target.value);B({})}}><option>Indiranagar</option><option>Whitefield</option></select></label>
 <label className="search flex items-center gap-3 grow"><Search size={19}/><input className="w-full bg-transparent" type="search" placeholder="Search milk, bread, Amul…" value={q} onChange={e=>Q(e.target.value)}/></label>
 <button className="bag flex gap-2 items-center" onClick={()=>O(true)}><ShoppingBag size={18}/>Bag · {count}</button></div></header>
 <main className="wrap pb-12">
 {access?<><Wallet api={api}/>{hosted&&<button onClick={()=>{sessionStorage.removeItem("demo");unlock(false)}}>Lock demo</button>}</>:
 <form className="my-5" onSubmit={async e=>{
 e.preventDefault()
 const value=String(new FormData(e.currentTarget).get("pass"))
 const res=await fetch(api+"/api/wallet",{headers:{Authorization:"Bearer "+value}})
 if(!res.ok){D(true);return}
 sessionStorage.setItem("demo",value);unlock(true)
 }}><input type="password" name="pass" required placeholder="Demo access code" className="border p-2"/>
 <button className="bag">Unlock Agent Wallet</button>{denied&&" Check your access code."}</form>}
 {!q&&category==="All"&&<section className="hero relative overflow-hidden">
 <small>LOCAL STORE SIMULATOR</small><h1>{fresh?"Fresh from the market":"Breakfast, sorted."}</h1>
 <p>{fresh?"Fruit & vegetables for your everyday shop.":"Milk, eggs and a little something extra."}</p>
 <button className="mt-5 flex items-center gap-2" onClick={()=>C(fresh?"Fruit":"Dairy")}>Shop {fresh?"fruit":"dairy"} <ArrowRight size={16}/></button>
 <div aria-hidden="true" className="art">{(fresh?["🥦","🍊","🍎"]:["🥛","🥐","🍞"]).map(i=><span key={i}>{i}</span>)}</div></section>}
 <nav className="flex gap-2 overflow-auto py-5">{categories.map(c=><button key={c} aria-pressed={category===c} onClick={()=>C(c)}>{c}</button>)}</nav>
 <h2>{q?"Search results":category==="All"?"Popular near you":category}</h2>
 {error||(!name?"Loading…":!list.length?"No matches. Try milk or bread.":"")}
 <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-5 gap-3">
 {list.map(p=>{
 const v=p.variations.find(x=>x.skuId===choices[p.productId])||p.variations[0]
 return <article key={p.productId} className="flex flex-col">
 <div className="pic">{p.icon}</div><small>{p.brand}</small><b>{p.displayName}</b>
 <div className="my-3 text-sm text-gray-600">{p.variations.length>1?<select aria-label={p.displayName+" pack"} value={v.skuId} onChange={e=>V({...choices,[p.productId]:e.target.value})}>{p.variations.map(x=><option key={x.skuId} value={x.skuId}>{x.quantityDescription}</option>)}</select>:v.quantityDescription}</div>
 <div className="mt-auto flex items-center justify-between"><b>{money(v.pricePaise)}</b>{step({...v,title:p.displayName,icon:p.icon,n:0})}</div>
 </article>})}</div></main>
 {open&&<div className="fixed inset-0 bg-black/40 z-10" onClick={()=>O(false)}><aside role="dialog" aria-label="Basket" onClick={e=>e.stopPropagation()}>
 <button className="float-right" onClick={()=>O(false)} aria-label="Close"><X/></button><h2>Your bag</h2>
 <p>{area} · Simulation only</p>
 {!count&&<p className="mt-8">Your bag is empty.</p>}
 {lines.map(l=><div className="flex items-center gap-2 py-5 border-b" key={l.skuId}><span>{l.icon}</span><div className="grow">{l.title}<p className="text-sm">{l.quantityDescription} · {money(l.pricePaise*l.n)}</p></div>{step(l)}</div>)}
 {bill&&(bill.total?<div className="my-6 leading-9">Items <span className="float-right">{money(bill.subtotal)}</span><br/>Delivery & handling <span className="float-right">{money(bill.fees)}</span><hr/><b>Estimated total <span className="float-right">{money(bill.total)}</span></b></div>:bill.detail)}
 {!!count&&<button className="underline" onClick={()=>B({})}>Clear bag</button>}
 {access?<Checkout api={api} store={name} lines={lines} area={area} total={bill?.total} clear={()=>B({})}/>:"Unlock the demo for order history."}</aside></div>}
 </div>
}
createRoot(document.getElementById("root")!).render(<App/>)

