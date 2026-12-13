/// <reference types="node" />
import assert from "node:assert/strict";
import { test } from "node:test";
import { studyDate, timeline, type Digitization } from "../src/followup/timeline";

test("mixes original dates and MyDoc visits without guessing a missing date", () => {
  const old: Digitization = {
    document_id: "blood", page_count: 2, study_date: "2023-06-07", clinic: "Арай", name: "Анализ",
    results: [{ label: "Гемоглобин", value: "132", unit: "г/л", page: 2 }],
    check: [], reviewed: false, duplicate_of: null,
  };
  const rows = timeline([{
    visit_id: "recent", clinic_id: "arai", branch_id: "arai-center", date: "2026-01-12",
    doctor: "Дана", conclusion: null, recommendations: [], prescriptions: [], document_ids: [],
  }], [old, { ...old, document_id: "other", study_date: null }, { ...old, document_id: "us", study_date: "2024-04-21" }]);
  assert.deepEqual(rows.map(row => row.date), ["2026-01-12", "2024-04-21", "2023-06-07", ""]);
  assert.ok("record" in rows[2] && rows[2].record.results[0].page === 2);
});

test("only accepts real calendar dates for patient corrections", () => {
  assert.equal(studyDate("29.02.2024"), "2024-02-29");
  assert.equal(studyDate("2024-02-29"), "2024-02-29");
  assert.equal(studyDate("29.02.2023"), null);
  assert.equal(studyDate(""), null);
});
