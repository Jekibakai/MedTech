import { mediaRequest } from "@/api/media";
import { Camera, CameraView } from "expo-camera";
import { File as DeviceFile, Paths } from "expo-file-system";
import { launchImageLibraryAsync } from "expo-image-picker";
import { useFocusEffect } from "expo-router";
import { useCallback, useRef, useState } from "react";
import { ActivityIndicator, Image, Platform, View } from "react-native";

import { ApiError } from "./api";
import { feedback, useApp } from "./context";
import { ReminderForm } from "./ReminderForm";
import { Line, type Models } from "./stages/common";
import type { Task } from "./types";
import { Button, Card, ErrorLine, Group, Heading, Hint, Icon, Label, Row, Small, colors } from "./ui";

type Result = Models["DrugResult"];
type Photo = { uri: string; base64?: string | null; fileSize?: number };

const limit = 10 * 1024 * 1024;

function webPhotoBytes(source: string) {
  // CameraView returns a data URL. Decode it locally without relaxing connect-src.
  const encoded = source.startsWith("data:") ? source.slice(source.indexOf(",") + 1) : source;
  if (encoded.length > 4 * Math.ceil(limit / 3)) throw new ApiError(413, "size");
  const binary = atob(encoded);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
  return bytes;
}

async function readPhoto(photo: Photo) {
  const native = Platform.OS === "web" ? null : new DeviceFile(photo.uri);
  try {
    if ((photo.fileSize ?? native?.size ?? 0) > limit) throw new ApiError(413, "size");
    const bytes = native ? await native.bytes() : webPhotoBytes(photo.base64 ?? photo.uri);
    if (bytes.length > limit) throw new ApiError(413, "size");
    const type = bytes[0] === 255 && bytes[1] === 216 ? "image/jpeg"
      : bytes[0] === 137 && bytes[1] === 80 ? "image/png" : "";
    if (!type) throw new ApiError(415, "format");
    const base64 = native ? await native.base64() : photo.base64 ?? photo.uri;
    const preview = base64.startsWith("data:") ? base64 : "data:" + type + ";base64," + base64;
    return { bytes, type, preview };
  } finally {
    // Только временные копии Expo. Оригинал в галерее не затрагиваем.
    if (native && native.uri.startsWith(Paths.cache.uri.replace(/\/?$/, "/")) && native.exists) native.delete();
    if (!native && photo.uri.startsWith("blob:")) URL.revokeObjectURL(photo.uri);
  }
}

export function DrugScanner({ task }: { task: Task }) {
  const { t, kk, features, branchId, raw } = useApp();
  const camera = useRef<CameraView>(null);
  const [open, setOpen] = useState(false);
  const [shooting, setShooting] = useState(false);
  const [ready, setReady] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<{ photo: string; data: Result }>();
  const revision = useRef(0);
  const close = useCallback(() => {
    revision.current++;
    setResult(undefined);
    setOpen(false);
    setShooting(false);
    setReady(false);
    setBusy(false);
    setError("");
  }, []);
  useFocusEffect(useCallback(() => close, [close]));
  if (!features.includes("drug_scan") || !task.drug || !task.is_current || branchId !== task.branch_id) return null;

  const cameraError = () => {
    setShooting(false);
    setError(t("Камера недоступна. Разрешите доступ или выберите снимок из галереи.",
      "Камера қолжетімсіз. Рұқсат беріңіз немесе галереядан фото таңдаңыз."));
  };
  async function start() {
    const id = revision.current;
    setError("");
    setReady(false);
    try {
      const access = await Camera.requestCameraPermissionsAsync();
      if (id === revision.current) {
        if (access.granted) setShooting(true);
        else cameraError();
      }
    } catch { if (id === revision.current) cameraError(); }
  }
  async function check(useCamera: boolean) {
    const id = ++revision.current;
    setBusy(true);
    setError("");
    try {
      const shot = useCamera ? await camera.current?.takePictureAsync({ quality: 0.85, imageType: "jpg" })
        : (await launchImageLibraryAsync({ mediaTypes: ["images"], quality: 0.9, base64: Platform.OS === "web" })).assets?.[0];
      if (!shot) return;
      const photo = await readPhoto(shot);
      if (id !== revision.current) return;
      setShooting(false);
      const response = await raw("/patient/prescriptions/" + encodeURIComponent(task.id) + "/scan", mediaRequest("photo", photo.bytes, photo.type, kk ? "kk" : "ru"));
      const data: Result = await response.json();
      if (id === revision.current) setResult({ photo: photo.preview, data });
    } catch (e) {
      if (id !== revision.current) return;
      const status = e instanceof ApiError ? e.status : undefined;
      setError(status === 413 || status === 415
        ? t("Выберите JPEG или PNG до 10 МиБ.", "10 МиБ дейінгі JPEG немесе PNG таңдаңыз.")
        : status === 422 ? t("Не удалось прочитать. Переснимите упаковку при хорошем свете.",
          "Оқу мүмкін болмады. Қаптаманы жарық жерде қайта түсіріңіз.")
        : status === 503 ? t("Распознавание временно недоступно. Сверьтесь с врачом или фармацевтом.",
          "Тану уақытша қолжетімсіз. Дәрігерден немесе фармацевтен нақтылаңыз.")
        : status === 429 ? t("Повторите через минуту.", "Бір минуттан кейін қайталаңыз.")
        : status !== undefined ? feedback(e, t) : t("Не удалось открыть фото.", "Фотоны ашу мүмкін болмады."));
    } finally {
      if (id === revision.current) setBusy(false);
    }
  }

  if (!open) return <Button icon="camera" label={t("Проверить лекарство", "Дәріні тексеру")} onPress={() => setOpen(true)} />;
  const card = task.drug;
  return <View style={{ gap: 12 }}>
    <Heading>{card.inn} · {card.strength}</Heading>
    <Small>{[card.form, card.release, card.regimen, card.notes].filter(Boolean).join(" · ")}</Small>
    {result ? <>
      <Image source={{ uri: result.photo }} accessibilityLabel={t("Фото упаковки", "Қаптама фотосы")}
        resizeMode="contain" style={{ width: "100%", height: 160, backgroundColor: colors.bg, borderRadius: 12 }} />
      <ScanResult task={task} data={result.data} close={close} />
      <Button label={t("Проверить другую упаковку", "Басқа қаптаманы тексеру")} tone="secondary"
        icon="repeat" onPress={() => setResult(undefined)} />
    </> : <>
      <Hint>{t("Снимите одну упаковку при хорошем свете. Покажите состав, дозировку и срок годности. В кадре не должно быть личных данных.",
        "Бір қаптаманы жақсы жарықта түсіріңіз. Құрамын, дозасын және жарамдылық мерзімін көрсетіңіз. Жеке деректер кадрға түспесін.")}</Hint>
      <Small>{t("Выбранный снимок отправится на распознавание ИИ. MyDoc его не сохраняет.",
        "Таңдалған фото ЖИ арқылы тануға жіберіледі. MyDoc оны сақтамайды.")}</Small>
      {shooting && <View style={{ height: 260, borderRadius: 16, overflow: "hidden", backgroundColor: colors.ink }}>
        <CameraView ref={camera} style={{ flex: 1 }} facing="back" onMountError={cameraError} onCameraReady={() => setReady(true)} />
        <View pointerEvents="none" style={{ position: "absolute", left: "6%", right: "6%", top: 45, bottom: 45,
          borderColor: "#ffffff", borderWidth: 2, borderRadius: 14 }} />
      </View>}
      {busy ? <Row><ActivityIndicator color={colors.primary} /><Label>{t("Проверяем упаковку…", "Қаптаманы тексерудеміз…")}</Label></Row>
        : <Group>
          {shooting ? <Button icon="camera" disabled={!ready} label={t("Снять и проверить", "Түсіріп тексеру")} onPress={() => void check(true)} />
            : <Button icon="camera" label={t("Открыть камеру", "Камераны ашу")} onPress={() => void start()} />}
          <Button icon="image" tone="secondary" label={t("Из галереи", "Галереядан")} onPress={() => void check(false)} />
        </Group>}
      <ErrorLine text={error} />
    </>}
    <Button tone="quiet" label={t("Закрыть проверку", "Тексеруді жабу")} onPress={close} />
  </View>;
}

