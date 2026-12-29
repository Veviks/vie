# Vie — project brief

This file is the source of truth for building Vie. Read it at the start of every session. When a decision here conflicts with a guess, follow this file. When something is missing, ask Eva before inventing it.

Designs: Eva's private design canvas, with every screen below and the design tokens. The link isn't kept in this repo; ask Eva.

---

## 0. Current status (December 29, 2026)

Vie is live, and milestones 1–11 are built, plus the 2027 redesign (see "The 2027 redesign" in §5).

| Piece | Where |
|---|---|
| Code | GitHub `Veviks/vie`. Lint, migration, test and build checks run on every push (`.github/workflows/checks.yml`). |
| Backend and Postgres | Railway project `vie`. A push to `main` that changes the backend deploys it once the checks pass. |
| Frontend | Vercel, deployed by hand from the repo root: `vercel deploy --prod`. |
| Demo | `/demo` on the live site (see "Demo" in §5). |
| WhatsApp | Built, but paused: the Twilio trial can't reach the sandbox settings. |

Settings and commands for running it: `docs/operations.md`. A new data source, or a new service that receives user data, must be added to the privacy policy (`backend/app/pages/privacy.html`) in the same change.

---

## 1. What Vie is

Vie is a personal assistant app that keeps its user on track with money, body, mind and love. The user writes a free-form manifesto, and an AI agent (Claude) turns it into daily "pillars" and reminders. It sends reinforcement notifications through the day, harsh money alerts that stop impulse spending, and insights that connect the dots across spending, workouts and calendar.

The name: Eva means life, and Vie is "life" in French. The tagline is "A whole life, and you on it."

Personality: a soft, clean, playful look, with tough love inside. The design is delicate. The money alerts are blunt.

Owner and admin: Eva (backend developer, Python/FastAPI, works on macOS). First user: Eva. Next: a few friends, invite-only.

---

## 2. Users and access

- **Invite-only.** There is no public signup. Only the admin creates users.
- **Sign in with Google is the only login method.** The same OAuth flow also grants access to read and edit Google Calendar.
- **Allowlist check:** after the Google callback, look up the email in `users`. If it isn't there, reject the login with the "You're not on the list yet" screen and create nothing.
- **Admin CLI:** `python -m app.admin create-user <email> "<name>"`, plus `list-users` and `disable-user <email>`. Users have an `is_admin` flag, and Eva is admin.
- **First login with an incomplete profile** goes straight to the onboarding questionnaire.
- **Every table that holds user data has a `user_id`.** Every query is scoped to the current user through a FastAPI dependency. There are tests proving one user can never read or write another user's data.
- **Google OAuth app:** set its publishing status to "In production" (an unverified app is fine for a few friends). In "Testing" status, refresh tokens for calendar scopes expire every 7 days.
- **Admin visibility:** the admin can technically see the database. This is disclosed to friends in onboarding.

---

## 3. Stack and hosting

| Layer | Choice |
|---|---|
| Backend | FastAPI, Python 3.12, Pydantic v2 |
| ORM and migrations | SQLAlchemy 2.x (typed, `Mapped[...]`), Alembic. Every schema change goes through a migration. |
| Database | Postgres on Railway, in the same project as the backend. Eva inspects it with pgAdmin. |
| Scheduling | APScheduler running inside the FastAPI process. The host must be **always-on**; sleeping free tiers break scheduled notifications. |
| Push | Web Push with `pywebpush` and VAPID keys. On iPhone this only works after the PWA is added to the Home Screen (iOS 16.4+). |
| AI | Anthropic Python SDK, called **only from the backend**. The API key never reaches the client. Use the current recommended Claude model from docs.claude.com rather than hardcoding an old one. |
| Calendar | Google Calendar API through the same Google OAuth (Authlib). Refresh tokens are stored encrypted. |
| Frontend | React + Vite + TypeScript as an installable PWA (`vite-plugin-pwa`), hosted on Vercel. |
| Hosting | Railway for the backend and Postgres, with autodeploy from GitHub. |

Repo layout:

```
backend/
  app/
    main.py           # FastAPI app, routers, scheduler startup
    config.py         # settings from env
    db.py             # engine, session
    models/           # SQLAlchemy models
    schemas/          # Pydantic
    routers/          # auth, expenses, budgets, manifesto, body, alerts, onboarding
    services/         # agent (Claude), pace, notifications, calendar, push
    jobs/             # scheduled jobs
    admin.py          # CLI
  alembic/
  tests/
frontend/
  src/ (screens, components, design tokens)
CLAUDE.md
```

