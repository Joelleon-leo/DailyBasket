export const hosted=Boolean((window as any).hosted)
export function secureFetch(url:string,options:RequestInit={}){
 const headers=new Headers(options.headers)
 if(hosted)headers.set("Authorization","Bearer "+sessionStorage.getItem("demo"))
 return fetch(url,{...options,headers})
}
