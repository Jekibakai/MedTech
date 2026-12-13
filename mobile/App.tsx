import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ActivityIndicator, AppState, BackHandler, KeyboardAvoidingView, Platform, Pressable,
  RefreshControl, ScrollView, StatusBar, View
} from "react-native";
import { SafeAreaProvider, SafeAreaView } from "react-native-safe-area-context";
import { environment, restore, sameScope, scopes, signIn } from "./src/api";
import { Context, feedback, useApp } from "./src/context";
import { Card, Brand, Button, Choice, ErrorLine, Field, Group, Heading, Icon, IconButton, Label, ListLink, Row, Small, Title, colors, type IconName } from "./src/ui";
import type { Access, Language, Page, Role, Scope } from "./src/types";
import type { Session } from "./src/http";
import { Consult, Opinions } from "./src/Opinions";
import { DoctorSharing } from "./src/Sharing";
import { Tasks, TaskDetails } from "./src/Tasks";
import { CheckInNotice } from "./src/CheckIn";
import { Messages, Thread, Ask } from "./src/Messages";
import { Records, PatientChart, Schedule, VisitDetails, History } from "./src/Records";
import { Slots, Confirm, Angime } from "./src/Booking";
import Stage3 from "./src/stages/Stage3";
import Stage4 from "./src/stages/Stage4";
import Stage5 from "./src/stages/Stage5";
import Stage6 from "./src/stages/Stage6";
import { FirstLoginForm, ProfileCard } from "./src/Account";

type Authorised = { connection: Session; access: Access };
type Env={demo:boolean;live:string[];today:string};
// Клиника без живого API MyDoc — демо-данные, помечаем в шапке.
const isDemo=(env:Env,clinicId:string)=>env.demo||(env.live.length>0&&!env.live.includes(clinicId));
const roleTitle = (role:Role,t:Language) =>role==="patient"?t("Пациент","Пациент"):t("Врач","Дәрігер");
function Lang({kk,toggle}:{kk:boolean;toggle:()=>void}){
  return <Button label={kk?"РУС":"ҚАЗ"} onPress={toggle} tone="quiet" style={{paddingHorizontal:9}}/>;
}

function LoginScreen({kk,t,toggle,env,onLogin,exit}:{kk:boolean;t:Language;toggle:()=>void;env?:Env;onLogin:(user:Authorised,role:Role)=>void;exit:()=>void}){
  const [role,setRole]=useState<Role>("patient");
  const [phone,setPhone]=useState("");
  const [password,setPassword]=useState("");
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const [notice,setNotice]=useState("");
  const [first,setFirst]=useState(false);
  async function login(r:Role=role, number=phone, secret=password){
    if (busy) return;
    setError("");setBusy(true);
    try {onLogin(await signIn(r,number,secret,exit),r)}
    catch(e){setError(feedback(e,t));setBusy(false)}
  }
  return <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={{padding:22,gap:20,flexGrow:1,justifyContent:'center'}}>
    <Row style={{justifyContent:'space-between'}}><Brand/><Lang kk={kk} toggle={toggle}/></Row>
    {first ? <FirstLoginForm t={t} onCancel={()=>setFirst(false)} onDone={(number,text)=>{setFirst(false);setRole("patient");setPhone(number);setPassword("");setError("");setNotice(text)}}/> : <>
    <View style={{gap:6}}>
      <Title>{t("Вход в кабинет","Жеке кабинетке кіру")}</Title>
      <Small>{t("Приёмы, назначения и сообщения вашей клиники","Емханаңыздағы қабылдаулар, тағайындаулар және хабарламалар")}</Small>
    </View>
    <Card>
      <Row>{(["patient","doctor"] as const).map(r=><Button key={r} style={{flex:1}} tone={role===r?"primary":"secondary"} label={roleTitle(r,t)} onPress={()=>{setRole(r);setError("");setNotice("");setPassword("")}}/>)}</Row>
      <Label>{t("Телефон","Телефон")}</Label>
      <Field placeholder="+7 700 000 00 00" value={phone} onChangeText={setPhone} textContentType="telephoneNumber" autoComplete="tel" keyboardType="phone-pad"/>
      <Label>{t("Пароль","Құпиясөз")}</Label>
      <Field secureTextEntry autoComplete="password" value={password} onChangeText={setPassword} placeholder={t("Введите пароль","Құпиясөзді енгізіңіз")} onSubmitEditing={()=>{if(phone&&password)void login()}}/>
      {!!notice && <Small accessibilityRole="alert" style={{color:colors.primary}}>{notice}</Small>}
      <ErrorLine text={error}/>
      <Button label={busy?t("Входим…","Кіру…"):t("Войти","Кіру")} disabled={busy||!phone||!password} icon="log-in" onPress={()=>void login()}/>
    </Card>
    {role==="patient" && <Button tone="quiet" icon="user-plus" label={t("Впервые в MyDoc? Найти карту","MyDoc-қа алғаш рет пе? Картаны табу")} disabled={busy} onPress={()=>{setFirst(true);setError("");setNotice("")}}/>}
    {(env?.demo || !!env?.live.length) && <View style={{gap:12}}>
      <Small style={{textAlign:"center"}}>{env?.live.length ? t("Клиника MD — настоящий API MyDoc. «Арай» и «Самал» — демо с вымышленными данными","MD емханасы — нақты MyDoc API. «Арай» мен «Самал» — ойдан алынған демо") : t("Демо · только вымышленные данные","Демо · тек ойдан алынған деректер")}</Small>
      <Row><Button style={{flex:1}} tone="secondary" label={t("Алия · пациент","Әлия · пациент")} disabled={busy} onPress={()=>void login("patient","+77000000001","aliya-demo")}/>
        <Button style={{flex:1}} tone="secondary" label={t("Дана · врач","Дана · дәрігер")} disabled={busy} onPress={()=>void login("doctor","+77000000002","dana-demo")}/></Row>
      <Button icon="heart" tone="secondary" label={t("Мира · кардиолог «Самал»","Мира · «Самал» кардиологы")} disabled={busy} onPress={()=>void login("doctor","+77000000050","mira-demo")}/>
    </View>}
    </>}
  </ScrollView>
}

