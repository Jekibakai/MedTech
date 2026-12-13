/// <reference types="node" />
import assert from "node:assert/strict";
import { test } from "node:test";
import {
  activeOffer, childAge, compareOptions, offersToShow, todayGroups,
  type CareTask, type ServiceOption, type WaitlistEntry,
} from "../src/patient/extra/care";

const NOW = Date.parse("2026-12-13T09:00:00+05:00");

function entry(over: Partial<WaitlistEntry> = {}): WaitlistEntry {
  return {
    id: "e1", visit_id: "v1", clinic_id: "arai", branch_id: "arai-center", service_id: "s",
    doctor_id: "dana", any_doctor: false, current_start: "2026-12-19T10:00:00+05:00",
    created_at: "2026-12-13T08:00:00+05:00", status: "offered",
    offer: {
      id: "o1", slot_id: "s16", start: "2026-12-16T10:30:00+05:00", doctor_id: "dana",
      doctor: "Дана Омарова", expires_at: "2026-12-13T09:30:00+05:00", status: "active",
    },
    ...over,
  };
}

test("waitlist offer is shown only while active and not expired", () => {
  assert.equal(activeOffer(entry(), NOW)?.id, "o1");
  assert.equal(activeOffer(entry(), Date.parse("2026-12-13T09:30:00+05:00")), null);
  assert.equal(activeOffer(entry({ status: "waiting", offer: null }), NOW), null);
  assert.equal(activeOffer(entry({ status: "accepted" }), NOW), null);
});

test("each offer raises one banner per device", () => {
  assert.equal(offersToShow([entry()], NOW, new Set()).length, 1);
  assert.equal(offersToShow([entry()], NOW, new Set(["o1"])).length, 0);
});

function task(over: Partial<CareTask>): CareTask {
  return {
    id: "t", visit_id: "v", clinic_name: "Арай", clinic_id: "arai", branch_id: "arai-center",
    patient_id: "aliya", patient_name: "Алия", doctor_id: "dana", doctor_name: "Дана Омарова",
    protocol_id: "p", prescription: "Анализ", version: 1, is_current: true, service_id: null,
    requires_result: false, due_date: "2026-12-13", days_left: 0, queue: "due_soon", status: "active",
    marked_at: null, barrier: null, reviews: [], case_ids: [], can_submit: false, can_complete: true,
    can_report_barrier: true, reminders_active: true, reminders_enabled: true, series_id: "t",
    published_at: "2026-12-12T10:00:00+05:00", reminder_time: "09:00:00", repeat_count: 1,
    interval_days: 1, occurrence: 1,
    ...over,
  } as CareTask;
}

test("today groups tasks by doctor, overdue first, hides other days and old revisions", () => {
  const groups = todayGroups([
    task({ id: "today" }),
    task({ id: "late", due_date: "2026-12-10", queue: "overdue" }),
    task({ id: "tomorrow", due_date: "2026-12-14" }),
    task({ id: "old", is_current: false }),
    task({ id: "other", doctor_id: "aidos", doctor_name: "Айдос", clinic_id: "samal", clinic_name: "Самал" }),
    task({ id: "done-earlier", due_date: "2026-12-10", status: "completed", marked_at: "2026-12-10T09:00:00+05:00" }),
  ], "2026-12-13");
  assert.deepEqual(groups.map(g => g.doctor), ["Айдос", "Дана Омарова"]);
  assert.deepEqual(groups[1].tasks.map(t => t.id), ["late", "today"]);
});

test("control analysis options: cheaper first, unknown price last", () => {
  const option = (branch: string, price: string | null, start: string): ServiceOption => ({
    clinic_id: "c", clinic: "C", branch_id: branch, branch, address: "A", service_id: "s",
    price, slot_ids: ["x"], starts: [start],
  });
  const sorted = compareOptions([
    option("unknown", null, "2026-12-22T08:00:00+05:00"),
    option("samal", "5200", "2026-12-23T08:30:00+05:00"),
    option("arai", "4500", "2026-12-22T09:00:00+05:00"),
  ]);
  assert.deepEqual(sorted.map(o => o.branch_id), ["arai", "samal", "unknown"]);
});

test("child age for the 'for whom' strip", () => {
  assert.equal(childAge(2018, new Date("2026-12-13")), 8);
  assert.equal(childAge(2030, new Date("2026-12-13")), 0);
});
