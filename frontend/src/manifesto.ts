import { api } from "./api";

export type Pillar = {
  id: number;
  date: string;
  name: string;
  today_line: string;
  source_quote: string | null;
  reason: string | null;
  committed: boolean;
};

export type Manifesto = { text: string; version: number; updated_at: string | null; word_count: number; max_words: number };

export const manifestoApi = {
  get: () => api<Manifesto>("/api/manifesto"),
  save: (text: string) =>
    api<{ manifesto: Manifesto; pillars: Pillar[] }>("/api/manifesto", { method: "PUT", body: JSON.stringify({ text }) }),
  pillars: () => api<Pillar[]>("/api/pillars/today"),
  commit: (id: number) => api<Pillar>(`/api/pillars/${id}/commit`, { method: "POST" }),
};
