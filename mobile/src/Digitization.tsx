import React, { useState } from "react";
import { Modal, Platform, ScrollView, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import * as ImagePicker from "expo-image-picker";
import { newKey } from "./api";
import { useAction, useApp, useLoad } from "./context";
import { readFile, selectFiles, type SourceFile } from "./filePicker";
import { date } from "./format";
import { PrivateImage } from "./PrivateImage";
import { timeline, studyDate, type Digitization, type Measurement } from "./timeline";
import type { Document, Entry } from "./types";
import { Badge, Button, Card, Choice, ErrorLine, Field, Group, Heading, Hint, Label, ListLink, Row, Small, State, colors } from "./ui";

const patientPath = "/patient/digitizations";
const resource = (id: string) => patientPath + "/" + encodeURIComponent(id);

function ImportDocuments({ onImported }: { onImported: () => void }) {
  const { t, post, upload, refresh, branch } = useApp();
  const { run, busy, error, setError } = useAction();
  const [pending, setPending] = useState<SourceFile[]>([]);
  const [progress, setProgress] = useState("");
  const [permissionDenied, setPermissionDenied] = useState(false);
  async function process(files: SourceFile[]) {
    if (!files.length) return;
    for (let index = 0; index < files.length; index++) {
      setPending(files.slice(index));
      setProgress(t("Распознаём", "Танудамыз") + " " + (index + 1) + " / " + files.length);
      const file = await readFile(files[index]);
      const original = await upload<Document>(file.bytes, file.key);
      await post<Digitization>(resource(original.id));
      refresh();
      onImported();
    }
    setPending([]);
    setProgress(t("Добавлено в историю. Сверьте данные с оригиналом.", "Тарихқа қосылды. Деректерді түпнұсқамен салыстырыңыз."));
  }
  const choose = (camera: boolean) => run(async () => {
    setPermissionDenied(false);
    setProgress("");
    if (!camera) return process(await selectFiles(true));
    if (Platform.OS !== "web" && !(await ImagePicker.requestCameraPermissionsAsync()).granted) {
      setPermissionDenied(true);
      return;
    }
    const response = await ImagePicker.launchCameraAsync({ mediaTypes: ["images"], quality: 0.9 });
    if (!response.canceled) {
      const asset = response.assets[0];
      await process([{ ...asset, key: newKey(), size: asset.fileSize, name: asset.fileName ?? "photo" }]);
    }
  });

  return <Card>
    <Heading>{t("Старые анализы и выписки", "Бұрынғы талдаулар мен үзінділер")}</Heading>
    <Small>{t(`Снимок или PDF попадёт в карту филиала «${branch}». Его увидит лечащий врач. До 10 МиБ на файл.`,
      `Фото немесе PDF «${branch}» филиалының картасына қосылады. Оны емдеуші дәрігер көреді. Әр файл 10 МиБ дейін.`)}</Small>
    {pending.length === 0 && <Group>
      <Button icon="upload" label={t("Выбрать файлы", "Файлдарды таңдау")} disabled={busy} onPress={() => void choose(false)} />
      <Button icon="camera" tone="secondary" label={t("Снять", "Түсіру")} disabled={busy} onPress={() => void choose(true)} />
    </Group>}
    {permissionDenied && <Hint>{t("Разрешите доступ к камере в настройках или выберите файл.", "Баптаулардан камераға рұқсат беріңіз немесе файлды таңдаңыз.")}</Hint>}
    {progress && !error ? <Small accessibilityLiveRegion="polite">{progress}</Small> : null}
    <ErrorLine text={error} />
    {pending.length > 0 && !busy && <Group>
      <Button label={t("Повторить", "Қайталау")} onPress={() => void run(() => process(pending))} />
      <Button tone="quiet" label={t("Пропустить", "Өткізу")} onPress={() => {
        setError(""); setProgress(""); setPending([]);
        if (pending.length > 1) void run(() => process(pending.slice(1)));
      }} />
    </Group>}
  </Card>;
}

function Review({ row, close }: { row: Digitization; close: () => void }) {
  const { t, patch, refresh } = useApp();
  const { run, busy, error, setError } = useAction();
  const [name, setName] = useState(row.name ?? "");
  const [clinic, setClinic] = useState(row.clinic ?? "");
  const [day, setDay] = useState(row.study_date ? date(row.study_date) : "");
  const [results, setResults] = useState(row.results);
  const update = (index: number, patch: Partial<Measurement>) =>
    setResults(results.map((r, i) => index === i ? { ...r, ...patch } : r));
  const submit = () => run(async () => {
    const study_date = studyDate(day);
    if (!study_date) {
      setError(t("Укажите дату в формате ДД.ММ.ГГГГ.", "Күнді КК.АА.ЖЖЖЖ түрінде енгізіңіз."));
      return;
    }
    if (results.some(r => !r.label.trim() || !r.value.trim() || r.page < 1 || r.page > row.page_count)) {
      setError(t("Проверьте название, результат и страницу каждого показателя.", "Әр көрсеткіштің атауын, нәтижесін және бетін тексеріңіз."));
      return;
    }
    await patch(resource(row.document_id), { name, clinic, study_date, results });
    refresh();
    close();
  });
  return <View style={{ gap: 9 }}>
    <Label>{t("Название документа", "Құжат атауы")}</Label>
    <Field value={name} maxLength={160} onChangeText={setName} placeholder={t("Анализ, УЗИ, выписка", "Талдау, УДЗ, үзінді")} />
    <Label>{t("Дата на документе", "Құжаттағы күн")}</Label>
    <Field value={day} onChangeText={setDay} placeholder={t("ДД.ММ.ГГГГ", "КК.АА.ЖЖЖЖ")} maxLength={10} />
    <Label>{t("Клиника", "Емхана")}</Label>
    <Field value={clinic} maxLength={160} onChangeText={setClinic} placeholder={t("Название клиники", "Емхана атауы")} />
    {results.map((r, index) => <View key={index} style={{ gap: 8, paddingTop: 8, borderTopWidth: 1, borderColor: colors.line }}>
      <Field value={r.label} maxLength={160} onChangeText={label => update(index, { label })} placeholder={t("Показатель", "Көрсеткіш")} />
      <Row>
        <Field style={{ flex: 1 }} value={r.value} maxLength={160} onChangeText={value => update(index, { value })} placeholder={t("Значение", "Мәні")} />
        <Field style={{ flex: 1 }} value={r.unit} maxLength={40} onChangeText={unit => update(index, { unit })} placeholder={t("Ед. изм.", "Өлшем")} />
      </Row>
      {row.page_count > 1 && <Row>
        <Small>{t("Страница", "Бет")}</Small>
        <Field keyboardType="number-pad" value={r.page ? String(r.page) : ""} maxLength={8} placeholder="1"
          onChangeText={page => update(index, { page: Number(page.replace(/\D/g, "")) })} />
        <Small>/ {row.page_count}</Small>
      </Row>}
      <Button tone="quiet" icon="minus-circle" label={t("Убрать показатель", "Көрсеткішті алып тастау")}
        onPress={() => setResults(results.filter((_, i) => i !== index))} />
    </View>)}
    {results.length < 100 && <Button tone="secondary" icon="plus" label={t("Добавить показатель", "Көрсеткішті қосу")}
      onPress={() => setResults([...results, { label: "", value: "", unit: "", page: 1 }])} />}
    <ErrorLine text={error} />
    <Button label={t("Подтвердить данные", "Деректерді растау")} icon="check" disabled={busy || !name.trim() || !clinic.trim()} onPress={() => void submit()} />
    <Button tone="quiet" label={t("Отмена", "Болдырмау")} disabled={busy} onPress={close} />
  </View>;
}

function ArchiveCard({ row, path, original }: { row: Digitization; path: string; original: React.ReactNode }) {
  const { t, role } = useApp();
  const [editing, setEditing] = useState(false);
  const [page, setPage] = useState(0);
  const fields = {
    study_date: t("дату", "күнін"), clinic: t("клинику", "емханасын"),
    name: t("название", "атауын"), results: t("результаты", "нәтижелерін"),
    partial: "", unreadable: "",
  };
  const uncertain = row.check.map(key => fields[key]).filter(Boolean).join(", ");
  return <Card>
    <Group>
      <Badge tone="purple">{row.study_date ? date(row.study_date) : t("Нет даты", "Күні жоқ")}</Badge>
      <Small>{row.clinic || t("Клиника не указана", "Емхана көрсетілмеген")}</Small>
    </Group>
    <Heading>{row.name ?? t("Документ пациента", "Пациент құжаты")}</Heading>
    {row.duplicate_of && <Badge tone="amber">{t("Возможный дубликат", "Ықтимал қайталанған құжат")}</Badge>}
    <Small style={{ color: row.reviewed ? colors.primary : colors.amber }}>
      {row.reviewed ? t("Проверено пациентом", "Пациент тексерді") :
        row.check.includes("unreadable") ? t("Текст не распознан. Заполните поля по оригиналу.", "Мәтін танылмады. Түпнұсқаға қарап толтырыңыз.") :
        row.check.includes("partial") ? t("Распознана часть документа. Проверьте все страницы.", "Құжат ішінара танылды. Барлық бетті тексеріңіз.") :
        uncertain ? t(`Сверьте с оригиналом ${uncertain}.`, `Түпнұсқамен салыстырыңыз — ${uncertain}.`) :
        t("Данные ещё не проверены пациентом", "Пациент деректерді әлі тексермеген")}
    </Small>
    {row.results.map((r, i) => <ListLink key={i} label={`${r.label} · ${r.value} ${r.unit}`.trim()}
      sub={t(`Открыть страницу ${r.page}`, `${r.page}-бетті ашу`)} onPress={() => setPage(r.page)} />)}
    <Group>
      <Button icon="book-open" tone="secondary" label={t("Оригинал", "Түпнұсқа")} onPress={() => setPage(1)} />
      {role === "patient" && !editing && <Button icon="edit-2" tone="quiet"
        label={row.reviewed ? t("Исправить", "Түзету") : t("Проверить", "Тексеру")} onPress={() => setEditing(true)} />}
    </Group>
    {page > 0 && <Modal visible animationType="fade" onRequestClose={() => setPage(0)}>
      <SafeAreaView style={{ flex: 1, backgroundColor: colors.bg }}>
        <Row style={{ padding: 14, justifyContent: "space-between" }}>
          <Heading numberOfLines={2}>{row.name || t("Оригинал", "Түпнұсқа")}</Heading>
          <Button icon="x" tone="quiet" label={t("Закрыть", "Жабу")} onPress={() => setPage(0)} />
        </Row>
        <ScrollView key={page} contentContainerStyle={{ padding: 12, gap: 12 }}>
          <PrivateImage path={path + "/" + encodeURIComponent(row.document_id) + "/pages/" + page} />
          {original}
        </ScrollView>
        <Row style={{ padding: 12, justifyContent: "space-between" }}>
          <Button icon="chevron-left" label={t("Назад", "Артқа")} tone="quiet" disabled={page === 1} onPress={() => setPage(page - 1)} />
          <Small>{page} / {row.page_count}</Small>
          <Button icon="chevron-right" label={t("Далее", "Келесі")} tone="quiet" disabled={page === row.page_count} onPress={() => setPage(page + 1)} />
        </Row>
      </SafeAreaView>
    </Modal>}
    {editing && <Review row={row} close={() => setEditing(false)} />}
  </Card>;
}

type Props = {
  entries: Entry[];
  patientId?: string;
  renderVisit: (entry: Entry) => React.ReactNode;
  renderOriginal: (documentId: string) => React.ReactNode;
};

export function Timeline({ entries, patientId, renderVisit, renderOriginal }: Props) {
  const { t, role, features } = useApp();
  const path = patientId ? `/doctor/patients/${encodeURIComponent(patientId)}/digitizations` : patientPath;
  const enabled = role === "doctor" || features.includes("documents");
  const records = useLoad<Digitization[]>(enabled ? path : undefined);
  const [pendingOnly, setPendingOnly] = useState(false);
  const rows = timeline(entries, records.value ?? []);
  const pending = records.value?.filter(row => !row.reviewed).length ?? 0;
  const filter = pendingOnly && pending > 0;
  return <>
    {enabled && role === "patient" && <ImportDocuments onImported={() => setPendingOnly(false)} />}
    {records.error && <State error={records.error} />}
    {pending > 0 && <Group>
      <Choice active={!filter} label={t("Вся история", "Барлық тарих")} onPress={() => setPendingOnly(false)} />
      <Choice active={filter} label={t(`Проверить · ${pending}`, `Тексеру · ${pending}`)} onPress={() => setPendingOnly(true)} />
    </Group>}
    {!rows.length && !records.error && <State empty={!enabled || records.value ? t("История пуста.", "Тарих бос.") : undefined} />}
    {rows.map(item => "record" in item
      ? (!filter || !item.record.reviewed) && <ArchiveCard key={item.record.document_id} row={item.record} path={path} original={renderOriginal(item.record.document_id)} />
      : !filter && <React.Fragment key={`${item.visit.visit_id}:${item.visit.document_ids[0] ?? ""}`}>{renderVisit(item.visit)}</React.Fragment>)}
  </>;
}
