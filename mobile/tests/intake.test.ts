/// <reference types="node" />
import assert from "node:assert/strict";
import { test } from "node:test";
import {
  answerOf, canSubmit, emptyForm, formFrom, summarySections, toInput,
  type Intake, type IntakeFile,
} from "../src/patient/intakeForm";

const done: IntakeFile = { key: "k1", name: "Анализ.pdf", status: "done", documentId: "upload-1" };

test("only uploaded files and cleared 'none' fields go to the gateway", () => {
  const form = { ...emptyForm(), goal: "  Обсудить анализы ", noAllergies: true, allergies: "забытый текст" };
  const body = toInput(form, [done, { key: "k2", name: "x", status: "failed" }], 2);
  assert.equal(body.expected_version, 2);
  assert.equal(body.goal, "Обсудить анализы");
  assert.equal(body.allergies, "");
  assert.equal(body.no_allergies, true);
  assert.deepEqual(body.attachment_ids, ["upload-1"]);
  assert.equal(body.ai_consent, false);
});

test("send waits for a goal and for every file to reach MyDoc", () => {
  const form = { ...emptyForm(), goal: "Консультация" };
  assert.equal(canSubmit(emptyForm(), []), false);
  assert.equal(canSubmit(form, [done]), true);
  assert.equal(canSubmit(form, [done, { key: "k3", name: "y", status: "uploading" }]), false);
  assert.equal(canSubmit(form, [{ key: "k4", name: "z", status: "failed" }]), false);
});

const sent: Intake = {
  visit_id: "visit-1", version: 1, submitted_at: "2026-12-15T18:40:00+05:00",
  answers: {
    goal: "Обсудить анализы", complaints: "Слабость", medications: "", no_medications: false,
    allergies: "", no_allergies: true, questions: "", attachment_ids: ["upload-1"], ai_consent: false,
  },
  attachments: [{ document_id: "upload-1", name: null, available: false }],
  summary: {
    origin: "rules",
    items: [
      { section: "attachments", text: "", document_id: "upload-1", stated_none: false, rephrased: false },
      { section: "goal", text: "Обсудить анализы", document_id: null, stated_none: false, rephrased: false },
      { section: "allergies", text: "", document_id: null, stated_none: true, rephrased: false },
    ],
    missing: ["medications"],
  },
};

test("doctor sees sections in a fixed order with gaps marked", () => {
  const sections = summarySections(sent.summary!);
  assert.deepEqual(sections.map((s) => [s.section, s.missing]), [
    ["goal", false], ["medications", true], ["allergies", false], ["attachments", false],
  ]);
  assert.equal(answerOf(sent, "complaints"), "Слабость");
  assert.equal(answerOf(sent, "medications"), null);
});

test("sent answers restore the form", () => {
  const form = formFrom(sent);
  assert.equal(form.goal, "Обсудить анализы");
  assert.equal(form.noAllergies, true);
  assert.deepEqual(formFrom(undefined), emptyForm());
});