function More() {
  const {t,features,role,go}=useApp();
  const patient=role==="patient";
  return <>
    <Title>{t("Сервисы","Қызметтер")}</Title>
    <Card>
      {features.includes("messages") && <ListLink icon="users" label={t("Второе мнение","Екінші пікір")} sub={t("Запросы и заключения специалистов","Маманға сұраулар және қорытындылар")} onPress={()=>go({name:"opinions"})}/>}
      {!patient && features.includes("shared_documents") && <ListLink icon="maximize" label={t("Открыть по QR","QR арқылы ашу")} onPress={()=>go({name:"sharing"})}/>}
      {patient && features.includes("booking") && <ListLink label={t("Записаться","Қабылдауға жазылу")} icon="calendar" onPress={()=>go({name:"slots"})}/>}
      {patient && features.includes("booking") && features.includes("visits") && <ListLink label={t("За один приезд","Бір сапарда")} sub={t("Несколько процедур за день","Бір күнде бірнеше емшара")} icon="layers" onPress={()=>go({name:"stage4"})}/>}
      {patient && features.includes("chat") && <ListLink label="Angime" sub={t("Помощник по записи","Жазылу көмекшісі")} icon="zap" accent onPress={()=>go({name:"angime"})}/>}
      {!patient && features.includes("schedule") && <ListLink label={t("Расписание","Кесте")} icon="calendar" onPress={()=>go({name:"schedule"})}/>}
      <ListLink label={t("Визит","Қабылдау")} icon="clipboard" onPress={()=>go({name:"stage6"})}/>
      <ListLink label={t("Голос и ИИ","Дауыс пен ЖИ")} icon="mic" accent onPress={()=>go({name:"stage5"})}/>
      <ListLink label={patient?t("Календарь лечения","Ем күнтізбесі"):t("Назначения и клиника","Тағайындаулар және емхана")} icon="sliders" onPress={()=>go({name:"stage3"})}/>
    </Card>
    <Card><ListLink label={t("Кабинет и настройки","Кабинет және баптаулар")} icon="user" onPress={()=>go({name:"profile"})}/></Card>
  </>
}

function Screen({page}:{page:Page}) {
  const {features}=useApp();
  switch(page.name) {
    case "opinions":return <Opinions/>;
    case "consult":return <Consult {...page}/>;
    case "sharing":return <DoctorSharing/>;
    case "plan":return features.includes("opinions")?<Opinions/>:<Tasks/>;
    case "results":return <Tasks reviewing/>;
    case "task":return <TaskDetails id={page.id} section={page.section}/>;
    case "messages":return <Messages/>;
    case "thread":return <Thread id={page.id}/>;
    case "ask":return <Ask source={page.source}/>;
    case "records":return <Records/>;
    case "history":return <History id={page.visitId}/>;
    case "chart":return <PatientChart patientId={page.patientId} visitId={page.visitId}/>;
    case "visit":return <VisitDetails id={page.id}/>;
    case "schedule":return <Schedule/>;
    case "slots":return <Slots serviceId={page.serviceId} repeat={page.repeat} reschedule={page.reschedule}/>;
    case "confirm":return <Confirm slotId={page.slotId} repeat={page.repeat} reschedule={page.reschedule}/>;
    case "angime":return <Angime/>;
    case "stage3":return <Stage3/>;
    case "stage4":return <Stage4/>;
    case "stage5":return <Stage5/>;
    case "stage6":return <Stage6/>;
    case "more":return <More/>;
  }
}

