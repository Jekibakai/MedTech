import React, { useRef, useState } from "react";
import { View } from "react-native";
import { newKey } from "./api";
import type { components } from "../api/schema";
import { useAction, useApp, useLoad } from "./context";
import { date, money, when } from "./format";
import { Attachments, useOpenDocument } from "./Records";
import type { Chart, Document } from "./types";
import { Badge, Button, Card, Choice, ErrorLine, Field, Group, Heading, Hint, Label, Small, State, Title, colors } from "./ui";

type Model = components["schemas"];
type Opinion = Model["Opinion"];

function useSubmit() {
  const { post, refresh } = useApp();
  const action = useAction();
  const last = useRef({ data: "", key: "" });
  function submit(path: string, body: Model["RequestOpinion"] | Model["OpinionAnswer"] | Model["OpinionConsent"] | Model["OpinionSupplement"], done?: (op: Opinion) => void) {
    void action.run(async () => {
      const data = path + JSON.stringify(body);
      if (last.current.data !== data) last.current = { data, key: newKey() };
      const result = await post<Opinion>("/opinions" + path, body, last.current.key);
      refresh();
      done?.(result);
    });
  }
  return { ...action, submit };
}

export function Consult({ patientId, visitId, caseId }: { patientId: string; visitId: string; caseId?: string }) {
  const { t, go } = useApp();
  const chart = useLoad<Chart>(`/doctor/patients/${encodeURIComponent(patientId)}/chart`);
  const doctors = useLoad<Model["Specialist"][]>("/opinions/specialists");
  const [selected, select] = useState("");
  const [visit, setVisit] = useState(visitId);
  const [question, setQuestion] = useState("");
  const [payer, setPayer] = useState<Opinion["payer"]>("clinic");
  const [ids, setIds] = useState<string[]>([]);
  const { submit, busy, error } = useSubmit();
  if (!chart.value || !doctors.value) return <State error={chart.error || doctors.error}/>;
  const doctor = doctors.value.find(d => d.id === selected) ?? doctors.value[0];
  if (!doctor) return <State empty={t("Нет доступных консультантов.", "Кеңес беретін маман жоқ.")}/>;
  const files = chart.value.documents.filter(d => ["upload", "study", "conclusion", "certificate"].includes(d.kind));
  return <>
    <Title>{t("Второе мнение", "Екінші пікір")}</Title>
    <Card>
      <Heading>{chart.value.name}</Heading>
      <Small>{t("Приём", "Қабылдау")}</Small>
      <Group>{chart.value.history.filter(e => !caseId || e.visit_id === visit).map(e =>
        <Choice key={e.visit_id} label={date(e.date) + " · " + e.doctor} active={visit === e.visit_id} onPress={() => setVisit(e.visit_id)} />)}</Group>
      <Small>{t("Консультант", "Кеңесші")}</Small>
      {doctors.value.map(d => <Choice key={d.id} active={d.id === doctor.id} onPress={() => select(d.id)}
        label={d.name + " · " + d.specialty + " · " + d.clinic} />)}
      <Field multiline maxLength={4000} placeholder={t("Что нужно уточнить у специалиста?", "Маманнан не сұрау керек?")} value={question} onChangeText={setQuestion}/>
    </Card>
    <Card>
      <Heading>{t("Материалы", "Құжаттар")} · {ids.length}/5</Heading>
      {!files.length && <Hint>{t("В карте нет доступных документов.", "Картада қолжетімді құжаттар жоқ.")}</Hint>}
      {files.map(d => <Button key={d.id} icon={ids.includes(d.id) ? "check-square" : "square"}
        disabled={!ids.includes(d.id) && ids.length >= 5} tone={ids.includes(d.id) ? "primary" : "secondary"}
        label={d.name + " · " + date(d.date)}
        onPress={() => setIds(ids.includes(d.id) ? ids.filter(i => i !== d.id) : [...ids, d.id])}/>)}
    </Card>
    <Card>
      <Heading>{t("Кто оплачивает", "Кім төлейді")}</Heading>
      <Choice label={t("Клиника · входит в приём", "Емхана · қабылдауға кіреді")} active={payer === "clinic"} onPress={() => setPayer("clinic")} />
      <Choice label={t("Пациент · письменное заключение", "Пациент · жазбаша қорытынды") + " · " + money(doctor.fee, t)} active={payer === "patient"} onPress={() => setPayer("patient")} />
      <Hint>{t("Специалист получит вопрос и файлы только с согласия пациента.", "Маман сұрақ пен файлдарды пациент келіссе ғана алады.")}</Hint>
      <ErrorLine text={error}/>
      <Button label={t("Отправить пациенту на согласование", "Пациенттің келісімін сұрау")} disabled={busy || !question.trim() || !ids.length}
        onPress={() => submit("", { visit_id: visit, case_id: caseId, specialist_id: doctor.id, payer, question, document_ids: ids }, op => go({ name: "thread", id: op.case_id }))}/>
    </Card>
  </>;
}

export function Opinions({ caseId }: { caseId?: string }) {
  const { t, features, go } = useApp();
  const data = useLoad<Opinion[]>("/opinions");
  const items = data.value?.filter(op => !caseId || op.case_id === caseId);
  if (caseId && !items?.length) return <ErrorLine text={data.error}/>;
  return <>
    {!caseId && <Title>{t("Второе мнение", "Екінші пікір")}</Title>}
    {!items ? <State error={data.error}/> : !items.length ? <>
      <State empty={t("Запросов пока нет.", "Әзірге сұраулар жоқ.")}/>
      {features.includes("chart") && <Button icon="calendar" label={t("Выбрать пациента в расписании", "Кестеден пациентті таңдау")} onPress={() => go({ name: "schedule" })}/>}
    </> : items.map(op => <OpinionCard key={op.id + op.version} op={op} inline={!!caseId}/>)}
  </>;
}

