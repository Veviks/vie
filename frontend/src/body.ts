import { api } from "./api";

export type Exercise = { name: string; sets: number; reps: string };
export type RoutineItem = {
  id: number;
  weekday: number; // 0 = Monday
  workout_type: string;
  time: string | null; // "18:00:00"
  duration_min: number;
  exercises: Exercise[];
};
export type RoutineInput = Omit<RoutineItem, "id">;
export type PlanStatus = "planned" | "done" | "skipped" | "rest";
export type Plan = { date: string; status: PlanStatus; swapped: boolean; workout: RoutineItem | null };
export type MealType = "breakfast" | "lunch" | "dinner" | "snack";
export type Meal = {
  id: number;
  meal_type: MealType;
  description: string;
  eaten_at: string;
  feeling: string | null;
  calories: number | null;
  calories_source: "estimate" | "photo" | "manual" | null;
};
export type CaloriesToday = { tracking: boolean; target: number | null; eaten: number; unknown: number };
export type BodyToday = {
  today: Plan;
  week: Plan[];
  done_this_week: number;
  planned_this_week: number;
  session_number: number | null;
  body_line: string | null;
  meals: Meal[];
  tip: string | null;
  calories: CaloriesToday;
};

export const FEELINGS = ["energized", "steady", "heavy", "tired", "hungry"] as const;
export const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

const json = (body: unknown): RequestInit => ({ body: JSON.stringify(body) });

export const bodyApi = {
  today: () => api<BodyToday>("/api/body/today"),
  routine: () => api<RoutineItem[]>("/api/body/routine"),
  addItem: (item: RoutineInput) => api<RoutineItem>("/api/body/routine", { method: "POST", ...json(item) }),
  changeItem: (id: number, item: RoutineInput) => api<RoutineItem>(`/api/body/routine/${id}`, { method: "PUT", ...json(item) }),
  removeItem: (id: number) => api<void>(`/api/body/routine/${id}`, { method: "DELETE" }),
  finish: () => api<Plan>("/api/body/sessions/finish", { method: "POST" }),
  skip: () => api<Plan>("/api/body/sessions/skip", { method: "POST" }),
  swap: (routineItemId: number | null) => api<Plan>("/api/body/sessions/swap", { method: "POST", ...json({ routine_item_id: routineItemId }) }),
  undo: () => api<Plan>("/api/body/sessions/undo", { method: "POST" }),
  addMeal: (description: string, eatenAt?: string) =>
    api<Meal>("/api/body/meals", { method: "POST", ...json(eatenAt ? { description, eaten_at: eatenAt } : { description }) }),
  changeMeal: (id: number, changes: {
      description?: string;
      meal_type?: MealType;
      eaten_at?: string;
      feeling?: string;
      clear_feeling?: boolean;
      calories?: number;
      clear_calories?: boolean;
    }) =>
    api<Meal>(`/api/body/meals/${id}`, { method: "PATCH", ...json(changes) }),
  addMealPhoto: (image: string, mediaType: string, eatenAt?: string) =>
    api<Meal>("/api/body/meals/photo", { method: "POST", ...json({ image, media_type: mediaType, ...(eatenAt ? { eaten_at: eatenAt } : {}) }) }),
  estimateMeal: (id: number) => api<Meal>(`/api/body/meals/${id}/estimate`, { method: "POST" }),
  removeMeal: (id: number) => api<void>(`/api/body/meals/${id}`, { method: "DELETE" }),
};

const capital = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
export const feelingLabel = capital;
export const mealLabel = (t: MealType) => capital(t);

/** "18:00:00" -> "6:00 PM" */
export function clock(t: string): string {
  const [h, m] = t.split(":").map(Number);
  return new Intl.DateTimeFormat("en-US", { hour: "numeric", minute: "2-digit", timeZone: "UTC" }).format(new Date(Date.UTC(2000, 0, 1, h, m)));
}

/** "3 × 12" or "3 sets" */
export const setsLabel = (e: Exercise) => (e.reps ? `${e.sets} × ${e.reps}` : `${e.sets} ${e.sets === 1 ? "set" : "sets"}`);

/** "~550 kcal" for an estimate, "550 kcal" for the user's own number. */
export const kcal = (m: Pick<Meal, "calories" | "calories_source">) =>
  m.calories === null ? null : `${m.calories_source === "manual" ? "" : "~"}${m.calories.toLocaleString("en-US")} kcal`;

/** Shrink a photo to at most 1024px and re-encode as JPEG (also turns iPhone HEIC into JPEG). */
export async function photoForUpload(file: File): Promise<{ data: string; type: string }> {
  const url = URL.createObjectURL(file);
  try {
    const img = await new Promise<HTMLImageElement>((resolve, reject) => {
      const el = new Image();
      el.onload = () => resolve(el);
      el.onerror = () => reject(new Error("Couldn't open that photo."));
      el.src = url;
    });
    const scale = Math.min(1, 1024 / Math.max(img.naturalWidth, img.naturalHeight));
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(img.naturalWidth * scale);
    canvas.height = Math.round(img.naturalHeight * scale);
    canvas.getContext("2d")!.drawImage(img, 0, 0, canvas.width, canvas.height);
    return { data: canvas.toDataURL("image/jpeg", 0.82).split(",")[1], type: "image/jpeg" };
  } finally {
    URL.revokeObjectURL(url);
  }
}