const home:Page={name:"plan"};
function Shell({user,scope,initial,select,kk,t,toggle,env}:{user:Authorised;scope:Scope;initial:Page;select:(scope:Scope,page:Page)=>void;kk:boolean;t:Language;toggle:()=>void;env:Env}) {
  const client=useMemo(()=>user.connection.client(scope),[user.connection,scope]);
  const [pages,setPages]=useState<Page[]>(initial.name==="plan"?[home]:[home,initial]);
  const page=pages[pages.length-1];
  const [revision,setRevision]=useState(0);
  const [error,setError]=useState("");
  const [grants,setGrants]=useState(user.access);
  const alive=useRef(true);
  const scroll=useRef<React.ComponentRef<typeof ScrollView>>(null);
  const go=useCallback((next:Page)=>{if(alive.current)setPages(old=>[...old,next])},[]);
  const back=useCallback(()=>setPages(old=>old.length>1?old.slice(0,-1):old),[]);
  const refresh=useCallback(()=>{
    if(!alive.current)return;
    setError("");
    setRevision(v=>v+1);
    user.connection.access().then(access=>{
      if(!alive.current)return;
      setGrants(access);
      const fresh=scopes(access).find(f=>sameScope(scope,f));
      if(!fresh) {void user.connection.close();return}
      if(fresh.features.join()!==scope.features.join())select(fresh,home);
    }).catch(e=>{if(alive.current)setError(feedback(e,t))});
  },[user.connection,scope,select,t]);
  useEffect(()=>{
    alive.current=true;
    const active=AppState.addEventListener("change",v=>{if(v==="active")refresh()});
    return ()=>{active.remove();alive.current=false};
  },[refresh]);
  useEffect(()=>{
    scroll.current?.scrollTo({y:0,animated:false});
    const handler=BackHandler.addEventListener("hardwareBackPress",()=>{
      if(pages.length===1)return false;
      back();return true;
    });
    return ()=>handler.remove();
  },[page,pages.length,back]);
  const openIn=(clinicId:string,branchId:string,next:Page)=>{
    if(!alive.current)return;
    const target=scopes(grants).find(s=>s.role===scope.role&&s.clinicId===clinicId&&s.branchId===branchId);
    if(!target){refresh();setError(t("Выберите доступный филиал.","Қолжетімді филиалды таңдаңыз."));return}
    if(sameScope(scope,target))go(next);
    else select(target,next);
  };
  const patient=scope.role==="patient";
  const tabs:{name:Page["name"];label:string;icon:IconName}[]=scope.features.includes("opinions")?[
    {name:"plan",label:t("Консультации","Кеңестер"),icon:"users"},
    {name:"sharing",label:t("Открыть по QR","QR арқылы ашу"),icon:"maximize"},
    {name:"profile",label:t("Кабинет","Кабинет"),icon:"user"}
  ]:[
    {name:"plan",label:patient?t("План","Жоспар"):t("Контроль","Бақылау"),icon:"check-square"},
    patient?{name:"records",label:t("Медкарта","Медкарта"),icon:"folder"}:
      {name:"results",label:t("Проверки","Тексеру"),icon:"file-text"},
    {name:"messages",label:t("Сообщения","Хабарлар"),icon:"message-circle"},
    {name:"more",label:t("Ещё","Тағы"),icon:"grid"}
  ];
  return <Context.Provider value={{...scope,kk,t,go,back,refresh,revision,openIn,today:env.today,
      raw:client.raw,get:client.get,post:client.post,patch:client.patch,upload:client.upload}}>
    <Row style={{paddingHorizontal:18,paddingVertical:12,borderBottomWidth:1,borderColor:colors.line,backgroundColor:colors.paper,gap:9}}>
      {pages.length>1 && <IconButton icon="arrow-left" label={t("Назад","Артқа")} onPress={back}/>}
      <Pressable style={{flex:1,gap:1}} accessibilityRole="button" accessibilityLabel={t("Сменить кабинет","Кабинетті ауыстыру")} onPress={()=>{refresh();go({name:"profile"})}}>
        <Row style={{gap:5}}><Heading numberOfLines={1} style={{fontSize:17}}>{scope.clinic} · {roleTitle(scope.role,t)}</Heading><Icon name="chevron-down" size={17}/></Row>
        <Small numberOfLines={1}>{scope.branch}{isDemo(env,scope.clinicId)?t(" · Демо"," · Демо"):t(" · MyDoc"," · MyDoc")}</Small>
      </Pressable>
      <Lang kk={kk} toggle={toggle}/><IconButton label={t("Обновить","Жаңарту")} icon="refresh-cw" onPress={refresh}/>
    </Row>
    {patient && scope.features.includes("messages") && page.name !== "thread" && <CheckInNotice/>}
    <ScrollView style={{flex:1}} ref={scroll} keyboardShouldPersistTaps="handled" refreshControl={<RefreshControl onRefresh={refresh} refreshing={false}/>}
      contentContainerStyle={{padding:18,paddingBottom:32,gap:15}}>
      <ErrorLine text={error}/>
      {page.name==="profile"?<>
        {patient && <><Title>{t("Профиль","Профиль")}</Title><ProfileCard key={scope.clinicId}/></>}
        <Title>{t("Выберите кабинет","Кабинетті таңдаңыз")}</Title>
        <Card>{scopes(grants).map(s=><ListLink key={s.role+s.branchId} icon={sameScope(s,scope)?"check-circle":"map-pin"} label={roleTitle(s.role,t)+" · "+s.clinic} sub={s.branch} onPress={()=>select(s,home)}/>)}</Card>
        <Button tone="secondary" label={t("Сменить язык на казахский","Тілді орысшаға ауыстыру")} onPress={toggle}/>
        <Button tone="quiet" icon="log-out" label={t("Выйти","Шығу")} onPress={()=>void user.connection.close()}/>
      </>:<Screen key={JSON.stringify(page)} page={page}/>}
    </ScrollView>
    <Row style={{gap:0,paddingVertical:9,backgroundColor:colors.paper,borderColor:colors.line,borderTopWidth:1}}>
      {tabs.map(tab=>{
        const active=pages[0].name===tab.name;
        const color=active?colors.primary:colors.muted;
        return <Pressable key={tab.name} accessibilityRole="tab" accessibilityState={{selected:active}} accessibilityLabel={tab.label}
          style={{flex:1,alignItems:"center",gap:4}} onPress={()=>{setPages([{name:tab.name} as Page]);refresh()}}>
          <View style={{paddingHorizontal:15,paddingVertical:5,borderRadius:18,backgroundColor:active?colors.soft:"transparent"}}>
            <Icon name={tab.icon} color={color} size={21}/>
          </View>
          <Small style={{color,fontSize:12,fontWeight:active?'700':'500'}}>{tab.label}</Small>
        </Pressable>
      })}
    </Row>
  </Context.Provider>
}

