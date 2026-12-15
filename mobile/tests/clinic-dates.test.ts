/// <reference types="node" />
import assert from "node:assert/strict";
import { test } from "node:test";
import { dotted, isoFrom } from "../src/clinic/dates";

test("Clinic date fields show the browser format and keep ISO values", () => {
  assert.equal(dotted("2026-12-22"), "22.12.2026");
  assert.equal(dotted("2026-12-22T09:15"), "22.12.2026 09:15");
  assert.equal(dotted(""), "");
  assert.equal(isoFrom("22.12.2026", false), "2026-12-22");
  assert.equal(isoFrom("22.12.2026 09:15", true), "2026-12-22T09:15");
  assert.equal(isoFrom("22.12.2026, 09:15", true), "2026-12-22T09:15");
  assert.equal(isoFrom("22.12.20", false), null);
  assert.equal(isoFrom("22.12.2026", true), null);
  assert.equal(isoFrom("22.12.2026 09:15", false), null);
});
