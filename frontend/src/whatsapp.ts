import { api } from "./api";

export type WhatsAppStatus = {
  available: boolean;
  connected: boolean;
  number: string | null;
  vie_number: string | null;
};

export type WhatsAppCode = {
  code: string;
  expires_at: string;
  vie_number: string | null;
  link: string | null;
};

export const whatsappApi = {
  status: () => api<WhatsAppStatus>("/api/whatsapp"),
  code: () => api<WhatsAppCode>("/api/whatsapp/code", { method: "POST" }),
  disconnect: () => api<void>("/api/whatsapp", { method: "DELETE" }),
};
