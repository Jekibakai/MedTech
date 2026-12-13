import type { Access, FirstLogin, FirstLoginResult, Login, Scope, Slot, Tokens } from "./types";

export class ApiError extends Error {
  constructor(public status: number, public code: string, public alternatives?: Slot[]) {
    super(code);
  }
  get uncertain() { return this.status === 0 || this.status >= 500; }
}

export const scopes = (access: Access): Scope[] =>
  access.roles.flatMap(({ role, clinics }) => clinics.flatMap(clinic =>
    clinic.branches.map(branch => ({
      role, clinicId: clinic.id, clinic: clinic.name, branchId: branch.id, branch: branch.name, features: branch.features
    }))
  ));
export const sameScope = (a: Scope, b: Scope) =>
  a.role === b.role && a.clinicId === b.clinicId && a.branchId === b.branchId;

type Requestor = (path: string, init?: RequestInit) => Promise<Response>;
export type Transport = { request: Requestor; id: () => string };

export const transportFor = (base: string, id: () => string): Transport => ({
  id,
  async request(path, init = {}) {
    if (!path.startsWith("/") || path.startsWith("//") || path.includes("..")) throw new ApiError(422, "invalid_path");
    const signal = new AbortController();
    const timeout = setTimeout(() => signal.abort(), 60000);
    let response: Response;
    try {
      response = await fetch(base + "/api/v1" + path, { ...init, signal: signal.signal });
    } catch {
      throw new ApiError(0, "network");
    } finally {
      clearTimeout(timeout);
    }
    if (!response.ok) {
      const trouble = (await response.json().catch(() => null))?.error;
      throw new ApiError(response.status, trouble?.code || "request_failed", trouble?.alternatives);
    }
    return response;
  },
});

async function read<T>(response: Response): Promise<T> {
  if (response.status === 204) return undefined as T;
  try {
    return await response.json() as T;
  } catch {
    throw new ApiError(0, "network");
  }
}

const json = (body: unknown): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export async function login(transport: Transport, role: Scope["role"], phone: string, password: string): Promise<Login> {
  return read(await transport.request("/auth/" + role + "/login", json({ phone, password })));
}

/** Повтор с тем же ключом и телом возвращает прежний ответ МИС и не тратит попытку. */
export async function firstLogin(transport: Transport, body: FirstLogin, key: string): Promise<FirstLoginResult> {
  const init = json(body);
  return read(await transport.request("/auth/patient/first-login", {...init, headers: {...init.headers, "Idempotency-Key": key}}));
}

/** One rotating token pair shared across currently authorised roles and branches. */
export class Session {
  private rotation?: Promise<void>;
  private closed = false;
  constructor(
    private transport: Transport,
    private tokens: Tokens,
    private save: (value: Tokens | null) => Promise<void>,
    private onExit: () => void,
  ) {}

  async close() {
    if (this.closed) return;
    this.closed = true;
    this.onExit();
    await this.save(null);
    const headers = { Authorization: "Bearer " + this.tokens.access_token };
    await this.transport.request("/auth/logout", { method: "POST", headers }).catch(() => undefined);
  }

  private async renew() {
    try {
      const response = await this.transport.request("/auth/refresh", json({refresh_token: this.tokens.refresh_token}));
      const next = await read<Tokens>(response);
      if (this.closed) throw new ApiError(401, "session_expired");
      this.tokens = next;
      await this.save(next);
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) void this.close();
      throw error;
    }
  }

  async request(path: string, init: RequestInit = {}, scope?: Scope): Promise<Response> {
    const headers = new Headers(init.headers);
    if (scope) {
      headers.set("X-Role",scope.role);
      headers.set("X-Clinic-Id",scope.clinicId);
      headers.set("X-Branch-Id",scope.branchId);
    }
    for (let attempt = 0; attempt < 2; attempt++) {
      if (this.closed) break;
      const token = this.tokens.access_token;
      headers.set("Authorization","Bearer " + token);
      try {
        const response = await this.transport.request(path,{...init,headers});
        if (this.closed) break;
        return response;
      } catch (error) {
        if (!(error instanceof ApiError && error.status === 401)) throw error;
        if (attempt === 1) break;
        if (token === this.tokens.access_token) {
          this.rotation ??= this.renew().finally(() => { this.rotation = undefined; });
          await this.rotation;
        }
      }
    }
    void this.close();
    throw new ApiError(401, "session_expired");
  }

  async access(): Promise<Access> { return read(await this.request("/context")); }

  client(scope: Scope) {
    return new Client((path, init) => this.request(path, init, scope),scope.role,this.transport.id);
  }
}

export class Client {
  private pending = new Map<string, string>();
  constructor(public raw: Requestor, private role: Scope["role"], private newKey: () => string) {}

  get = async <T>(path: string): Promise<T> => read(await this.raw(path));

  private async tracked<T>(path: string, init: RequestInit, fingerprint: string, status: string, requestedKey?: string): Promise<T> {
    const pending = this.pending.get(fingerprint);
    const key = requestedKey || pending || this.newKey();
    const headers = new Headers(init.headers);
    headers.set("Idempotency-Key", key);
    const check = async (): Promise<T | null> => {
      try {
        return await read<T>(await this.raw(status, { headers: {"Idempotency-Key":key} }));
      } catch (error) {
        if (error instanceof ApiError && error.status === 404) return null;
        throw error;
      }
    };
    try {
      if (pending) {
        const previous = await check();
        if (previous !== null) return previous;
      }
      this.pending.set(fingerprint, key);
      try {
        return await read<T>(await this.raw(path,{...init, headers}));
      } catch (error) {
        if (!(error instanceof ApiError && error.uncertain)) throw error;
        const previous = await check();
        if (previous !== null) return previous;
        throw error;
      }
    } finally {
      // A new intentional action must get a new key. Preserve only unresolved operations.
    }
  }

  private async commit<T>(path: string, init: RequestInit, fingerprint: string, status: string, key?: string) {
    try {
      const result = await this.tracked<T>(path, init, fingerprint, status, key);
      this.pending.delete(fingerprint);
      return result;
    } catch (error) {
      if (error instanceof ApiError && !error.uncertain) this.pending.delete(fingerprint);
      throw error;
    }
  }

  patch = async <T>(path: string, body: unknown): Promise<T> =>
    read(await this.raw(path, {...json(body), method: "PATCH"}));

  upload = async <T>(bytes: Uint8Array, key: string): Promise<T> =>
    this.commit("/patient/uploads",{
      method: "POST", body: bytes as BodyInit, headers: { "Content-Type": "application/octet-stream" }
    },"upload-"+key,"/patient/uploads/status",key);

  post = async <T>(path: string, body?: unknown, key?: string): Promise<T> => {
    const init = json(body);
    const booking = path === "/patient/bookings/confirm";
    const care = /^\/(patient|doctor)\/(cases(?:\/[^/]+\/(?:read|messages|actions|repeat-visits|check-in))?|tasks\/[^/]+\/(?:completion|barriers|submissions|check-in)|reviews\/[^/]+\/decision|visits\/[^/]+\/tasks)$/.test(path);
    if (booking || care) {
      return this.commit(path,init,path+"\n"+init.body,booking ? "/patient/bookings/status" : "/"+this.role+"/operations/status",key);
    }
    const headers = new Headers(init.headers);
    headers.set("Idempotency-Key",key ?? this.newKey());
    return read<T>(await this.raw(path, {...init, headers}));
  };
}
