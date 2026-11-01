import { api } from "./api";

export type Exercise = { name: string; sets: number; reps: string };
export type RoutineItem = {
  id: number;
  weekday: number | null; // usual day, 0 = Monday; null = any day
  workout_type: string;
  time: string | null; // "18:00:00"
  duration_min: number;
  exercises: Exercise[];
};
export type RoutineInput = Omit<RoutineItem, "id">;
export type WorkoutLog = {
  id: number;
  date: string;
  at: string | null; // "18:00:00"
  workout_type: string;
  duration_min: number | null;
  routine_item_id: number | null;
  notes: string | null;
};
export type WorkoutInput = {
  date: string;
  workout_type?: string;
  routine_item_id?: number;
  at?: string | null;
  duration_min?: number | null;
  notes?: string | null;
};
export type BodyDay = {
  date: string;
  workouts: WorkoutLog[];
  usual: RoutineItem | null;
};
export type MealType = "breakfast" | "lunch" | "dinner" | "snack";
export type Meal = {
  id: number;
  meal_type: MealType;
  description: string;
  eaten_at: string;
  feeling: string | null;
  calories: number | null;
  calories_source: "estimate" | "photo" | "manual" | null;
  protein_g: number | null;
  carbs_g: number | null;
  fat_g: number | null;
  veg_servings: number | null;
};
export type Plate = { calories: number; target: number | null; protein_g: number; carbs_g: number; fat_g: number; veg_servings: number; protein_ref: number | null; unestimated: number };
export type FoodDay = { meals: number; first_at: string | null; last_at: string | null; longest_gap_h: number | null; plate: Plate | null; text: string | null };
export type FoodWeek = {
  start: string;
  end: string;
  days_logged: number;
  late_start_days: number;
  late_days: number;
  long_gap_days: number;
  avg_first: string | null;
  avg_last: string | null;
  tracking: boolean;
  avg_calories: number | null;
  target: number | null;
  near_target_days: number | null;
  avg_protein: number | null;
  protein_ref: number | null;
  protein_days: number | null;
  avg_veg: number | null;
  veg_days: number | null;
  text: string | null;
};
export type FoodInsights = { today: FoodDay; week: FoodWeek | null };
export type CaloriesToday = {
  tracking: boolean;
  target: number | null;
  eaten: number;
  unknown: number;
};
export type BodyToday = {
  today: string;
  week: BodyDay[];
  done_this_week: number;
  goal: number | null;
  suggestion: RoutineItem | null;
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
  changeItem: (id: number, item: RoutineInput) =>
    api<RoutineItem>(`/api/body/routine/${id}`, {
      method: "PUT",
      ...json(item),
    }),
  removeItem: (id: number) => api<void>(`/api/body/routine/${id}`, { method: "DELETE" }),
  workouts: (days = 28) => api<WorkoutLog[]>(`/api/body/workouts?days=${days}`),
  logWorkout: (w: WorkoutInput) => api<WorkoutLog>("/api/body/workouts", { method: "POST", ...json(w) }),
  changeWorkout: (id: number, w: WorkoutInput & { workout_type: string }) => api<WorkoutLog>(`/api/body/workouts/${id}`, { method: "PUT", ...json(w) }),
  removeWorkout: (id: number) => api<void>(`/api/body/workouts/${id}`, { method: "DELETE" }),
  addMeal: (description: string, eatenAt?: string) =>
    api<Meal>("/api/body/meals", {
      method: "POST",
      ...json(eatenAt ? { description, eaten_at: eatenAt } : { description }),
    }),
  changeMeal: (
    id: number,
    changes: {
      description?: string;
      meal_type?: MealType;
      eaten_at?: string;
      feeling?: string;
      clear_feeling?: boolean;
      calories?: number;
      clear_calories?: boolean;
    },
  ) => api<Meal>(`/api/body/meals/${id}`, { method: "PATCH", ...json(changes) }),
  addMealPhoto: (image: string, mediaType: string, eatenAt?: string) =>
    api<Meal>("/api/body/meals/photo", {
      method: "POST",
      ...json({
        image,
        media_type: mediaType,
        ...(eatenAt ? { eaten_at: eatenAt } : {}),
      }),
    }),
  estimateMeal: (id: number) => api<Meal>(`/api/body/meals/${id}/estimate`, { method: "POST" }),
  foodInsights: () => api<FoodInsights>("/api/body/food-insights"),
  removeMeal: (id: number) => api<void>(`/api/body/meals/${id}`, { method: "DELETE" }),
};

