/// <reference types="node" />
import assert from "node:assert/strict";
import { test } from "node:test";
import { drugForm, drugPayload } from "../src/followup/drug";

const ru = (text: string) => text;

test("A prescription can omit the card, drafts require complete fields and review", () => {
  assert.equal(drugPayload(null, ru), null);
  const form = drugForm();
  assert.equal(typeof drugPayload({ ...form, checked: true }, ru), "string");
  const filled = { ...form, inn: "A", strength: "5 мг", form: "таблетки", regimen: "по назначению",
    brands: " B, C ,", duration: "30" };
  assert.equal(typeof drugPayload(filled, ru), "string");
  const payload = drugPayload({ ...filled, checked: true }, ru);
  assert.ok(payload && typeof payload !== "string");
  assert.deepEqual(payload.allowed_brands, ["B", "C"]);
  assert.equal(payload.duration_days, 30);
  assert.equal(payload.generic_ok, true);
  assert.equal(drugForm(payload).checked, false);
  assert.equal(typeof drugPayload({ ...filled, duration: "0", checked: true }, ru), "string");
});
