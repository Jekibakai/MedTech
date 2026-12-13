import type { components } from "../api/schema";

type Models = components["schemas"];
export type Tokens = Models["Tokens"];
export type Access = Models["Access"];
export type Login = Models["LoginResult"];
export type FirstLogin = Models["FirstLogin"];
export type FirstLoginResult = Models["FirstLoginResult"];
export type Profile = Models["Profile"];
export type ProfileUpdate = Models["ProfileUpdate"];
export type Role = Models["Role"];
export type Entry = Models["Entry"];
export type Analysis = Models["Analysis"];
export type Document = Models["Document"];
export type Chart = Models["PatientChart"];
export type Task = Models["Task"] & { is_current?: boolean };
export type Case = Models["Case"] & { prescription_current?: boolean };
export type Topic = Case["topic"];
export type Message = Omit<Models["Message"], "event"> & {
  event: Models["Message"]["event"] | "voice";
  audio_id?: string | null;
};
export type Contact = Models["Contact"] & {
  policy: Models["Contact"]["policy"] & { fee?: string };
  policy_version?: number;
};
export type Receipt = Models["Receipt"];
export type Barrier = Models["ReportBarrier"]["reason"];
export type Slot = Models["Slot"];
export type Preview = Models["BookingPreview"];
export type Visit = Models["Visit"];
export type Service = Models["Service"];
export type Doctor = Models["Doctor"];
export type Appointment = Models["Appointment"];
export type Chat = Models["ChatReply"];

export type Scope = { role: Role; clinicId: string; branchId: string; clinic: string; branch: string; features: string[] };
export type Language = (ru: string, kk: string) => string;
export type Source = { visitId?: string; taskId?: string; analysisId?: string; topic: Topic };
export type Repeat = { caseId: string; sequence: number };
export type Page =
  | { name: "plan" | "results" | "messages" | "more" | "profile" | "records" | "angime" | "schedule" | "stage3" | "stage4" | "stage5" }
  | { name: "stage6"; visitId?: string }
  | { name: "task"; id: string; section?: "barrier" | "result" }
  | { name: "thread"; id: string }
  | { name: "ask"; source: Source }
  | { name: "opinions" | "sharing" }
  | { name: "consult"; patientId: string; visitId: string; caseId?: string }
  | { name: "chart"; patientId: string; visitId?: string }
  | { name: "history"; visitId: string }
  | { name: "slots"; serviceId?: string; repeat?: Repeat; reschedule?: string }
  | { name: "confirm"; slotId: string; repeat?: Repeat; reschedule?: string }
  | { name: "visit"; id: string };
