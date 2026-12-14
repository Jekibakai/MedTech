import {Problem, type Session} from './core'

export async function request<R>(session:Partial<Session>, url:string, body?:unknown,
 method=body===undefined?'GET':'POST',key?:string):Promise<R>{
 const headers:Record<string,string>={'X-Web-Context':session.context||''}
 if(method!=='GET'){
   headers['Content-Type']='application/json'
   headers['X-CSRF-Token']=session.csrf||''
   headers['Idempotency-Key']=key||crypto.randomUUID()
 }
 const res=await fetch('/api/v1'+url,{headers,method,body:JSON.stringify(body),cache:'no-store',
   signal:AbortSignal.timeout(url.startsWith('/clinic/radar')?120000:25000)})
 const data=await res.json().catch(()=>null)
 if(!res.ok)throw new Problem(res.status,data)
 return data
}