const capital = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
export const feelingLabel = capital;
export const mealLabel = (t: MealType) => capital(t);

/** "18:00:00" -> "6:00 PM" */
export function clock(t: string): string {
  const [h, m] = t.split(":").map(Number);
  return new Intl.DateTimeFormat("en-US", {
    hour: "numeric",
    minute: "2-digit",
    timeZone: "UTC",
  }).format(new Date(Date.UTC(2000, 0, 1, h, m)));
}

/** "Pilates, 50 min" */
export const workoutLabel = (w: Pick<WorkoutLog, "workout_type" | "duration_min">) => (w.duration_min ? `${w.workout_type}, ${w.duration_min} min` : w.workout_type);

/** "3 × 12" or "3 sets" */
export const setsLabel = (e: Exercise) => (e.reps ? `${e.sets} × ${e.reps}` : `${e.sets} ${e.sets === 1 ? "set" : "sets"}`);

/** "~550 kcal" for an estimate, "550 kcal" for the user's own number. */
export const kcal = (m: Pick<Meal, "calories" | "calories_source">) => (m.calories === null ? null : `${m.calories_source === "manual" ? "" : "~"}${m.calories.toLocaleString("en-US")} kcal`);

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
    return {
      data: canvas.toDataURL("image/jpeg", 0.82).split(",")[1],
      type: "image/jpeg",
    };
  } finally {
    URL.revokeObjectURL(url);
  }
}

/** When a JPEG was taken, from its EXIF data ("2026:11:01 13:05:22", the camera's local time). */
export async function photoTakenAt(file: File): Promise<{ date: string; time: string } | null> {
  try {
    const view = new DataView(await file.slice(0, 256 * 1024).arrayBuffer());
    if (view.getUint16(0) !== 0xffd8) return null; // not a JPEG
    let at = 2;
    while (at + 4 < view.byteLength) {
      const marker = view.getUint16(at);
      const size = view.getUint16(at + 2);
      if (marker === 0xffe1 && view.getUint32(at + 4) === 0x45786966) return readExif(view, at + 10);
      if ((marker & 0xff00) !== 0xff00) return null;
      at += 2 + size;
    }
  } catch {
    /* unreadable: no time */
  }
  return null;
}

function readExif(view: DataView, tiff: number): { date: string; time: string } | null {
  const little = view.getUint16(tiff) === 0x4949;
  const u16 = (o: number) => view.getUint16(o, little);
  const u32 = (o: number) => view.getUint32(o, little);
  const find = (ifd: number, tag: number): number | null => {
    const count = u16(ifd);
    for (let i = 0; i < count; i++) {
      const entry = ifd + 2 + i * 12;
      if (u16(entry) === tag) return entry;
    }
    return null;
  };
  const ifd0 = tiff + u32(tiff + 4);
  const exifPointer = find(ifd0, 0x8769);
  const original = exifPointer !== null ? find(tiff + u32(exifPointer + 8), 0x9003) : null;
  const entry = original ?? find(ifd0, 0x0132); // DateTimeOriginal, else DateTime
  if (entry === null) return null;
  const start = tiff + u32(entry + 8);
  let text = "";
  for (let i = 0; i < 19; i++) text += String.fromCharCode(view.getUint8(start + i));
  const match = /^(\d{4}):(\d{2}):(\d{2}) (\d{2}):(\d{2})/.exec(text);
  return match ? { date: `${match[1]}-${match[2]}-${match[3]}`, time: `${match[4]}:${match[5]}` } : null;
}
