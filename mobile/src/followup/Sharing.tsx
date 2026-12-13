import React, { useEffect, useState } from "react";
import { View } from "react-native";
import QRCode from "react-native-qrcode-svg";
import { feedback, useApp } from "./context";
import { date, when } from "./format";
import { ApiError } from "./http";
import { PrivateImage } from "./PrivateImage";
import { QRScanner } from "./QRScanner";
import { type Models, Divider, useFetch, useSend } from "./stages/common";
import type { Document } from "./types";
import {
  Badge, Button, Card, Choice, ErrorLine, Field, Group, Heading, Hint, IconButton,
  Label, ListLink, Row, Small, State, colors,
} from "./ui";

type Share = Models["DocumentShare"];
type Receipt = Models["IssuedShare"];
type Recipient = Models["ShareRecipient"];
const patientPath = "/patient/document-shares";
const doctorPath = "/doctor/document-shares";
const live = (s: Share) => s.status === "pending" || s.status === "active";

function useShares(path: string) {
  const state = useFetch<Share[]>(path);
  const { value, reload } = state;
  const watching = value?.some(live);
  useEffect(() => {
    if (!watching) return;
    const timer = setInterval(reload, 5000);
    return () => clearInterval(timer);
  }, [watching, reload]);
  return state;
}

function NewShare({ documents, onCancel, onIssue }: {
  documents: Document[]; onCancel: () => void; onIssue: (result: Receipt) => void;
}) {
  const { t, clinic } = useApp();
  const [selected, select] = useState<string>();
  const [second, setSecond] = useState<string>();
  const doc = documents.find(d => d.id === selected);
  const recipients = useFetch<Recipient[]>(doc ? "/patient/share-recipients" : undefined);
  const [target, setTarget] = useState<Recipient>();
  const [minutes, setMinutes] = useState<Models["CreateShare"]["minutes"]>(30);
  const [search, setSearch] = useState("");
  const { send, error, busy } = useSend();
  const options = documents.filter(d => !d.media_type.startsWith("video/") &&
    (d.name + " " + date(d.date)).toLowerCase().includes(search.trim().toLowerCase()));
  async function issue() {
    if (!doc || !target) return;
    const result = await send<Receipt>(patientPath, {
      document_id: doc.id, second_document_id: second, doctor_id: target.doctor_id, branch_id: target.branch_id, minutes,
    } satisfies Models["CreateShare"]);
    if (result) onIssue(result);
  }
  return <Card>
    <Row style={{ justifyContent: "space-between" }}>
      <Heading>{t("Доступ по QR", "QR арқылы рұқсат")}</Heading>
      <IconButton label={t("Закрыть", "Жабу")} icon="x" onPress={onCancel} />
    </Row>
    {!doc ? <>
      <Small>{t("Выберите первый документ из клиники", "Бірінші құжатты таңдаңыз")} «{clinic}»</Small>
      <Field placeholder={t("Название или дата", "Атауы немесе күні")} value={search} onChangeText={setSearch} />
      {!options.length && <Small>{t("Подходящих документов нет.", "Сәйкес құжаттар жоқ.")}</Small>}
      {options.map(d => <ListLink key={d.id} label={d.name} icon={d.kind === "ultrasound" ? "activity" : "file-text"}
        sub={date(d.date)} onPress={() => select(d.id)} />)}
    </> : <>
      <ListLink icon="file" label={doc.name} sub={date(doc.date) + " · " + clinic} onPress={() => { select(undefined); setSecond(undefined); }} />
      <Small>{t("Второй документ по желанию", "Қаласаңыз, екінші құжатты таңдаңыз")}</Small>
      {documents.filter(d => d.id !== doc.id && !d.media_type.startsWith("video/")).map(d =>
        <ListLink key={d.id} label={d.name} sub={date(d.date)} icon={second === d.id ? "check-circle" : "circle"}
          onPress={() => setSecond(second === d.id ? undefined : d.id)} />)}
      <Divider />
      <Small>{t("Получатель", "Алушы")}</Small>
      {!recipients.value ? <State error={recipients.error} /> :
        !recipients.value.length ? <Small>{t("Нет доступных врачей.", "Қолжетімді дәрігерлер жоқ.")}</Small> :
        recipients.value.map(r => <ListLink key={r.branch_id + r.doctor_id}
          icon={target?.doctor_id === r.doctor_id && target.branch_id === r.branch_id ? "check-circle" : "circle"}
          label={r.doctor + " · " + r.specialty} sub={r.clinic + " · " + r.branch} onPress={() => setTarget(r)} />)}
      <Divider />
      <Small>{t("Доступ с момента создания кода", "Код жасалған сәттен бастап рұқсат")}</Small>
      <Group>{([15, 30, 60] as const).map(n => <Choice key={n} active={minutes === n}
        label={n + t(" мин", " мин")} onPress={() => setMinutes(n)} />)}</Group>
      <Hint>{t("Только выбранный врач сможет открыть выбранные файлы. Вы можете отозвать доступ в любое время.",
        "Таңдалған файлдарды тек таңдалған дәрігер аша алады. Рұқсатты кез келген уақытта қайтарып алуға болады.")}</Hint>
      <ErrorLine text={error} />
      <Button icon="grid" disabled={!target || busy} label={t("Создать одноразовый QR", "Бір реттік QR жасау")} onPress={() => void issue()} />
    </>}
  </Card>;
}

