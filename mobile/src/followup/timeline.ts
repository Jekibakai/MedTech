import type { components } from "../api/schema";
import type { Entry } from "./types";

export type Digitization = components["schemas"]["Digitization"];
export type Measurement = components["schemas"]["Measurement"];

/** Sort on the date in the record, never the upload date. Undated items stay visible. */
export function timeline(visits: Entry[], records: Digitization[]) {
  return [
    ...visits.map(visit => ({ date: visit.date, visit })),
    ...records.map(record => ({ date: record.study_date ?? "", record })),
  ].sort((a, b) => b.date.localeCompare(a.date));
}

export function studyDate(text: string) {
  const raw = text.trim();
  const parsed = /^\d{2}\.\d{2}\.\d{4}$/.test(raw) ? raw.split(".").reverse().join("-") : raw;
  if (!/^\d{4}-\d{2}-\d{2}$/.test(parsed)) return null;
  const value = new Date(parsed + "T00:00:00Z");
  return Number.isFinite(value.getTime()) && value.toISOString().slice(0, 10) === parsed ? parsed : null;
}