function ScanResult({ task, data, close }: { task: Task; data: Result; close: () => void }) {
  const { t, go, features, refresh } = useApp();
  const [remind, setRemind] = useState(false);
  const { recognized: read, verdict } = data;
  const [title, fg, bg] = verdict === "match" ? [t("Совпадает", "Сәйкес келеді"), colors.primary, colors.soft]
    : verdict === "clarify" ? [t("Нужно уточнить", "Нақтылау қажет"), colors.amber, colors.amberSoft]
    : [t("Не совпадает", "Сәйкес емес"), colors.danger, colors.dangerSoft];
  const empty = t("Не прочитано", "Оқылмады");
  return <>
    <Card style={{ backgroundColor: bg }}>
      <Row>
        <Icon name={verdict === "match" ? "check-circle" : verdict === "clarify" ? "alert-triangle" : "x-circle"} color={fg} size={26} />
        <Heading style={{ color: fg, fontSize: 22, lineHeight: 28 }}>{title}</Heading>
      </Row>
      <Label>{data.message}</Label>
      {data.reasons.map(reason => <Label key={reason}>• {reason}</Label>)}
    </Card>
    <Hint>{data.disclaimer}</Hint>
    <Heading>{t("На упаковке", "Қаптамада")}</Heading>
    <Line left={t("Название", "Атауы")} right={read.brand || empty} />
    <Line left={t("МНН", "ХПА")} right={read.inn || t("Не указано", "Көрсетілмеген")} />
    <Line left={t("Дозировка", "Дозасы")} right={read.strength || empty} />
    <Line left={t("Форма", "Түрі")} right={read.form || empty} />
    <Line left={t("Выпуск", "Шығарылуы")} right={read.release || (read.confidence.release < 0.7 ? empty : t("Обычный", "Әдеттегі"))} />
    <Line left={t("Годен до", "Жарамдылығы")} right={read.expiry || empty} />
    <Line left={t("Другие вещества", "Басқа заттар")} right={read.other_active ? read.other_active.join(", ") || "—" : empty} />
    {verdict === "match" && task.status !== "completed" && (remind
      ? <ReminderForm task={task} saved={refresh} />
      : <Button icon="bell" label={t("Поставить напоминания", "Еске салуды қосу")} onPress={() => setRemind(true)} />)}
    {verdict === "clarify" && features.includes("messages") &&
      <Button icon="message-circle" label={t("Спросить врача", "Дәрігерден сұрау")} onPress={() => {
        close();
        go({ name: "ask", source: { visitId: task.visit_id, taskId: task.id, topic: "prescription" } });
      }} />}
  </>;
}
