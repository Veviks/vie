import { api } from "./api";

export type Category = { id: number; name: string; monthly_budget: number; sort_order: number };

export type Expense = {
  id: number;
  name: string;
  amount: number;
  category_id: number | null;
  category_name: string | null;
  occurred_at: string;
  needs_review: boolean;
  always_sort_here: boolean;
};

export type ExpenseMonth = {
  year: number;
  month: number;
  total: number;
  count: number;
  days: { date: string; total: number; expenses: Expense[] }[];
};

export type MoneyToday = {
  today_total: number;
  week_total: number;
  by_category: { category_id: number | null; name: string; amount: number }[];
  expenses: Expense[];
};

export type Reaction = { text: string; source: "claude" | "template" };

export type Harshness = "soft" | "direct" | "brutal";

export type CategoryPace = {
  id: number;
  name: string;
  budget: number;
  spent: number;
  projection: number;
  ahead: boolean;
  over: boolean;
};

export type Pace = {
  today: string;
  days_in_month: number;
  days_left: number;
  has_budgets: boolean;
  total_budget: number;
  spent_month: number;
  left: number;
  daily_line: number;
  spent_today: number;
  today_left: number;
  spent_week: number;
  week_budget: number;
  uncategorized: number;
  categories: CategoryPace[];
};

export type BudgetRow = {
  id: number;
  name: string;
  budget: number;
  spent: number;
  ahead: boolean;
  projection: number;
  pushback: string | null;
  suggestion: number | null;
};

export type Budgets = { data_days: number; suggestions_after_days: number; rows: BudgetRow[] };

export type ExpenseChanges = { name?: string; amount?: string; category_id?: number; always_sort_here?: boolean };

const json = (body: unknown): RequestInit => ({ body: JSON.stringify(body) });

export const moneyApi = {
  categories: () => api<Category[]>("/api/categories"),
  createCategory: (name: string) => api<Category>("/api/categories", { method: "POST", ...json({ name }) }),
  quickLog: (text: string) => api<Expense>("/api/expenses/quick", { method: "POST", ...json({ text }) }),
  today: () => api<MoneyToday>("/api/money/today"),
  month: (params: { search?: string; categoryId?: number | null }) => {
    const query = new URLSearchParams();
    if (params.search?.trim()) query.set("search", params.search.trim());
    if (params.categoryId != null) query.set("category_id", String(params.categoryId));
    return api<ExpenseMonth>(`/api/expenses?${query}`);
  },
  update: (id: number, changes: ExpenseChanges) => api<Expense>(`/api/expenses/${id}`, { method: "PATCH", ...json(changes) }),
  remove: (id: number) => api<void>(`/api/expenses/${id}`, { method: "DELETE" }),
  pace: () => api<Pace>("/api/money/pace"),
  budgets: () => api<Budgets>("/api/budgets"),
  saveBudgets: (budgets: { category_id: number; amount: string }[]) =>
    api<Budgets>("/api/budgets", { method: "PUT", ...json({ budgets }) }),
  reaction: (id: number) => api<Reaction>(`/api/expenses/${id}/reaction`, { method: "POST" }),
  harshness: () => api<{ money_harshness: Harshness }>("/api/settings").then((s) => s.money_harshness),
  setHarshness: (value: Harshness) =>
    api<{ money_harshness: Harshness }>("/api/settings", { method: "PATCH", ...json({ money_harshness: value }) }),
};
