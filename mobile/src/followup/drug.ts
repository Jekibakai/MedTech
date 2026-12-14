import type { components } from "../api/schema";
import type { Language } from "./types";

type Models = components["schemas"];
type Card = Models["DrugCard"];
export type Draft = Models["DrugDraft"];

export function drugForm(card?: Card | Draft | null) {
  return {
    inn: card?.inn ?? "",
    strength: card?.strength ?? "",
    form: card?.form ?? "",
    release: card?.release ?? "",
    brands: card?.allowed_brands?.join(", ") ?? "",
    generic: card?.generic_ok ?? true,
    regimen: card?.regimen ?? "",
    duration: card?.duration_days?.toString() ?? "",
    notes: card?.notes ?? "",
    checked: false,
  };
}

export type DrugForm = ReturnType<typeof drugForm> | null;

export function drugPayload(form: DrugForm, t: Language): Card | null | string {
  if (!form) return null;
  const duration = form.duration ? Number(form.duration) : null;
  if (![form.inn, form.form, form.strength, form.regimen].every(v => v.trim())) {
    return t("Заполните МНН, дозировку, форму и режим.", "ХПА, дозаны, дәрі түрін және қабылдау тәртібін толтырыңыз.");
  }
  if (duration !== null && (!Number.isInteger(duration) || duration < 1 || duration > 3650)) {
    return t("Укажите длительность от 1 до 3650 дней.", "Ұзақтығын 1–3650 күн аралығында көрсетіңіз.");
  }
  if (!form.checked) return t("Сверьте и подтвердите карточку препарата.", "Дәрі карточкасын тексеріп, растаңыз.");
  return {
    inn: form.inn.trim(), strength: form.strength.trim(), form: form.form.trim(),
    regimen: form.regimen.trim(), notes: form.notes.trim() || null,
    release: form.release.trim() || null, duration_days: duration,
    allowed_brands: form.brands.split(",").map(item => item.trim()).filter(Boolean),
    generic_ok: form.generic,
  };
}
