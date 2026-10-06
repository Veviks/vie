import { api } from "./api";

export type Task = { id: number; text: string; done_at: string | null };

const json = (body: unknown): RequestInit => ({ body: JSON.stringify(body) });

export const tasksApi = {
  list: () => api<Task[]>("/api/tasks"),
  add: (text: string) => api<Task>("/api/tasks", { method: "POST", ...json({ text }) }),
  setDone: (id: number, done: boolean) => api<Task>(`/api/tasks/${id}`, { method: "PATCH", ...json({ done }) }),
  remove: (id: number) => api<void>(`/api/tasks/${id}`, { method: "DELETE" }),
};
