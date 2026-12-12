// 2.6 первый вход пациента и 2.7 профиль. Карту ищет и пароль отправляет МИС MyDoc.
import React, { useState } from "react";
import { View } from "react-native";
import { findCard } from "./api";
import { feedback, useAction, useApp, useLoad } from "./context";
import { date } from "./format";
import { Button, Card, Choice, ErrorLine, Field, Heading, Hint, Label, Row, Small, State, Title } from "./ui";
import type { FirstLogin, FirstLoginResult, Language, Profile, ProfileUpdate } from "./types";

const clean = (phone: string) => phone.replace(/[()\s-]/g, "");

/** Вызывает onDone(phone, notice), когда можно войти паролем из WhatsApp. */
export function FirstLoginForm({t,onDone,onCancel}:{t:Language;onDone:(phone:string,notice:string)=>void;onCancel:()=>void}) {
  const [iin,setIin]=useState("");
  const [noIin,setNoIin]=useState(false);
  const [phone,setPhone]=useState("");
  const [name,setName]=useState("");
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const [check,setCheck]=useState<FirstLoginResult>();
  const ready=!!clean(phone)&&name.trim().length>=3&&(noIin||/^\d{12}$/.test(iin));

  async function submit() {
    if (busy||!ready) return;
    setBusy(true);setError("");setCheck(undefined);
    const body:FirstLogin=noIin?{no_iin:true,phone:clean(phone),full_name:name.trim()}:{iin,no_iin:false,phone:clean(phone),full_name:name.trim()};
    try {
      const result=await findCard(body);
      if (result.status==="sent") onDone(body.phone,t(`Пароль отправлен в WhatsApp на ${result.phone_hint}. Войдите с ним.`,`Құпиясөз WhatsApp-қа ${result.phone_hint} нөміріне жіберілді. Сонымен кіріңіз.`));
      else if (result.status==="account_exists") onDone(body.phone,t("Учётная запись уже есть. Войдите паролем из WhatsApp.","Есептік жазба бар. WhatsApp-тағы құпиясөзбен кіріңіз."));
      else if (result.reason==="invalid_iin") setError(t("ИИН не прошёл проверку. Сверьте 12 цифр с удостоверением.","ЖСН тексеруден өтпеді. 12 цифрды куәлікпен салыстырыңыз."));
      else setCheck(result);
    } catch (e) {
      setError(feedback(e,t,true));
    } finally {
      setBusy(false);
    }
  }

  return <>
    <View style={{gap:6}}>
      <Title>{t("Впервые в MyDoc","MyDoc-қа алғаш рет")}</Title>
      <Small>{t("Найдём вашу карту в клинике и пришлём пароль в WhatsApp.","Емханадағы картаңызды тауып, құпиясөзді WhatsApp-қа жібереміз.")}</Small>
    </View>
    <Card>
      <Label>{t("ИИН","ЖСН")}</Label>
      {!noIin && <Field placeholder={t("12 цифр","12 цифр")} value={iin} onChangeText={v=>setIin(v.replace(/\D/g,"").slice(0,12))} keyboardType="number-pad" maxLength={12} secureTextEntry autoComplete="off"/>}
      <Row><Choice label={t("У меня нет ИИН","Менде ЖСН жоқ")} active={noIin} onPress={()=>{setNoIin(v=>!v);setIin("")}}/></Row>
      <Label>{t("Номер WhatsApp","WhatsApp нөмірі")}</Label>
      <Field placeholder="+7 700 000 00 00" value={phone} onChangeText={setPhone} textContentType="telephoneNumber" autoComplete="tel" keyboardType="phone-pad"/>
      <Label>{t("ФИО полностью","Толық аты-жөні")}</Label>
      <Field placeholder={t("Как в удостоверении","Куәліктегідей")} value={name} onChangeText={setName} autoComplete="name" textContentType="name"/>
      <ErrorLine text={error}/>
      <Button label={busy?t("Ищем карту…","Картаны іздейміз…"):t("Найти карту","Картаны табу")} icon="search" disabled={busy||!ready} onPress={()=>void submit()}/>
      <Hint>{t("Пароль придёт только на номер, указанный в вашей карте.","Құпиясөз тек картаңыздағы нөмірге келеді.")}</Hint>
    </Card>
    {check && <Card>
      <Heading>{t("Нужна проверка в регистратуре","Тіркеуде тексеру қажет")}</Heading>
      <Small>{check.reason==="no_iin"
        ?t("Без ИИН карту подтверждает администратор клиники. Возьмите документ, удостоверяющий личность.","ЖСН болмаса, картаны емхана әкімшісі растайды. Жеке куәлігіңізді алыңыз.")
        :t("Мы не смогли однозначно найти вашу карту. Так мы защищаем от дублей и доступа к чужой карте. Обратитесь в регистратуру с документом.","Картаңызды бір мәнді таба алмадық. Бұл қайталанудан және бөгде картаға қолжетімділіктен қорғайды. Құжатпен тіркеуге хабарласыңыз.")}</Small>
      {check.verification_id && <Small selectable>{t("Номер заявки: ","Өтінім нөмірі: ")}{check.verification_id.slice(0,8).toUpperCase()}</Small>}
    </Card>}
    <Button tone="quiet" icon="arrow-left" label={t("У меня есть пароль","Менде құпиясөз бар")} onPress={onCancel}/>
  </>;
}

