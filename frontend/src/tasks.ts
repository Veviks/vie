import { api } from "./api";

export type Task = { id: number; text: string; done_at: string | null; due_at: string | null; in_calendar: boolean };

const json = (body: unknown): RequestInit => ({ body: JSON.stringify(body) });

export const tasksApi = {
  list: () => api<Task[]>("/api/tasks"),
  add: (text: string, dueAt?: string | null) => api<Task>("/api/tasks", { method: "POST", ...json({ text, due_at: dueAt ?? null }) }),
  setDone: (id: number, done: boolean) => api<Task>(`/api/tasks/${id}`, { method: "PATCH", ...json({ done }) }),
  remove: (id: number) => api<void>(`/api/tasks/${id}`, { method: "DELETE" }),
};
