/// <reference types="node" />
import assert from "node:assert/strict";
import { test } from "node:test";
import { ApiError, Client, firstLogin, type Transport } from "../src/followup/http";
import { date, when } from "../src/followup/format";

type Call = { path: string; key: string | null };

function fake(responses: Array<() => Response>) {
  const calls: Call[] = [];
  const raw = async (path: string, init: RequestInit = {}) => {
    calls.push({ path, key: new Headers(init.headers).get("Idempotency-Key") });
    const next = responses.shift();
    if (!next) throw new Error("unexpected call " + path);
    return next();
  };
  let n = 0;
  return { calls, client: new Client(raw, "patient", () => "key-" + ++n) };
}

const ok = (body: unknown) => () => new Response(JSON.stringify(body), { status: 200 });
const lost = () => { throw new ApiError(0, "network"); };
const missing = () => { throw new ApiError(404, "not_found"); };

test("lost answer is checked by status with the same key, no second write", async () => {
  const { calls, client } = fake([lost, ok({ case_id: "c-1" })]);
  const result = await client.post<{ case_id: string }>("/patient/cases", { text: "Вопрос" });
  assert.equal(result.case_id, "c-1");
  assert.deepEqual(calls, [
    { path: "/patient/cases", key: "key-1" },
    { path: "/patient/operations/status", key: "key-1" },
  ]);
});

test("unknown outcome keeps the key: the retry asks status first, then resends with it", async () => {
  const { calls, client } = fake([lost, missing, missing, ok({ task_status: "completed" })]);
  const body = { };
  await assert.rejects(client.post("/patient/tasks/t-1/completion", body));
  const result = await client.post<{ task_status: string }>("/patient/tasks/t-1/completion", body);
  assert.equal(result.task_status, "completed");
  assert.deepEqual(calls.map(c => c.key), ["key-1", "key-1", "key-1", "key-1"]);
  assert.deepEqual(calls.map(c => c.path), [
    "/patient/tasks/t-1/completion",
    "/patient/operations/status",
    "/patient/operations/status",
    "/patient/tasks/t-1/completion",
  ]);
});

test("a definite error releases the key: the next action gets a new one", async () => {
  const conflict = () => { throw new ApiError(409, "state_conflict"); };
  const { calls, client } = fake([conflict, ok({})]);
  await assert.rejects(client.post("/patient/cases", { text: "A" }));
  await client.post("/patient/cases", { text: "A" });
  assert.deepEqual(calls.map(c => c.key), ["key-1", "key-2"]);
});

test("booking confirmation recovers through bookings/status", async () => {
  const { calls, client } = fake([lost, ok({ id: "visit-1" })]);
  await client.post("/patient/bookings/confirm", { slot_id: "s-1" });
  assert.equal(calls[1].path, "/patient/bookings/status");
});

test("dates are shown as dd.mm.yyyy with local time", () => {
  assert.equal(date("2026-12-22"), "22.12.2026");
  assert.equal(when("2026-12-22T10:00:00+05:00"), "22.12.2026 · 10:00");
});

test("first login sends the key and body; the password never comes back", async () => {
  const seen: Array<{ path: string; init: RequestInit }> = [];
  const transport: Transport = {
    id: () => "unused",
    async request(path, init = {}) {
      seen.push({ path, init });
      return new Response(JSON.stringify({ status: "sent", delivery: "whatsapp", phone_hint: "+7 ••• ••• 00 03" }), { status: 200 });
    },
  };
  const body = { iin: "010202500786", no_iin: false, phone: "+77000000003", full_name: "Арман Сапаров" };
  const result = await firstLogin(transport, body, "k-first");
  assert.equal(result.status, "sent");
  assert.equal(seen[0].path, "/auth/patient/first-login");
  assert.equal(new Headers(seen[0].init.headers).get("Idempotency-Key"), "k-first");
  assert.equal(new Headers(seen[0].init.headers).get("Content-Type"), "application/json");
  assert.deepEqual(JSON.parse(String(seen[0].init.body)), body);
});

test("profile patch uses PATCH with a JSON body and no idempotency key", async () => {
  const seen: RequestInit[] = [];
  const client = new Client(async (_path, init = {}) => {
    seen.push(init);
    return new Response(JSON.stringify({ version: 2 }), { status: 200 });
  }, "patient", () => "never");
  const result = await client.patch<{ version: number }>("/patient/profile", { expected_version: 1, language: "kk" });
  assert.equal(result.version, 2);
  assert.equal(seen[0].method, "PATCH");
  assert.equal(new Headers(seen[0].headers).get("Idempotency-Key"), null);
  assert.deepEqual(JSON.parse(String(seen[0].body)), { expected_version: 1, language: "kk" });
});

test("Angime schedule and private response recover through role-scoped operation status", async () => {
  for (const [role, path] of [
    ["doctor", "/doctor/tasks/t-1/check-in"],
    ["patient", "/patient/cases/c-1/check-in"],
  ] as const) {
    const calls: Call[] = [];
    const client = new Client(async (target, init = {}) => {
      calls.push({path: target, key: new Headers(init.headers).get("Idempotency-Key")});
      if (calls.length === 1) lost();
      return ok({ task_id: "t-1" })();
    }, role, () => "retry");
    await client.post(path, { text: "Контроль" });
    assert.deepEqual(calls, [
      { path, key: "retry" },
      { path: "/" + role + "/operations/status", key: "retry" },
    ]);
  }
});