function ShareHistory({ share, token, onChange }: { share: Share; token?: string; onChange: () => void }) {
  const { t } = useApp();
  const { send, busy, error } = useSend();
  const [code, setCode] = useState(false);
  const state = {
    pending: t("Ожидает сканирования", "Сканерлеу күтілуде"),
    active: t("Доступ открыт", "Рұқсат берілді"),
    expired: t("Срок истёк", "Мерзімі аяқталды"),
    revoked: t("Доступ отозван", "Рұқсат қайтарылды"),
  };
  const r = share.recipient;
  async function revoke() {
    const result = await send<Share>(patientPath + "/" + encodeURIComponent(share.id) + "/revoke", undefined);
    if (result) onChange();
  }
  return <Card>
    <Badge tone={live(share) ? "green" : "grey"}>{state[share.status]}</Badge>
    <Heading>{share.name}</Heading>
    <Small>{date(share.date)} · {share.clinic}</Small>
    <Label>{r.doctor} · {r.specialty}</Label>
    <Small>{r.clinic} · {r.branch}</Small>
    {token && share.status === "pending" && <>
      <View style={{ alignItems: "center", paddingVertical: 12 }}>
        <QRCode value={token} size={186} quietZone={14} color={colors.ink} />
      </View>
      <Hint>{t("Покажите QR врачу для сканирования в MyDoc.", "MyDoc арқылы сканерлеу үшін QR кодын дәрігерге көрсетіңіз.")}</Hint>
      {code ? <Label selectable style={{ textAlign: "center", fontWeight: "600" }}>{token}</Label>
        : <Button tone="quiet" label={t("Показать код для ввода", "Енгізу кодын көрсету")} onPress={() => setCode(true)} />}
    </>}
    <Divider />
    <Small>{share.revoked_at ? t("Отозван", "Қайтарылды") + " · " + when(share.revoked_at)
      : t("Доступ до ", "Рұқсат мерзімі ") + when(share.expires_at)}</Small>
    {share.opened_at ? <Label style={{ color: colors.primary }}>
      {t("Документ открыт", "Құжат ашылды")} · {when(share.opened_at)}
    </Label> : <Small>{t("Файл ещё не открывали", "Файл әлі ашылған жоқ")}</Small>}
    {share.second && <>
      <Heading>{share.second.name}</Heading>
      <Small>{date(share.second.date)} · {share.second.opened_at
        ? t("Открыт ", "Ашылды ") + when(share.second.opened_at)
        : t("Файл ещё не открывали", "Файл әлі ашылған жоқ")}</Small>
    </>}
    <ErrorLine text={error} />
    {live(share) && <Button tone="secondary" icon="lock" disabled={busy} label={t("Отозвать доступ", "Рұқсатты қайтару")} onPress={() => void revoke()} />}
  </Card>;
}

export function PatientSharing({ documents }: { documents: Document[] }) {
  const { t } = useApp();
  const [creating, setCreating] = useState(false);
  const [issued, setIssued] = useState<Receipt>();
  const [archive, setArchive] = useState(false);
  const shares = useShares(patientPath);
  const items = shares.value ?? [];
  const closed = items.filter(s => !live(s));
  useEffect(() => {
    if (issued && items.some(s => s.id === issued.share.id && s.status !== "pending")) setIssued(undefined);
  }, [issued, shares.value]);
  return <>
    {creating ? <NewShare documents={documents} onCancel={() => setCreating(false)} onIssue={receipt => {
      setCreating(false);
      setIssued(receipt);
      shares.reload();
    }} /> : <Button tone="secondary" icon="grid" label={t("Передать документ по QR", "Құжатты QR арқылы беру")} onPress={() => setCreating(true)} />}
    {shares.error && <State error={shares.error} />}
    {items.filter(live).map(s => <ShareHistory key={s.id} share={s} onChange={shares.reload}
      token={s.id === issued?.share.id ? issued.token : undefined} />)}
    {!!closed.length && <>
      <Button tone="quiet" icon="clock" label={archive ? t("Скрыть историю доступа", "Рұқсат тарихын жасыру")
        : t("История доступа", "Рұқсат тарихы") + " · " + closed.length} onPress={() => setArchive(!archive)} />
      {archive && closed.map(s => <ShareHistory key={s.id} share={s} onChange={shares.reload} />)}
    </>}
  </>;
}

