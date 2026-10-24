import { api } from "./api";

export type Wish = {
  id: number;
  name: string;
  price: number; // agorot
  saved: number;
  left: number;
  percent: number;
  days_of_line: number | null;
  link: string | null;
  created_at: string;
};

const json = (body: unknown): RequestInit => ({ body: JSON.stringify(body) });

export const wishesApi = {
  all: () => api<Wish[]>("/api/wishes"),
  add: (name: string, price: string, link?: string) => api<Wish[]>("/api/wishes", { method: "POST", ...json({ name, price, link: link || null }) }),
  edit: (id: number, name: string, price: string, link?: string | null) =>
    api<Wish[]>(`/api/wishes/${id}`, { method: "PUT", ...json({ name, price, link: link || null }) }),
  aside: (id: number, amount: string, takeBack = false) => api<Wish[]>(`/api/wishes/${id}/aside`, { method: "POST", ...json({ amount, take_back: takeBack }) }),
  bought: (id: number) => api<{ expense_id: number; amount: number; category_name: string | null }>(`/api/wishes/${id}/bought`, { method: "POST" }),
  remove: (id: number) => api<void>(`/api/wishes/${id}`, { method: "DELETE" }),
};
