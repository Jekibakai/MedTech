import { useState } from "react";
import { View } from "react-native";

import { useApp } from "./context";
import { Check, hhmm, isTime, Note, useSend } from "./stages/common";
import type { Task, Receipt } from "./types";
import { Button, ErrorLine, Field, Label, Row, Small } from "./ui";

export function ReminderForm({ task, saved }: { task: Task; saved: () => void }) {
  const { t } = useApp();
  const [enabled, setEnabled] = useState(task.reminders_enabled);
  const [at, setAt] = useState(hhmm(task.reminder_time) || "09:00");
  const [done, setDone] = useState("");
  const { send, busy, error, setError } = useSend();
  async function save() {
    setDone("");
    if (!isTime(at)) { setError(t("Укажите время в формате ЧЧ:ММ, например 08:30.", "Уақытты СС:ММ түрінде енгізіңіз, мысалы 08:30.")); return; }
    const receipt = await send<Receipt>(`/patient/tasks/${encodeURIComponent(task.id)}/reminders`, { enabled, at });
    if (receipt) { setDone(t("Сохранено для всех задач назначения.", "Тағайындаудың барлық тапсырмалары үшін сақталды.")); saved(); }
  }
  return <View style={{ gap: 8 }}>
    <Label style={{ fontWeight: "700" }}>{t("Напоминание", "Еске салу")}</Label>
    <Check label={t("Напоминать в день задачи", "Тапсырма күні еске салу")} value={enabled} onChange={v => { setEnabled(v); setDone(""); }} />
    <Row>
      <Field style={{ flex: 1 }} value={at} onChangeText={v => { setAt(v); setDone(""); }} placeholder="08:30" keyboardType="numbers-and-punctuation" maxLength={5} editable={enabled} />
      <Button label={busy ? t("Сохраняем…", "Сақталуда…") : t("Сохранить", "Сақтау")} disabled={busy} onPress={() => void save()} />
    </Row>
    <Small>{t("Время местное для филиала. Текст уведомления нейтральный, без медицинских подробностей.", "Уақыт филиалдың жергілікті уақыты. Хабарлама бейтарап, медициналық мәліметсіз.")}</Small>
    <ErrorLine text={error} />
    <Note tone="ok" text={done} />
  </View>;
}
