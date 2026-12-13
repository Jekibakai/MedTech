import { Stack, useLocalSearchParams } from "expo-router";
import { KeyboardAvoidingView, Platform, RefreshControl, ScrollView, View } from "react-native";

import { CheckInNotice } from "./CheckIn";
import { useApp } from "./context";
import { Angime, Confirm, Slots } from "./Booking";
import { Ask, Messages, Thread } from "./Messages";
import { Consult, Opinions } from "./Opinions";
import { FollowupProvider, useLanguage, useScope } from "./Provider";
import { History, PatientChart, Records, Schedule, VisitDetails } from "./Records";
import { DoctorSharing } from "./Sharing";
import Stage3 from "./stages/Stage3";
import Stage4 from "./stages/Stage4";
import Stage5 from "./stages/Stage5";
import Stage6 from "./stages/Stage6";
import { TaskDetails, Tasks } from "./Tasks";
import type { Language, Page } from "./types";
import { Card, ListLink, Small, Title, colors } from "./ui";

function Screen({ page }: { page: Page }) {
  const { features } = useApp();
  switch (page.name) {
    case "opinions": return <Opinions />;
    case "consult": return <Consult {...page} />;
    case "sharing": return <DoctorSharing />;
    case "plan": return features.includes("opinions") ? <Opinions /> : <Tasks />;
    case "results": return <Tasks reviewing />;
    case "task": return <TaskDetails id={page.id} section={page.section} />;
    case "messages": return <Messages />;
    case "thread": return <Thread id={page.id} />;
    case "ask": return <Ask source={page.source} />;
    case "records": return <Records />;
    case "history": return <History id={page.visitId} />;
    case "chart": return <PatientChart patientId={page.patientId} visitId={page.visitId} />;
    case "visit": return <VisitDetails id={page.id} />;
    case "schedule": return <Schedule />;
    case "slots": return <Slots serviceId={page.serviceId} repeat={page.repeat} reschedule={page.reschedule} />;
    case "confirm": return <Confirm slotId={page.slotId} repeat={page.repeat} reschedule={page.reschedule} />;
    case "angime": return <Angime />;
    case "stage3": return <Stage3 />;
    case "stage4": return <Stage4 />;
    case "stage5": return <Stage5 />;
    case "stage6": return <Stage6 key={page.visitId} visitId={page.visitId} />;
    case "more": return <Services />;
    case "profile": return null;
  }
}

function title(page: Page, t: Language, patient: boolean, opinions: boolean): string {
  switch (page.name) {
    case "plan": return opinions ? t("Консультации", "Кеңестер") : patient ? t("План лечения", "Ем жоспары") : t("Контроль", "Бақылау");
    case "results": return t("Проверки", "Тексеру");
    case "task": return t("Задача", "Тапсырма");
    case "messages": return t("Сообщения", "Хабарлар");
    case "thread": return t("Обращение", "Өтініш");
    case "ask": return t("Вопрос врачу", "Дәрігерге сұрақ");
    case "opinions": case "consult": return t("Второе мнение", "Екінші пікір");
    case "sharing": return t("Открыть по QR", "QR арқылы ашу");
    case "records": return t("Медкарта", "Медкарта");
    case "history": return t("Визит", "Қабылдау");
    case "chart": return t("Карта пациента", "Пациент картасы");
    case "visit": return t("Приём", "Қабылдау");
    case "schedule": return t("Расписание", "Кесте");
    case "slots": return t("Запись", "Жазылу");
    case "confirm": return t("Подтверждение", "Растау");
    case "angime": return "Angime";
    case "stage3": return patient ? t("Календарь лечения", "Ем күнтізбесі") : t("Назначения и клиника", "Тағайындаулар және емхана");
    case "stage4": return t("За один приезд", "Бір сапарда");
    case "stage5": return t("Голос и ИИ", "Дауыс пен ЖИ");
    case "stage6": return t("Визит", "Қабылдау");
    case "more": case "profile": return t("Сервисы", "Қызметтер");
  }
}