function OpinionCard({ op, inline }: { op: Opinion; inline: boolean }) {
  const { t, role, features, go, branchId, clinicId } = useApp();
  const { submit, busy, error } = useSubmit();
  const { open, error: fileError } = useOpenDocument();
  const patient = role === "patient";
  const reviewer = features.includes("opinions");
  const [kind, setKind] = useState<Model["OpinionAnswer"]["kind"]>("conclusion");
  const [text, setText] = useState("");
  const [docs, setDocs] = useState<Document[]>([]);
  const labels = {
    pending: t("Ждём согласия", "Келісім күтілуде"), declined: t("Пациент отказался", "Пациент бас тартты"),
    review: t("У специалиста", "Маманда"), conclusion: t("Заключение", "Қорытынды"),
    in_person: t("Рекомендован очный приём", "Көзбе-көз қабылдау ұсынылды"),
    more_data: t("Нужны данные", "Деректер қажет"), supplement: t("Ответ пациента", "Пациенттің жауабы"),
  };
  const d = op.specialist;
  const path = "/" + encodeURIComponent(op.id);
  const active = op.status === "review" || op.status === "more_data";
  const fee = money(op.patient_fee, t);
  return <Card>
    <Badge tone={op.status === "pending" || op.status === "more_data" ? "amber" : "purple"}>{t("Второе мнение", "Екінші пікір")} · {labels[op.status]}</Badge>
    <Heading>{reviewer ? op.patient_name : d.name}</Heading>
    <Small>{reviewer ? op.doctor_name + " · " + op.clinic : d.specialty + " · " + d.clinic}</Small>
    <Label>{op.question}</Label>
    {op.files.map(f => reviewer && !active ? <Small key={f.id}>{f.name} · {date(f.date)}</Small> :
      <Button key={f.id} tone="secondary" icon="file" label={f.name + " · " + date(f.date)}
        onPress={() => void open(f.id, undefined, op.id)} />)}
    <ErrorLine text={fileError}/>
    <Small>{op.payer === "clinic" ? t("Оплачивает клиника · для пациента 0 ₸", "Емхана төлейді · пациент үшін 0 ₸") : (op.accepted_at ? t("Оплачено · демо · ", "Төленді · демо · ") : t("Оплачивает пациент · ", "Пациент төлейді · ")) + fee}</Small>
    {op.status === "pending" && <Small>{t(`Ответ в течение ${d.hours} ч после согласия`, `Келісімнен кейін ${d.hours} сағат ішінде жауап беріледі`)}</Small>}
    {active && op.due_at && <Small>{t("Срок ответа", "Жауап мерзімі")} · {when(op.due_at)}</Small>}
    {op.notes?.map((note, i) => <View key={i} style={{backgroundColor: colors.bg, padding: 14, borderRadius: 14, gap: 6}}>
      <Small>{labels[note.kind]} · {when(note.at)}</Small><Label>{note.text}</Label>
    </View>)}
    {patient && op.status === "pending" && <>
      <Hint>{t("При согласии специалист получит вопрос и только указанные файлы.", "Келіссеңіз, маман сұрақ пен көрсетілген файлдарды ғана алады.")}</Hint>
      {op.payer === "patient" && <Small>{t("Демо · деньги не списываются", "Демо · ақша алынбайды")}</Small>}
      <Button disabled={busy} label={op.payer === "patient" ? t("Согласиться и оплатить ", "Келісу және төлеу ") + fee : t("Согласиться и передать", "Келісіп жіберу")}
        onPress={() => submit(path + "/consent", { accept: true, accepted_fee: op.patient_fee })}/>
      <Button tone="quiet" disabled={busy} label={t("Отказаться", "Бас тарту")} onPress={() => submit(path + "/consent", { accept: false })}/>
    </>}
    {reviewer && op.status === "review" && <>
      <Group>{(["conclusion", "more_data", "in_person"] as const).map(k => <Choice key={k} active={kind === k} label={labels[k]} onPress={() => setKind(k)}/>)}</Group>
      <Field multiline maxLength={4000} value={text} onChangeText={setText} placeholder={t("Напишите ответ", "Жауап жазыңыз")}/>
      <Button disabled={busy || !text.trim()} label={t("Отправить ответ", "Жауап жіберу")} onPress={() => submit(path + "/answer", { kind, text, version: op.version })}/>
    </>}
    {patient && op.status === "more_data" && <>
      <Field multiline maxLength={4000} value={text} onChangeText={setText} placeholder={t("Ответ специалисту", "Маманға жауап")}/>
      <Attachments branchId={branchId} clinicId={clinicId} value={docs} onChange={setDocs}
        allowed={["upload","study","conclusion","certificate"]} exclude={op.files.map(f => f.id)}/>
      <Button disabled={busy || !text.trim()} label={t("Передать данные специалисту", "Маманға деректерді жіберу")}
        onPress={() => submit(path + "/supplement", { text, version: op.version, document_ids: docs.map(d => d.id) })}/>
    </>}
    <ErrorLine text={error}/>
    {!reviewer && !inline && <Button tone="secondary" icon="message-circle" label={t("Обсудить в обращении", "Өтініште талқылау")} onPress={() => go({ name: "thread", id: op.case_id })}/>}
    {!patient && features.includes("care") && (op.status === "conclusion" || op.status === "in_person") &&
      <Button tone="secondary" icon="edit" label={t("Перейти к назначениям", "Тағайындауларға өту")} onPress={() => go({ name: "stage3" })}/>}
  </Card>;
}
