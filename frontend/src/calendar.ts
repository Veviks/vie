import { api } from "./api";

export type CalendarEvent = {
  id: string;
  title: string;
  start: string | null;
  end: string | null;
  all_day: boolean;
  location: string | null;
  is_workout: boolean;
  is_next: boolean;
};

export type CalendarToday = { connected: boolean; available: boolean; events: CalendarEvent[] };

export const calendarApi = {
  today: () => api<CalendarToday>("/api/calendar/today"),
};
