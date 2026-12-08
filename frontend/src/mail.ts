import { api, loginUrl } from "./api";

export type MailItem = {
  id: string;
  sender: string;
  subject: string;
  why: string;
  needs_you: boolean;
  due: string | null;
  amount: string | null;
  received_at: string;
};

export type Mail = {
  connected: boolean;
  headline: string | null;
  items: MailItem[];
  checked_at: string | null;
};

export const mailApi = {
  today: () => api<Mail>("/api/mail"),
  refresh: () => api<Mail>("/api/mail/refresh", { method: "POST" }),
};

/** Google asks once more, now including read-only Gmail. */
export const connectGmailUrl = `${loginUrl}?gmail=true`;
