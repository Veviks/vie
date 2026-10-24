import { api } from "./api";

export type Task = { id: number; list_id: number; text: string; done_at: string | null; due_at: string | null; in_calendar: boolean };
export type TaskList = { id: number; name: string; open_count: number };

const json = (body: unknown): RequestInit => ({ body: JSON.stringify(body) });

export const tasksApi = {
  list: (listId?: number) => api<Task[]>(listId ? `/api/tasks?list_id=${listId}` : "/api/tasks"),
  add: (text: string, dueAt?: string | null, listId?: number) =>
    api<Task>("/api/tasks", { method: "POST", ...json({ text, due_at: dueAt ?? null, ...(listId ? { list_id: listId } : {}) }) }),
  setDone: (id: number, done: boolean) => api<Task>(`/api/tasks/${id}`, { method: "PATCH", ...json({ done }) }),
  remove: (id: number) => api<void>(`/api/tasks/${id}`, { method: "DELETE" }),
};

export const listsApi = {
  all: () => api<TaskList[]>("/api/task-lists"),
  create: (name: string) => api<TaskList[]>("/api/task-lists", { method: "POST", ...json({ name }) }),
  rename: (id: number, name: string) => api<TaskList[]>(`/api/task-lists/${id}`, { method: "PATCH", ...json({ name }) }),
  remove: (id: number) => api<TaskList[]>(`/api/task-lists/${id}`, { method: "DELETE" }),
};
