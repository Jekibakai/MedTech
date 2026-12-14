import { useState } from "react";
import { View } from "react-native";

import { raw } from "./api";
import { drugForm, type Draft, type DrugForm } from "./drug";
import { useLanguage } from "./Provider";
import { Check } from "./stages/common";
import { Button, ErrorLine, Field, Heading, Small, colors } from "./ui";

type Props = {
  prescription: string;
  value: DrugForm;
  change: (value: DrugForm) => void;
  disabled?: boolean;
};

export function DrugEditor({ prescription, value, change, disabled }: Props) {
  const { t } = useLanguage();
  const [text, setText] = useState(prescription);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const locked = busy || disabled;
  async function parse() {
    setError("");
    setBusy(true);
    try {
      const response = await raw("/doctor/prescriptions/parse-drug", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text }),
      });
      const draft: Draft = await response.json();
      change(drugForm(draft));
    } catch {
      setError(t("Не удалось разобрать текст. Заполните карточку вручную.",
        "Мәтінді талдау мүмкін болмады. Карточканы қолмен толтырыңыз."));
    } finally { setBusy(false); }
  }
  if (!value) return <Button icon="plus-circle" tone="secondary" disabled={disabled}
    label={t("Добавить препарат", "Дәрі қосу")} onPress={() => change(drugForm())} />;
  const labels = {
    inn: t("МНН *", "ХПА *"),
    strength: t("Дозировка *", "Дозасы *"),
    form: t("Лекарственная форма *", "Дәрі түрі *"),
    regimen: t("Режим приёма *", "Қабылдау тәртібі *"),
    duration: t("Длительность, дней", "Ұзақтығы, күн"),
    release: t("Особая форма выпуска", "Ерекше шығарылу түрі"),
    brands: t("Разрешённые марки через запятую", "Рұқсат етілген атаулар, үтір арқылы"),
    notes: t("Особые указания", "Арнайы нұсқаулар"),
  };
  return <View style={{ backgroundColor: colors.bg, padding: 12, borderRadius: 14, gap: 10 }}>
    <Heading>{t("Препарат", "Дәрі")}</Heading>
    <Small>{t("Для разбора с ИИ укажите только назначение без личных данных. Можно заполнить поля вручную.",
      "ЖИ арқылы талдау үшін жеке деректерсіз тек тағайындауды жазыңыз. Қолмен толтыруға болады.")}</Small>
    <Field multiline value={text} onChangeText={setText} editable={!locked} maxLength={4000}
      placeholder={t("Текст для разбора", "Талдауға арналған мәтін")} />
    <Button icon="edit-3" tone="secondary" disabled={locked || !text.trim()}
      label={busy ? t("Разбираем…", "Талдануда…") : t("Разобрать", "Талдау")} onPress={() => void parse()} />
    <ErrorLine text={error} />
    <Small>{t("Проверьте каждое поле. Звёздочкой отмечены обязательные.",
      "Әр өрісті тексеріңіз. Міндетті өрістер жұлдызшамен белгіленген.")}</Small>
    {(Object.keys(labels) as (keyof typeof labels)[]).map(key => <View key={key} style={{ gap: 4 }}>
      <Small>{labels[key]}</Small>
      <Field accessibilityLabel={labels[key]} editable={!locked} value={value[key]}
        placeholder={key === "strength" ? "5 мг" : labels[key]}
        keyboardType={key === "duration" ? "number-pad" : "default"}
        maxLength={key === "duration" ? 4 : key === "brands" ? 1000 : 160}
        onChangeText={v => change({ ...value, [key]: v, checked: false })} />
    </View>)}
    <Check label={t("Разрешаю замену на дженерик", "Дженерикке ауыстыруға рұқсат беремін")}
      disabled={locked} value={value.generic} onChange={generic => change({ ...value, generic, checked: false })} />
    <Check label={t("Карточку препарата проверил(а)", "Дәрі карточкасын тексердім")}
      disabled={locked} value={value.checked} onChange={checked => change({ ...value, checked })} />
    <Button tone="quiet" icon="minus-circle" disabled={locked}
      label={t("Убрать карточку", "Карточканы алып тастау")} onPress={() => { setError(""); change(null); }} />
  </View>;
}
