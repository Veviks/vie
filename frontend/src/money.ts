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
  start: string;
  end: string;
  offset: number;
  has_earlier: boolean;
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
  cycle_start: string;
  cycle_end: string;
  days_in_cycle: number;
  day_of_cycle: number;
  last_cycle_same_point: number | null;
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
  next_start: string; // first day of next month
  next_total: number | null; // next month's planned total, if planned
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

export type MonthSummary = {
  start: string;
  end: string;
  current: boolean;
  total: number;
  change: number | null;
  categories: { name: string; spent: number; change: number | null }[];
  budget: number | null;
  review: string | null;
};

export type MonthReview = { start: string; end: string; spent: number; budget: number; text: string | null };

/** This month so far against the average of up to 3 past months by the same day. */
export type Compare = {
  day: number;
  months: number;
  spent: number;
  usual: number | null;
  categories: { id: number | null; name: string; spent: number; usual: number | null }[];
  last_month: MonthReview | null;
};

/** Last week, Sunday to Saturday. */
export type MoneyWeek = {
  start: string;
  end: string;
  spent: number;
  usual: number | null;
  biggest_day: string;
  biggest_day_spent: number;
  no_spend_days: number;
  late_total: number;
  late_count: number;
  workout_day: number | null; // a typical day with a workout, when it clearly differs
  other_day: number | null;
  text: string;
};

export type RiskyHours = { start: string | null; learned: boolean };

export type History = { cycle_day: number; months: MonthSummary[] };

export type Budgets = { data_days: number; suggestions_after_days: number; rows: BudgetRow[] };

export type NextBudgetRow = { id: number; name: string; budget: number; planned: number | null; spent: number; projection: number };

export type NextBudgets = { start: string; end: string; planned: boolean; rows: NextBudgetRow[] };

export type ExpenseChanges = { name?: string; amount?: string; category_id?: number; always_sort_here?: boolean };

const json = (body: unknown): RequestInit => ({ body: JSON.stringify(body) });

export const moneyApi = {
  categories: () => api<Category[]>("/api/categories"),
  deleteCategory: (id: number) => api<{ moved: number }>(`/api/categories/${id}`, { method: "DELETE" }),
  createCategory: (name: string) => api<Category>("/api/categories", { method: "POST", ...json({ name }) }),
  renameCategory: (id: number, name: string) => api<Category>(`/api/categories/${id}`, { method: "PATCH", ...json({ name }) }),
  quickLog: (text: string) => api<Expense>("/api/expenses/quick", { method: "POST", ...json({ text }) }),
  today: () => api<MoneyToday>("/api/money/today"),
  month: (params: { offset?: number; search?: string; categoryId?: number | null }) => {
    const query = new URLSearchParams();
    if (params.offset) query.set("offset", String(params.offset));
    if (params.search?.trim()) query.set("search", params.search.trim());
    if (params.categoryId != null) query.set("category_id", String(params.categoryId));
    return api<ExpenseMonth>(`/api/expenses?${query}`);
  },
  update: (id: number, changes: ExpenseChanges) => api<Expense>(`/api/expenses/${id}`, { method: "PATCH", ...json(changes) }),
  remove: (id: number) => api<void>(`/api/expenses/${id}`, { method: "DELETE" }),
  pace: () => api<Pace>("/api/money/pace"),
  history: () => api<History>("/api/money/history"),
  compare: () => api<Compare>("/api/money/compare"),
  week: () => api<MoneyWeek | null>("/api/money/week"),
  riskyHours: () => api<RiskyHours>("/api/money/risky-hours"),
  budgets: () => api<Budgets>("/api/budgets"),
  saveBudgets: (budgets: { category_id: number; amount: string }[]) => api<Budgets>("/api/budgets", { method: "PUT", ...json({ budgets }) }),
  nextBudgets: () => api<NextBudgets>("/api/budgets/next"),
  saveNextBudgets: (budgets: { category_id: number; amount: string }[]) => api<NextBudgets>("/api/budgets/next", { method: "PUT", ...json({ budgets }) }),
  clearNextBudgets: () => api<NextBudgets>("/api/budgets/next", { method: "DELETE" }),
  reaction: (id: number) => api<Reaction>(`/api/expenses/${id}/reaction`, { method: "POST" }),
  harshness: () => api<{ money_harshness: Harshness }>("/api/settings").then((s) => s.money_harshness),
  setHarshness: (value: Harshness) => api<{ money_harshness: Harshness }>("/api/settings", { method: "PATCH", ...json({ money_harshness: value }) }),
};
