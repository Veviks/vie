# Vie

[![Checks](https://github.com/Veviks/vie/actions/workflows/checks.yml/badge.svg?branch=main)](https://github.com/Veviks/vie/actions/workflows/checks.yml)

**A personal assistant with a soft look and tough love inside.** You write a manifesto about the life you want. Vie turns it into a few lines to live by today, and keeps you on track with your money, body, mind and the people you love.

### [Try the live demo →](https://vie-taupe.vercel.app/demo)

No sign-in. You get your own copy of a made-up person's Vie, and you can change anything in it.

![Home on a computer: a bubble with four little friends for money, body, mind and love, and a line for the day](docs/images/desktop-home.png)

| Four friends, one glance | Tell it anything | Good night | The year ahead |
|---|---|---|---|
| ![Home: a coin, a sweatband, a cloud and a heart, each with its number for today](docs/images/home.png) | ![Typing "coffee 18, call mom at 7" logs the coffee and adds a to-do, with a blunt reply about the month's coffee](docs/images/tell.png) | ![How the day went in a sentence, then how it felt](docs/images/goodnight.png) | ![A dot for every day of 2027 and three goals](docs/images/year.png) |

| Money today | Sit on it first | Live by your own words | Plan ahead |
|---|---|---|---|
| ![What's left today, on a slightly worried coin](docs/images/money.png) | ![Breathing with the coin before buying running shoes](docs/images/sit.png) | ![Today's pillars, each quoting the manifesto](docs/images/manifesto.png) | ![A month calendar with events and to-dos](docs/images/calendar.png) |

## What it does

- **Four friends.** Money, body, mind and love each have a little character on Home, as happy as that part of your day is going. Tap one to see its number and what it needs.
- **Tell Vie anything.** "coffee 18, call mom at 7, ran 30 min" becomes an expense, a to-do and a workout, with an undo. Ask a question and it answers from your own data.
- **Money.** Every purchase is sorted into a category, with an instant reaction as soft or as brutal as you chose. Budgets show where the month is heading while there's still time to change it. Vie also learns the hours when you buy late at night, and says on Sunday what stood out last week.
- **Sit on it.** Say what you nearly bought. You see what it costs in days of your money, and Vie asks again tomorrow at 10.
- **Good night.** Before bed, Vie sums up how the day went. You add how it felt, and tomorrow's one thing.
- **The year.** Vie asks what you want from it, and builds the goals with you out of your own answers.
- **Manifesto.** Claude reads what you wrote and makes today's pillars, each one quoting your own words or giving its reason ("Lower body at 6:00 PM today").
- **Body.** Workouts toward a weekly goal, where nothing is ever "missed". Meals in free text or from a photo, with how they felt.
- **Calendar, to-dos and mail.** Google Calendar both ways, reminders at the minute you pick, and a morning summary of the emails that need you.
- **Alerts.** Web push on the phone, about something real in your day, with quiet hours, a daily cap and an inbox. Marking a purchase "It was planned" stops Vie nagging about it.
- **Seven themes,** from peach and lilac to plain black and white.

It's a real, deployed app, invite-only for its author and a few friends.

## How it's built

```mermaid
flowchart LR
    PWA["React PWA<br/>(Vercel)"] -->|JSON, bearer token| API

    subgraph Railway
        API["FastAPI<br/>routers"] --> S["Services<br/>pace, budgets, pillars, ..."]
        J["APScheduler<br/>reminders, reviews"] --> S
        S --> DB[(Postgres)]
        S --> A["agent.py<br/>limits, usage, fallbacks"]
    end

    A --> Claude["Claude API"]
    S ----> Google["Google Calendar<br/>and Gmail"]
    S ----> Phone["Web Push<br/>to the phone"]
```

| | |
|---|---|
| **Backend** | Python 3.12, FastAPI, SQLAlchemy 2, Alembic, Postgres, APScheduler |
| **Frontend** | React, TypeScript, Vite, installable PWA |
| **AI** | Claude, through the Anthropic SDK, called only from the backend |
| **Sign-in** | Google OAuth against an allowlist |

## Decisions worth a look

**Code computes, Claude writes.** Every money total, projection and "₪160 a day" is plain, tested Python ([`pace.py`](backend/app/services/pace.py)). Claude gets finished numbers and only writes the sentence around them, so a wrong total can't come from the model. (Meal calories are the exception: Claude estimates each item, and code adds them up.)

**Claude is allowed to fail.** Every call goes through one module ([`agent.py`](backend/app/services/agent.py)). It picks a model per job, counts usage and enforces a daily limit per user, with a third of it kept back from background jobs for things the user is waiting for. When a call fails, the feature falls back to plain text or a clear message.

**Model output is checked before it's used.** Replies follow a JSON schema, then code checks what a schema can't. A pillar may only show a quote that's really in the manifesto ([`pillars.py`](backend/app/services/pillars.py)), and nutrients that don't fit the meal's calories are dropped ([`food.py`](backend/app/services/food.py)).

**Harsh about the spending, never about the person.** The idea behind Vie is that shame leads to more impulse buying, so even the "brutal" tone is only blunt numbers and a clear instruction. Those rules are part of the prompts ([`prompts.py`](backend/app/services/prompts.py)).

**One user can't reach another's data.** Every query is scoped to the signed-in user, and [isolation tests](backend/tests/test_isolation.py) try to break in. Session tokens are stored only as hashes, Google tokens are encrypted, and logs carry ids and counts, never what people wrote.

**Reminders send once.** Each notification has a unique key in the database, so a restart or an overlapping job can't send it twice ([`notifications.py`](backend/app/services/notifications.py)).

**The demo is the real app.** Each visitor gets a private account that deletes itself within a day. Only the outside world is replaced: saved replies fill in the visitor's own numbers instead of calling Claude, and events live in our database instead of Google. The tests fail if a demo tries to call out ([`demo.py`](backend/app/services/demo.py)).

## What's next

- Frontend tests. The backend has more than 300; the frontend relies on types and checks by hand.
- The scheduler runs inside the one API process. That's right for a handful of users; more than one server would need a separate worker.

## Run it locally

You'll need [uv](https://docs.astral.sh/uv/), Node and Postgres.

```bash
# Backend, on http://localhost:8000
cd backend
uv venv -p 3.12 .venv && uv pip install -p .venv -r requirements-dev.txt
cp .env.example .env            # point DATABASE_URL at your Postgres
.venv/bin/alembic upgrade head
.venv/bin/uvicorn app.main:app --reload
```

```bash
# Frontend, on http://localhost:5173
cd frontend
npm install
cp .env.example .env.local
npm run dev
```

Then open http://localhost:5173/demo. It works without any Google or Claude keys.

Tests and lint, from `backend/`. The tests **erase** the database they run on, so give them their own:

```bash
TEST_DATABASE_URL=postgresql://postgres@localhost:5432/vie_test .venv/bin/pytest
.venv/bin/ruff check app tests && .venv/bin/ruff format --check app tests
```

Deploying and managing users: [docs/operations.md](docs/operations.md).

## How it was made

I'm Eva, a backend developer. I designed Vie and use it myself. I set the product, the data rules and how the AI is allowed to behave, and I directed the build using [Claude Code](https://claude.com/claude-code) as my coding tool. The brief I worked from is in [CLAUDE.md](CLAUDE.md).