function SharedPreview({ share, id, index }: { share: Models["SharedFile"]; id: string; index: number }) {
  const { raw, t, revision } = useApp();
  const [page, setPage] = useState(1);
  const [pages, setPages] = useState(1);
  const [plain, setPlain] = useState<{ text?: string; error?: string }>({});
  const path = doctorPath + "/" + encodeURIComponent(id) + "/content?index=" + index;
  useEffect(() => {
    if (share.media_type !== "text/plain") return;
    let valid = true;
    raw(path).then(r => r.text()).then(text => { if (valid) setPlain({ text }) })
      .catch(e => { if (valid) setPlain({ error: feedback(e, t) }) });
    return () => { valid = false; };
  }, [path, raw, t, revision, share.media_type]);
  if (share.media_type === "text/plain") return plain.text ? <Label>{plain.text}</Label> : <State error={plain.error} />;
  return <>
    <PrivateImage path={path + "&page=" + page} onPages={setPages} />
    {pages > 1 && <Row style={{ justifyContent: "space-between" }}>
      <Button tone="secondary" label={t("Назад", "Артқа")} disabled={page <= 1} onPress={() => setPage(page - 1)} />
      <Label>{page} / {pages}</Label>
      <Button tone="secondary" label={t("Далее", "Әрі қарай")} disabled={page >= pages} onPress={() => setPage(page + 1)} />
    </Row>}
  </>;
}

export function DoctorSharing() {
  const { t, post } = useApp();
  const shares = useShares(doctorPath);
  const [scan, setScan] = useState(false);
  const [manual, setManual] = useState(false);
  const [code, setCode] = useState("");
  const [opened, setOpened] = useState<string>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const claiming = React.useRef(false);
  function fallback() {
    setScan(false);
    setManual(true);
    setError(t("Камера недоступна. Введите код с экрана пациента.", "Камера қолжетімсіз. Пациент экранындағы кодты енгізіңіз."));
  }
  function camera() {
    setError("");
    setManual(false);
    setScan(true);
  }
  async function claim(data: string) {
    if (claiming.current) return;
    setScan(false);
    const token = data.trim().toUpperCase();
    if (!/^MD1-[A-Z2-7]{24}$/.test(token)) {
      setError(t("Проверьте код документа MyDoc.", "MyDoc құжатының кодын тексеріңіз."));
      return;
    }
    claiming.current = true;
    setBusy(true);
    setError("");
    try {
      const result = await post<Share>(doctorPath + "/claim", { token });
      setCode("");
      setManual(false);
      setOpened(result.id);
    } catch (e) {
      setError(e instanceof ApiError && e.status === 403
        ? t("Проверьте получателя и срок. Каждый QR можно активировать только один раз.",
          "Алушы мен мерзімді тексеріңіз. Әр QR кодын тек бір рет қолдануға болады.") : feedback(e, t));
    } finally {
      claiming.current = false;
      setBusy(false);
      shares.reload();
    }
  }
  return <>
    <Card>
      <Heading>{t("Документы по QR", "QR арқылы берілген құжаттар")}</Heading>
      {scan ? <>
        <QRScanner onError={fallback} onScan={data => void claim(data)} />
        <Button label={t("Закрыть камеру", "Камераны жабу")} tone="secondary" onPress={() => setScan(false)} />
      </> : <Button label={t("Сканировать QR пациента", "Пациенттің QR кодын сканерлеу")} icon="camera" disabled={busy} onPress={camera} />}
      {!scan && (manual ? <>
        <Field placeholder={t("Код с экрана пациента", "Пациент экранындағы код")} autoCapitalize="characters" autoCorrect={false}
          maxLength={32} value={code} onChangeText={setCode} onSubmitEditing={() => void claim(code)} />
        <Button label={t("Получить доступ", "Рұқсат алу")} disabled={busy || !code.trim()} tone="secondary" onPress={() => void claim(code)} />
      </> : <Button label={t("Ввести код вручную", "Кодты қолмен енгізу")} tone="quiet" onPress={() => setManual(true)} />)}
      <ErrorLine text={error} />
      {!shares.value?.length && !shares.error && <Small>{t("Здесь появятся документы, к которым пациент открыл вам доступ.",
        "Пациент рұқсат берген құжаттар осында көрсетіледі.")}</Small>}
    </Card>
    {shares.error && <State error={shares.error} />}
    {shares.value?.map(s => <Card key={s.id}>
      <Badge>{t("До ", "Мерзімі ") + when(s.expires_at)}</Badge>
      <Small>{s.patient_name} · {s.clinic}</Small>
      {[s, s.second].map((file, index) => {
        if (!file) return null;
        const key = index === 0 ? s.id : s.id + "-second";
        return <View key={key} style={{ gap: 8 }}>
          <Heading>{file.name}</Heading>
          <Small>{date(file.date)}</Small>
          {opened === key && <SharedPreview share={file} id={s.id} index={index} />}
          <Button label={opened === key ? t("Скрыть документ", "Құжатты жасыру") : t("Открыть документ", "Құжатты ашу")}
            icon="file" tone="secondary" onPress={() => setOpened(opened === key ? undefined : key)} />
        </View>;
      })}
    </Card>)}
  </>;
}