type Draft = {email:string;address:string;language:Profile["language"]};
const draftOf = (p:Profile):Draft => ({email:p.email??"",address:p.address??"",language:p.language});

function Line({label,value}:{label:string;value?:string|null}) {
  return <View style={{gap:2}}><Small>{label}</Small><Label>{value||"—"}</Label></View>;
}

export function ProfileCard() {
  const {t,patch,refresh}=useApp();
  const {value,error}=useLoad<Profile>("/patient/profile");
  const [draft,setDraft]=useState<Draft>();
  const action=useAction();
  if (!value) return <State error={error}/>;
  const can=(field:string)=>value.editable.includes(field);
  const languageName=(l:Profile["language"])=>l==="kk"?t("Казахский","Қазақша"):t("Русский","Орысша");

  function save(current:Profile, next:Draft) {
    const changes:Partial<ProfileUpdate>={};
    const before=draftOf(current);
    if (can("email")&&next.email.trim()!==before.email) changes.email=next.email.trim()||null;
    if (can("address")&&next.address.trim()!==before.address) changes.address=next.address.trim()||null;
    if (can("language")&&next.language!==before.language) changes.language=next.language;
    if (!Object.keys(changes).length) {setDraft(undefined);return}
    void action.run(async()=>{
      await patch<Profile>("/patient/profile",{expected_version:current.version,...changes});
      setDraft(undefined);
      refresh();
    });
  }

  return <Card>
    <Heading>{value.full_name}</Heading>
    <Line label={t("Дата рождения","Туған күні")} value={value.birth_date?date(value.birth_date):null}/>
    <Line label={t("ИИН","ЖСН")} value={value.iin}/>
    <Line label={t("Телефон","Телефон")} value={value.phone}/>
    {draft ? <>
      {can("email") && <><Label>Email</Label>
        <Field value={draft.email} onChangeText={email=>setDraft({...draft,email})} placeholder="name@example.com" keyboardType="email-address" autoCapitalize="none" autoComplete="email"/></>}
      {can("address") && <><Label>{t("Адрес","Мекенжай")}</Label>
        <Field value={draft.address} onChangeText={address=>setDraft({...draft,address})} placeholder={t("Город, улица, дом","Қала, көше, үй")} autoComplete="street-address"/></>}
      {can("language") && <><Label>{t("Язык уведомлений","Хабарландыру тілі")}</Label>
        <Row>{(["ru","kk"] as const).map(l=><Choice key={l} label={languageName(l)} active={draft.language===l} onPress={()=>setDraft({...draft,language:l})}/>)}</Row></>}
      <ErrorLine text={action.error}/>
      <Row>
        <Button style={{flex:1}} tone="secondary" label={t("Отмена","Болдырмау")} disabled={action.busy} onPress={()=>{setDraft(undefined);action.setError("")}}/>
        <Button style={{flex:1}} label={action.busy?t("Сохраняем…","Сақтаймыз…"):t("Сохранить","Сақтау")} disabled={action.busy} onPress={()=>save(value,draft)}/>
      </Row>
    </> : <>
      <Line label="Email" value={value.email}/>
      <Line label={t("Адрес","Мекенжай")} value={value.address}/>
      <Line label={t("Язык уведомлений","Хабарландыру тілі")} value={languageName(value.language)}/>
      {value.editable.length>0 && <Button tone="secondary" icon="edit-2" label={t("Изменить контакты","Байланыс деректерін өзгерту")} onPress={()=>setDraft(draftOf(value))}/>}
    </>}
    <Hint>{t("ФИО, ИИН, дату рождения и телефон меняет регистратура клиники.","Аты-жөнін, ЖСН, туған күнін және телефонды емхана тіркеуі өзгертеді.")}</Hint>
  </Card>;
}