Environment variables: `DATABASE_URL`, `ANTHROPIC_API_KEY`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `OAUTH_REDIRECT_URL`, `SESSION_SECRET`, `TOKEN_ENCRYPTION_KEY`, `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, `VAPID_CONTACT`, `FRONTEND_URL`, `DAILY_AI_CALL_LIMIT`, and for WhatsApp `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_WHATSAPP_FROM` (optional `WHATSAPP_PROVIDER`, default `twilio`; `AI_MODEL_ASK`).

---

## 4. Data model

Store money as **integer agorot** (minor units), never floats. Store timestamps in UTC, and give each user a timezone (default `Asia/Jerusalem`).

- `users`: id, email (unique), name, is_admin, is_active, timezone, onboarding_completed_at, created_at
- `user_settings`: user_id, wake_time, sleep_time, quiet_hours_start/end, reminder_times (array), reminder_tone (`gentle|balanced|tough_love`), money_harshness (`soft|direct|brutal`), smart toggles (before_workouts, after_purchase, ahead_of_pace, late_night, weekly_insight)
- `oauth_tokens`: user_id, provider, encrypted refresh token, scopes, expires_at
- `push_subscriptions`: user_id, endpoint, keys, user_agent, created_at
- `categories`: user_id, name, monthly_budget (agorot), sort_order, archived
- `expenses`: user_id, description, clean_name, amount (agorot), category_id, occurred_at, category_confidence (0–1), needs_review (bool, shown as the "Check" tag), source (`quick_log|edit`)
- `category_rules`: user_id, pattern, category_id. Created by "Always sort X here", and applied **before** calling Claude.
- `manifestos`: user_id, text, version, updated_at (keep the history)
- `pillars`: user_id, date, name (Love, Money, Body, Mind, or new ones from the text), today_line, source_quote (from the manifesto), reason (context such as "lower body workout at 6 PM"), sort_order
- `notifications`: user_id, type, title, body, scheduled_for, sent_at, read_at, deep_link, feedback (`ok|planned|null`), topic (what a reminder was about, like `task:12`), dedupe_key
- `routine_items`: user_id, weekday, workout_type, time, duration_min, exercises (json: name, sets, reps)
- `workout_sessions`: user_id, date, routine_item_id, status (`planned|done|skipped|swapped`)
- `meals`: user_id, meal_type, description, eaten_at, feeling (`energized|steady|heavy|...`)
- `insights`: user_id, period, kind, text, data (json)
- `onboarding_states`: user_id, step, answers (json), completed_at
- `small_things`: user_id, area (`mind|love`), name, sort_order, archived; `small_thing_logs`: user_id, thing_id, date (one a day)
- `check_ins`: user_id, date (one a night), mood (0 heavy to 4 lovely), line, tomorrow, task_id
- `pauses` (Sit on it): user_id, name, price (agorot), ask_at, status, decided_at, expense_id
- `year_talks`: user_id, year, state (json: how far the talk got); `year_goals`: user_id, year, area (`money|body|mind|love|work|home`), title, measure (`money|count|workouts|no_spend|thing`), target, how, said, starts_on, thing_id; `year_goal_logs`: user_id, goal_id, date, amount
- `ai_usage`: user_id, date, calls, input_tokens, output_tokens. This enforces `DAILY_AI_CALL_LIMIT` per user.

---

## 5. Screens and behavior

All screens are on the design canvas. The UI is in English, mobile-first at 390px wide. The bottom nav has Home, Money, Body and Manifesto, with the active tab shown as a dark pill with its label. From December 26 to January 31 there's a fifth tab, the year itself ("2027").

### The 2027 redesign (added Dec 29 at Eva's request)
- **The four friends** (`frontend/src/friends.ts`, `services/crew.py`): Money is a coin, Body wears a sweatband, Mind is a cloud with glasses, Love is a heart. They have eyes, move, and look as happy as that part of the day is going. Code decides the face (level 0–4), compared with what the hour or weekday would expect, so nobody is behind in the morning. Work (star) and Home (house) appear only in year goals. The friends are not the pillars: pillars come from the manifesto and can be anything.
- **The living bubble** on Home holds the friends. Tapping one brings it to the middle with its number, its line for today and, for Mind and Love, its small things to tick.
- **Small things:** little daily habits for Mind and Love ("20 pages", "Call mom").
- **Tell Vie** (`services/tell.py`, `POST /api/tell`): one line for anything ("coffee 18, call mom at 7, ran 30 min"). It's sorted into expenses, to-dos, workouts and meals, with Undo; a question gets an answer.
- **Good night** (`/goodnight`, `services/check_ins.py`): offered on Home in the evening. How the day felt, one line about it, and tomorrow's one thing, which becomes a to-do. It opens with the evening summary.
- **Evening summary** (`services/day_recap.py`, `GET /api/check-in/recap`): how the day went, at the top of Good night and as a notification before bed. Code gathers spending against the day's line, workouts, small things, to-dos and the calendar; Claude (`day` job) says it once in the reminder tone, kept in `insights` (`day`) until the facts change. A day without a workout is a rest day, never a missed one. What the user writes at night is never sent to Claude.
- **Sit on it** (`/sit/:id`, `services/pauses.py`): the user says what they nearly bought, breathes with the coin, sees its cost in days of the daily line, and Vie asks again the next day at 10 AM. Let it go, put it on the wish list, or buy it (logs the expense).
- **The year** (`/year`, `services/year.py`, `year_questions.py`): Vie asks questions and builds the goals with the user from their own words. Nothing is saved until they approve it. After that: a dot for every day in its mood's color, and progress per goal. Outside the tab's weeks it opens from Manifesto.
- **Friends' progress is private.** Showing it to each other was left out; it needs an opt-in first.
- **Times** (`components/TimeField.tsx`): every time in the app is picked from a list. Moving an event's start moves its end and keeps the length; ends show how long the event would be. Use it for any new time field.
- **Motion and loading:** movement that must stay smooth on a phone is CSS (the friends' travel and float), not a frame loop. `useAsync(..., key)` and `kept.ts` keep what a screen last showed, so coming back to a tab never starts empty; it's cleared when the session changes. `Grow` glides a changing height, `leave()` slides a closing sheet away.
- **Text on a friend's color** uses `--face` for all of it: such a surface redefines `--text` and `--subtleText` (see the end of `life.css`).

### Home
- The header has an avatar initial, the date and a greeting for the hour, and notifications (bell with an unread dot).
- **The bubble** with the four friends, their four numbers, and one line from the friend who needs the user most.
- **The day line:** what happened and what's coming, from 6 AM to midnight. Dragging along it changes the light; it returns to now after 4 seconds.
- **Tell Vie,** then **To do.** In the evening, the good night card.
- **Manifesto card:** today's line, with "I'm on it" (logged as feedback) and "Open manifesto".
- **Today** from Google Calendar, with the next event highlighted.
- **Money today:** spent today, this week's total and a category bar. Then the **Workout and meals tiles** and **Mail**.

### Manifesto
- **"Write it your way":** a free text area, word count and Save. Saving triggers pillar regeneration.
- **"Your pillars today":** stacked blocks made by the agent, with Love included. Each has a name, one sentence for today, and a caption: either "From: {quote}" or "Because: {context}". Pillars are dynamic, so new topics in the text create new pillars.
- **Reminders:** times (toggle chips), tone (Gentle, Balanced, Tough love), and smart switches (before workouts, after logging spending).
- **Today:** reminders already sent and still to come.

### Money
- A Today / Week / Month toggle, Today first, over the coin: what's left, and what was spent.
- **Sit on it** card: what the user is waiting on, and how much they let go of this month.
- **Month overview:** spent of total budget, a progress bar, amount left, days to go, and the daily line ("About ₪82 a day keeps you on track").
- **Money pillar nudge:** shown when relevant.
- **Quick log,** with a confirmation of the category it was sorted into.
- **Budgets:** per category, spent of budget. Ahead-of-pace categories move to the top in pink, with a projection.
- **Money alerts card:** harshness (Soft, Direct, Brutal) and the trigger switches.
- **Today's list.**
- **Against your past months (added Nov 10 at Eva's request):** this month so far against "your usual", the average of up to 3 past months by the same day of the month (only months Vie has data for from their first week), per category, with a marker at the usual. Below it, last month's review. `services/month_review.py`.
- **Month review:** when a new month starts, last month's facts are kept in `insights` (`money_month`) *before* planned budgets switch in, so it's judged against its own budgets: total against budget, the month before and the usual, each category, top places, busiest weekday, late-night spending, no-spend days. Claude phrases it once in the money harshness (code computes every number). It goes out as a notification on one of the new month's first 3 days, 9 AM to 9 PM (switch: "Month review", `smart_month_review`), and shows on Money and on each month in Past months.

- **Your week in money (added Dec 29):** `services/money_week.py`. Last week, Sunday to Saturday: spent against the usual week (average of up to 4 before, at least 2), the biggest day, spending after 10 PM, no-spend days, and a typical (median) workout day against other days over 4 weeks, only when they clearly differ. Claude phrases it once in the money harshness (kept in `insights`, `money_week`, until the facts change). It needs a whole week of data with 3 expenses.
- **Late-night spending (added Dec 29):** `services/late_night.py`. A purchase in the user's risky hours gets a late-night reaction, and a `late_night` alert with feedback buttons in place of the after-purchase one. The hours: from 10 PM for the first three weeks if they answered "Late at night" in onboarding; then learned, from the earliest night hour with purchases on 3 different nights in 60 days, until 5 AM. Something marked "It was planned" doesn't count, and isn't nagged about again by name.

### Expenses (from Money)
- Month total, search, category filter chips, and lists grouped by day.
- Low-confidence expenses show a "Check" tag.

### Edit expense (bottom sheet)
- Name, amount, category grid (with "New category"), and an "Always sort '{x}' here" switch that creates a `category_rule`.
- Save, plus Delete (with confirmation).

### Edit budgets
- An amount per category, the total with a proportion bar, and "Add a category". Each category can be renamed ("Rename", `PATCH /api/categories/{id}`, added Dec 8; expenses, rules and plans follow by id) or deleted.
- **Pushback:** raising a category that's ahead of pace shows tough-love copy, with "Keep ₪X" or "Raise anyway". Suggestions only start after three weeks of real data.
- **Plan next month (added Nov 9 at Eva's request):** a This month / Next month toggle. Next month's amounts are saved in `budget_plans` (per category, for the next cycle's start) and switch in on the day that month starts (`services/budget_plans.roll_over`, run whenever pace is computed). This month is untouched; each row shows this month's budget, spending and pace as a guide. The Budgets card links to it and shows the planned total.

### Alerts inbox (from the bell)
- All notifications grouped by day, with unread markers and filters (All, Money, Reminders, Insights).
- Each alert deep-links to the right place.
- Harsh money alerts have feedback buttons, "OK, closing it" and "It was planned". Feedback is stored and used to tune future alerts; for example, purchases marked planned shouldn't trigger the same nag.

### Body
- **Workouts are flexible (changed Nov 1 at Eva's request):** no fixed weekly schedule to keep. The user sets a **weekly goal** ("4 workouts a week", `user_settings.weekly_workout_goal`) and **logs any workout** whenever they do it (`workout_logs`: any type, day, optional time, length and notes, several a day). Nothing is ever "missed" or "skipped".
- **This week strip:** days they moved, usual days still ahead, and "2 of 4 workouts" with a progress bar.
- **Today card:** a saved workout whose usual day is today is suggested ("Start workout" or "Something else") until anything is logged; then "You moved today" with what was done.
- **Saved workouts** (`routine_items`): one-tap templates with exercises. A usual day and time are optional; with them, Vie suggests it that day and sends the before-workout reminder.
- **Recent workouts:** the last two weeks, editable.
- **Food today:** meals in free text, each with a feeling tag and the time eaten ("at 10 eggs" works too). **No calorie or weight tracking by default.**
- **Calories (opt-in, added Oct 24 at Eva's request):** "Calories and food alerts" turns on tracking. Claude estimates each meal from its text or a plate photo (the photo is never stored); the user can correct it. The daily target is either the user's own number or calculated in code (`services/calorie_plan.py`: Mifflin-St Jeor x an activity factor from the routine's workouts a week, plus the goal; safety floors 1,200/1,500 kcal and never below resting when losing). Food alerts, each switchable and on by default once tracking is on: time to eat (5-hour gap), evening summary, over target (once a day). Food prompts never shame, never suggest restricting or compensating, and point to a dietitian for goals.
- **Food insights (added Nov 1 at Eva's request):** each estimate also carries protein, carbs, fat and vegetable servings (Claude per item; code adds them up and drops numbers that don't fit the calories). `services/food_insights.py` computes **today's read** (plate balance against a protein reference of 1.2 g/kg and 5 veg servings, first and last meal, longest gap) and a **7-day summary** (late starts, late dinners, long gaps, heavy feelings after late meals, average calories, protein and veg days). Claude phrases them (cached in `insights` until the facts change); the evening summary uses today's read, and the weekly one goes out Sunday 8 AM (weekly insight switch). Plate numbers only for users who track calories. Plate photos can come from the photo library; the photo's own time becomes the meal time.
- **"Before your workout" tip,** combining meals and calendar.

### Login, and Not invited
- Login: icon, "Vie", tagline, "Continue with Google", and an invite-only note.
- Not invited: "You're not on the list yet", showing the email, with "Try another account".

### Onboarding (first login)
1. **Welcome:** what the questionnaire covers, about 10 minutes, a privacy note, and "Let's start".
2. **Questionnaire:** a chat with the agent, with sections You, Money, Body, Food, Mind and love, Manifesto, Connect. Step progress shows out of 7, with "Finish later" (progress is saved) and "Skip this question". It supports multi-select chips and free text. The harshness choice shows real sample messages.
3. **Manifesto draft:** the agent drafts a manifesto from the answers and shows the pillars it found. Options: "Looks like me", "Rewrite it", or "I'll write my own".
4. **Your setup:** budgets, routine, reminders and pillars, each with "Looks good" and "Edit". Then the Home Screen install instructions (needed for push on iPhone), the notification permission, and "Start my app".

The questionnaire uses a **fixed checklist of required fields** in code. Claude handles the wording, follow-up questions and tone. At the end Claude returns **structured JSON** that maps to the tables above, and the backend validates it before writing. **The agent proposes; the user approves.**

Fields to collect: name, focus areas, wake and sleep times, work schedule; fixed bills, where money goes, impulse triggers (late night, bored, stressed, after payday), savings goal, harshness, and income (optional; without it, budgets come from spending); fitness goal, level, days and times, location, equipment, what they enjoy, and injuries or limitations; meals pattern, likes and avoids, what they want to change; what's hard right now, what they want more of, who they want more time with, how they want to talk to themselves.

### WhatsApp Q&A (added and built Nov 22 at Eva's request)
Eva messages Vie's WhatsApp number with a question, and Vie answers from her own data. It's questions only: nothing is logged or changed from WhatsApp (Claude says to use the app for that).
- **Provider:** the Twilio WhatsApp sandbox to start, behind `services/whatsapp.py` (`verify_signature`, `parse_incoming`, `send_text`). Switching to Meta's WhatsApp Cloud API means adding a provider there and setting `WHATSAPP_PROVIDER`; nothing else talks to the provider.
- **Webhook:** `POST /api/whatsapp/webhook`. The Twilio signature is checked against the public URL (scheme and host from Railway's forwarded headers) and anything that fails gets a 403. It answers Twilio at once with empty TwiML; the work runs in a background task, and the answer goes out through Twilio's API, so slow answers never time out.
- **Linking:** Account → WhatsApp → "Connect WhatsApp" shows a 6-character one-time code (10 minutes; only its hash is stored; a new code replaces the old one) with an Open WhatsApp link. Sending the code from a phone sets `users.whatsapp_number` (E.164, unique) and `whatsapp_verified_at`; a number belongs to one user at a time. "Disconnect" clears it and the kept messages. Unlinked or inactive numbers get one short "You're not on the list yet" reply an hour and nothing else, and at most 5 tries an hour (code guessing).
- **Answering:** the `ask` job (`services/whatsapp_chat.py`, `agent.converse`) uses tool use with read-only tools in `services/ask_tools.py`: `money_summary` (today, week, month, last_month, optional category), `list_expenses`, `workouts`, `meals`, `calendar`, `tasks`, `wishes`, `pillars_today`. Code computes, Claude writes: the tools return every number already worked out and formatted in ₪. The tools are bound to the linked user; Claude only picks the tool and its arguments. Meals show calorie and plate numbers only for users who track calories. Pillars are read, never made, from here.
- **Cost and limits:** every Claude round (a question is usually 2) counts in `ai_usage` toward `DAILY_AI_CALL_LIMIT`; `ask` isn't a background job. At the limit, or if Claude fails, a short template goes out instead. At most 5 rounds per question.
- **Context:** `whatsapp_messages` keeps the last 10 messages per user (with the Twilio message id, so a retried webhook isn't answered twice); the ones from the last 24 hours go to Claude, so "and last month?" works. Contents are never logged, only ids and counts.
- **Tone:** Vie's voice in the user's money harshness, the §6 tone rules (without the 2-sentence cap: up to 4 sentences or a 6-line list), English, with names kept as the user wrote them.
- **Twilio sandbox limits:** each phone must first send the sandbox's "join <words>" message, and Twilio only delivers free-form replies within 24 hours of the user's last message. Vie only ever replies, so that's always true.

### Mail (added and built Nov 23 at Eva's request)
A Mail card on Home says what in the last 24 hours of Gmail needs the user: replies, bills, dates.
- **Access:** read-only Gmail (`gmail.readonly`) on the same Google sign-in, asked for only when the user taps "Connect Gmail" (`/api/auth/login?gmail=true`; earlier scopes are kept). The Gmail API is enabled in the `vie-app` Google Cloud project; like `calendar.events`, the scope isn't listed on the consent screen, so Google shows its "unverified app" warning (fine for a few friends; no verification review).
- **Summary:** `services/mail.py` fetches inbox mail without promotions and social (sender, subject, a 200-character snippet), and Claude (`mail` job, Sonnet, a background job) picks at most 8 that matter: a line on each, whether it needs them, a due date and an amount if the email states them. Sender and subject come from Gmail, not Claude. Only the summary is kept, in `insights` (`mail_day`); never the emails or snippets. Claude is asked again only when the set of emails changed; opening the card refreshes at most every 30 minutes, "Check again" every 2.
- **Morning summary:** a `mail_summary` notification at 8 AM local when something matters (switch: "Morning summary", `smart_mail_summary`), deep-linking to the card.
- **On WhatsApp:** not yet (WhatsApp is paused: the Twilio trial can't reach the sandbox settings).

### Demo (added Dec 23 at Eva's request, for her CV)
"Try the demo" on Login, or the shareable link `/demo`, opens Vie with a made-up person's data ("Maya"). No sign-in.
- **A private account per visitor** (`services/demo.py`, `POST /api/auth/demo`): a user row with `demo_expires_at`, in the visitor's timezone, filled with dates relative to now. Deleted on "Leave", or after `DEMO_HOURS` (24) by the cleanup job. It's the real app: visitors can log, edit and delete anything.
- **Never reaches the outside:** Claude's replies are saved ones filled with the visitor's real numbers (`demo_answers.py`; the note on Home says they're samples), the calendar is our own rows (`demo_calendar.py`), Mail is a sample, and push, WhatsApp linking and plate photos are off. Scheduled jobs skip demo users (`User.gets_jobs()`; use it in every new job).
- **Limits:** 6 new demos an hour per address, 300 at once, 400 changes each (`demo_limits.py`, `DEMO_*` settings). `DEMO_ENABLED=false` turns it off.
- `/demo` never replaces a session already on the device.
- A new feature should add something to Maya's data, and a new Claude job a saved reply.

---

## 6. The agent (Claude): what it does and the rules

**Code computes, Claude writes.** Totals, pace, projections, daily lines and over or under budget are deterministic Python in `services/pace.py`. Claude receives these numbers and only writes the words. It never does arithmetic that the UI depends on.

Jobs:
1. **Categorize an expense.** Apply `category_rules` first. Otherwise send the text plus the user's categories to Claude and get back JSON: `{clean_name, amount_agorot, category, confidence}`. If confidence is below 0.7, set `needs_review = true`.
2. **Instant reaction after a purchase**, in the user's harshness setting, including today's total versus the daily line.
3. **Pillars from the manifesto:** daily, and on save. Return JSON pillars with `name, today_line (≤ 14 words), source_quote | reason`. Always consider Love. Include context from today (calendar, spending, workouts).
4. **Reminder text** at the scheduled times (rebuilt Dec 29: Eva found them too general). `services/moments.py` finds what's really going on right now (an event tonight, a task that's been waiting, a call that hasn't happened, what's left to spend); Claude picks one and words it like a friend who knows them; `services/reminders.py` checks it kept to the facts and has no slogans ("you've got this"), or sends the moment's own plain words. A subject rests for two days. Any new notification follows the same rule: it must be about something in this user's life, never a line that could go to anyone.
5. **Weekly insight:** patterns such as risky hours, or spending on skipped-workout days. The data is computed in code; Claude phrases it.
6. **Onboarding conversation and setup JSON.**
7. **Tell Vie** (`tell`): split one line into its parts. **The year's talk** (`year`): hear what matters, react, and draft goals; code checks every target and works out the pace.

Tone rules (these go into every system prompt):
- **Brutal means harsh about the spending, never about the person.** Use blunt numbers and a clear instruction ("Close the app.", "Nothing else today."). Never use insults or shame; shame triggers more impulse buying.
- Keep it short: alerts are at most 2 sentences after the title. Pillar lines are at most 14 words, because they display in uppercase.
- Use concrete numbers in ₪, and the user's own words where possible.
- **Food:** no calories, weight or "good/bad food" talk unless the user explicitly asks. Keep it practical, like timing and energy.
- No medical, legal or financial-advice claims. Suggest a professional for those.
- Respect quiet hours.

Cost control: count every call in `ai_usage`, and stop at `DAILY_AI_CALL_LIMIT` per user with a graceful fallback (template text). Cache pillars per day.

---

## 7. Notifications and scheduling

All notifications are stored in `notifications`, which feeds the inbox, then sent through Web Push. Every type has a `dedupe_key` so nothing double-sends. There is a per-user daily cap, and quiet hours are respected.

| Type | When |
|---|---|
| Scheduled reminder | At each of the user's reminder times |
| Before workout | About 30 minutes before a workout from the routine or the calendar |
| After purchase | Immediately when an expense is logged (if the switch is on) |
| Ahead of pace | Daily evening check per category, sent once per category per few days |
| Late night | When an expense is logged inside the user's learned risky hours (initially from onboarding answers) |
| Sit on it (added Dec 29) | 10 AM the day after, once per thing |
| Weekly insight | Sunday, 8:00 AM local time: one for money, one for food |
| Evening summary (added Dec 29) | An hour before `sleep_time` (9:30 PM without one), before quiet hours start, between 8 and 11:30 PM; not after they've said good night, or when nothing happened (switch: "Evening summary", `smart_day_recap`) |
| Month review | One of the new month's first 3 days, from 9 AM |
| Mail summary (added Nov 23) | 8 AM local, when Gmail is connected and something in the last day matters |
| Task reminder (added Nov 23 at Eva's request) | At the time of an open to-do that has one (`tasks.send_due`, every minute; once per task and time, so moving the time reminds again). It ignores quiet hours and the daily cap, because the user chose that minute |
| Something broke (added Dec 29) | To the admin only, within a minute of an error (`services/problems.py`): each problem once a day, at most 5, plus 2 from crashed screens. Waits out quiet hours; doesn't count toward the daily cap. Never quotes an exception's text, which could hold a user's data |
| WhatsApp answer | Only as a reply to the user's own WhatsApp message (not a notification; not in the inbox) |

Deep links: Money, a specific category, Body, Manifesto. Feedback buttons apply to money alerts.

---

## 8. Design system

The source is the design canvas. The colors are exposed as tokens there, and the frontend uses the same names as CSS variables.

**Colors.** All of them live in `frontend/src/styles/tokens.css`, for every theme; nothing else holds a color. Pearl is peach, rose and lilac on white cards.
- Base: `background`, `cards`, `text`, `subtleText`, `softTone`, `inset` (fields and inner rows), `accent` and `textOnAccent`, `deepRose` (destructive text), `unread`.
- Each friend has its own set: `--money-*`, `--body-*`, `--mind-*`, `--love-*` (and `--work-*`, `--home-*`), with `hi`, `mid`, `lo` for the shape, `bar` for progress and `tint` for a card. Chosen chips and the next event use `mind-mid`; ahead of pace uses `love-bar`.
- `--mood-0` to `--mood-4` color the days of the year.
- **Looks** (`look.ts`, `data-look`): Home changes with the hour (morning, afternoon, evening, night), Money and Body have their own background. The night look redefines the base tokens, so any component works in it as long as it uses tokens.

**Type**
- **Albert Sans** everywhere, with **Heebo** as the fallback (it supplies ₪). The base is 300, titles and big numbers 200, emphasis 400. (Nunito Sans was tried in the redesign; Eva chose to go back.) Titles are 30px, section titles 19px. No serif and no uppercase.

**Shape and spacing**
- Screen padding is 24px top and bottom, 20px sides; sections are 20px apart.
- Corner radius: cards 28–32px, inner rows 20px, inputs 16px, pills and buttons 999px.
- No square checkboxes: things are ticked with a small round face that smiles.
- Primary buttons are 52px tall, dark fill, light text. Secondary buttons are outlined. Switches are 52×32. Touch targets are at least 44px.

**Themes (added Oct 24):** users pick a palette in Settings → Theme, saved on their account (`user_settings.palette`) and mirrored on the device so the intro paints in it. Palettes in `tokens.css`: Pearl (default), Paper (black on white), Ink (white on black), Mono pop (black and white with cobalt), Ocean, Sage, Night (dark with rose). Each redefines only the color tokens, at Pearl's contrast. In Paper and Ink the friends keep a little color, with a red heart (Eva's choice). Vie is for everyone, not only pink.

**Computer layout (added Nov 9 at Eva's request):** from 1024px wide, the bottom nav becomes a left sidebar (icon, the four tabs, then Calendar, Alerts, Account), the four tab screens flow their cards into 2 columns (3 from 1440px) with the header and greeting across the top, other screens are one centered column up to 720px, and bottom sheets become centered dialogs. All of it is CSS in one media block at the end of `global.css` plus `screen--wide` in `Layout.tsx`; the phone layout is unchanged.

**Icon:** the circle and dot, **black on a white tile in every theme** (changed Oct 24; was `textOnAccent` on `accent`). The stroke gets bolder at small sizes; see the "Vie icon" board for 180, 120, 60, 40 and 22px.

**Copy:** sentence case, short and warm. Brutal mode is blunt. Currency is "₪1,200", with no space and a thousands comma.

---

## 9. Build order

The estimate is about 13–19 evenings in total. Each milestone ends deployed and usable.

1. **Skeleton:** FastAPI, SQLAlchemy models, Alembic, Railway deploy, a health check, the React PWA shell, design tokens.
2. **Auth:** Google sign-in, allowlist, sessions, the admin CLI, and user-isolation tests.
3. **Money core:** quick log, expenses list, edit expense with category rules, and seed categories and budgets for Eva.
4. **Agent:** expense categorization, the instant reaction in Brutal, and AI usage limits.
5. **Push and scheduler:** subscriptions, scheduled reminders, the alerts inbox, feedback buttons.
6. **Money screen:** pace, the daily line, budgets, edit budgets with pushback, the ahead-of-pace job.
7. **Manifesto and pillars:** free writing, daily pillars, reminders drawn from pillars.
8. **Google Calendar:** today's schedule, the before-workout trigger.
8b. ✅ **Editable calendar (added Oct 6, built Oct 7):** a calendar view in Vie where Eva can add and edit events, written back to Google Calendar. Tasks given a time are added to the calendar automatically. Needs Google's calendar write scope (`calendar.events`), so users approve access once more at sign-in. Design the screens on the canvas first. **Month view (added Dec 8 at Eva's request):** a Week / Month toggle on Calendar (remembered on the device). The month is whole weeks, Sunday to Saturday (`agenda.month_grid`, `GET /api/calendar/month?month=YYYY-MM`); each day shows up to 3 chips (events in their Google calendar's color mixed to a pastel, to-dos in `accent`) and "+n". Tapping a day shows its list below, as in the week view.
9. ✅ **Body (built Oct 7, workouts made flexible Nov 1):** saved workouts, logged workouts toward a weekly goal, meals, the pre-workout tip. A second meal in the same slot counts as a snack.
10. ✅ **Onboarding (built Oct 8):** questionnaire, manifesto draft, setup approval, install instructions. Friends can be invited after this. Claude may ask one follow-up only on questions the setup depends on (workout days, fixed bills, savings).
11. ✅ **Insights (built Dec 29):** the weekly money insight and late-night pattern learning. (The month review is from Nov 10.)

### Backlog (ideas from Eva, all built so far)

| Idea | Placement | Notes |
|---|---|---|
| **Several named to-do lists** (added Oct 24) | ✅ Built Oct 24: list tabs on the Home To do card | Create, rename, delete; existing tasks moved into "To do". |
| **Wish list with saving toward items** (added Oct 24) | ✅ Built Oct 24: a card on Money | Put money aside (not a transfer; budgets unaffected), price in days of the daily line, Bought it logs the expense. |
| **To-do checklist** (added Oct 6) | ✅ Built Oct 6: a To do card on Home | Small tasks with no time or date: add, tick off. Every task gets `user_id`. Later: pillars can point at tasks (milestone 7), and tasks with a time go to the calendar (8b). |

---

## 10. Out of scope for now

- **Bank connection.** It's parked; manual logging is intentional because it makes spending felt. A possible later option is `israeli-bank-scrapers` running on a schedule.
- **WhatsApp beyond Q&A.** Decided Nov 22: Vie answers questions on WhatsApp (see "WhatsApp Q&A" in §5, built). Still out of scope:
  - *Vie messaging first (alerts on WhatsApp):* needs pre-approved templates outside the 24-hour window, and for real use a WhatsApp Business number on Meta's Cloud API instead of the Twilio sandbox.
  - *Logging or changing things from WhatsApp:* questions only for now.
  - *Scheduling the user's own messages to others:* there's no official API for personal accounts. Unofficial libraries violate WhatsApp's terms and can get the number banned. Use WhatsApp's native scheduling or iPhone Shortcuts instead.
- **Multi-currency.** It's ₪ only for now. A later option is a currency field on expenses with conversion to ₪ for budgets, useful for travel.
- **App Store release, public signup, payments.**

---

## 11. Conventions for the coding agent

- Python: type hints everywhere, `ruff` for linting and formatting, `pytest`. Business logic goes in `services/`, not in routers.
- API under `/api/...`, with Pydantic request and response schemas. Errors are JSON with a clear message.
- Never log secrets, tokens, or the contents of expenses and manifestos. Log ids and counts instead.
- `logger.error` and `logger.exception` notify the admin. Use them for what needs fixing, and `warning` for what passes by itself.
- Every endpoint and job is scoped by user. Every new table gets `user_id` and an index on it.
- Use migrations only; never edit the database by hand in production.
- Frontend: design tokens live in one file, components match the canvas, and nothing is hardcoded in px colors outside the tokens.
- Work milestone by milestone. At the end of each one, summarize what changed and what to test on the phone.