export default function App() {
  const [kk,setKK]=useState(false);
  const t=useCallback<Language>((ru,kz)=>kk?kz:ru,[kk]);
  const toggle=()=>setKK(v=>!v);
  const [user,setUser]=useState<Authorised>();
  const [env,setEnv]=useState<Env>();
  const [selection,choose]=useState<{scope:Scope;initial:Page;version:number}>();
  const [ready,setReady]=useState(false);
  const select=useCallback((scope:Scope,initial:Page)=>choose(old=>({scope,initial,version:(old?.version??0)+1})),[]);
  const exit=useCallback(()=>{setUser(undefined);choose(undefined)},[]);
  function connected(auth:Authorised,requested?:Role) {
    const all=scopes(auth.access);
    if(!all.length){void auth.connection.close();return}
    setUser(auth);
    const target=all.find(s=>s.role===requested)??all[0];
    select(target,auth.access.roles.length>1?{name:"profile"}:home);
  }
  useEffect(()=>{
    let active=true;
    environment().then(value=>{if(active)setEnv(value)}).catch(()=>{});
    restore(exit).then(auth=>{if(active&&auth)connected(auth)}).catch(()=>{}).finally(()=>{if(active)setReady(true)});
    return ()=>{active=false};
  },[]);
  return <SafeAreaProvider>
    <StatusBar barStyle="dark-content" />
    <SafeAreaView style={{flex:1,backgroundColor:"#e4edea"}}>
      <KeyboardAvoidingView style={{flex:1,width:'100%',maxWidth:720,backgroundColor:colors.bg,alignSelf:'center'}} behavior={Platform.OS==="ios"?"padding":undefined}>
        {!ready?<ActivityIndicator color={colors.primary} style={{marginTop:70}}/>:user&&selection?
          <Shell key={selection.version} {...selection} env={env??{demo:false,live:[],today:new Date().toISOString().slice(0,10)}} user={user} kk={kk} toggle={toggle} t={t} select={select}/>:
          <LoginScreen onLogin={connected} exit={exit} t={t} kk={kk} toggle={toggle} env={env}/>}
      </KeyboardAvoidingView>
    </SafeAreaView>
  </SafeAreaProvider>
}