/** Сервисы сопровождения после приёма: план, сообщения, второе мнение, QR, голос и ИИ. */
export function Services() {
  const { t, features, role, go } = useApp();
  const patient = role === "patient";
  const opinions = features.includes("opinions");
  return <>
    <Title>{t("Сервисы", "Қызметтер")}</Title>
    <Small>{t("Сопровождение после приёма — по данным MyDoc выбранной клиники.", "Қабылдаудан кейінгі сүйемелдеу — таңдалған емхананың MyDoc деректері бойынша.")}</Small>
    <Card>
      <ListLink icon={opinions ? "users" : "check-square"} label={title({ name: "plan" }, t, patient, opinions)}
        sub={patient ? t("Назначения, задачи и результаты", "Тағайындаулар, тапсырмалар және нәтижелер") : undefined} onPress={() => go({ name: "plan" })} />
      {!patient && !opinions && <ListLink icon="file-text" label={t("Проверки", "Тексеру")} sub={t("Результаты пациентов на проверку", "Тексерілетін пациент нәтижелері")} onPress={() => go({ name: "results" })} />}
      {!opinions && <ListLink icon="message-circle" label={t("Сообщения", "Хабарлар")} onPress={() => go({ name: "messages" })} />}
      {features.includes("messages") && !opinions && <ListLink icon="users" label={t("Второе мнение", "Екінші пікір")} sub={t("Запросы и заключения специалистов", "Маманға сұраулар және қорытындылар")} onPress={() => go({ name: "opinions" })} />}
      {!patient && features.includes("shared_documents") && <ListLink icon="maximize" label={t("Открыть по QR", "QR арқылы ашу")} onPress={() => go({ name: "sharing" })} />}
      {patient && <ListLink icon="folder" label={t("Медкарта и оцифровка", "Медкарта және цифрландыру")} sub={t("Документы других клиник и бумажные результаты", "Басқа емханалардың құжаттары және қағаз нәтижелер")} onPress={() => go({ name: "records" })} />}
      {patient && features.includes("booking") && features.includes("visits") && <ListLink label={t("За один приезд", "Бір сапарда")} sub={t("Несколько процедур за день", "Бір күнде бірнеше емшара")} icon="layers" onPress={() => go({ name: "stage4" })} />}
      {patient && features.includes("chat") && <ListLink label="Angime" sub={t("Помощник по записи", "Жазылу көмекшісі")} icon="zap" accent onPress={() => go({ name: "angime" })} />}
      <ListLink label={t("Визит", "Қабылдау")} icon="clipboard" onPress={() => go({ name: "stage6" })} />
      <ListLink label={t("Голос и ИИ", "Дауыс пен ЖИ")} icon="mic" accent onPress={() => go({ name: "stage5" })} />
      <ListLink label={patient ? t("Календарь лечения", "Ем күнтізбесі") : t("Назначения и клиника", "Тағайындаулар және емхана")} icon="sliders" onPress={() => go({ name: "stage3" })} />
    </Card>
  </>;
}

function Frame({ page }: { page: Page }) {
  const { refresh, role, features } = useApp();
  return <KeyboardAvoidingView style={{ flex: 1, backgroundColor: colors.bg }} behavior={Platform.OS === "ios" ? "padding" : undefined} keyboardVerticalOffset={Platform.OS === "ios" ? 90 : 0}>
    {role === "patient" && features.includes("messages") && page.name !== "thread" && <CheckInNotice />}
    <ScrollView style={{ flex: 1 }} keyboardShouldPersistTaps="handled"
      refreshControl={<RefreshControl tintColor={colors.primary} onRefresh={refresh} refreshing={false} />}
      contentContainerStyle={{ padding: 18, paddingBottom: 40, gap: 15, width: "100%", maxWidth: 760, alignSelf: "center" }}>
      <Screen key={JSON.stringify(page)} page={page} />
    </ScrollView>
  </KeyboardAvoidingView>;
}

function parse(value: string | string[] | undefined): Page {
  try {
    const page = JSON.parse(Array.isArray(value) ? value[0] : value ?? "");
    if (page && typeof page.name === "string") return page as Page;
  } catch { /* битая ссылка — на список сервисов */ }
  return { name: "more" };
}

/** Экран маршрута /patient/followup и /doctor/followup; страница — в параметре page. */
export function FollowupRoute({ initial, header = true }: { initial?: Page; header?: boolean }) {
  const params = useLocalSearchParams<{ page?: string }>();
  const page = initial ?? parse(params.page);
  const scope = useScope();
  const { t } = useLanguage();
  if (!scope) return <View style={{ flex: 1, backgroundColor: colors.bg }} />;
  return <FollowupProvider key={scope.role + scope.clinicId + scope.branchId} scope={scope}>
    {header && <Stack.Screen options={{ title: title(page, t, scope.role === "patient", scope.features.includes("opinions")) }} />}
    <Frame page={page} />
  </FollowupProvider>;
}
