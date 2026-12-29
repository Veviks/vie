# ruff: noqa: E501, E741 - one option per line reads better than wrapped ones
"""The questions Vie asks about the year, and the goals each ready-made answer can become.

Code asks and counts; Claude only steps in when someone answers in their own words. Every
option carries its own reaction, so tapping through costs nothing and never waits.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Option:
    text: str
    react: str
    title: str  # with {n}
    measure: str  # count, money, workouts, no_spend, thing
    target: int  # shekels when measure is "money"
    step: int  # how much Easier and Bolder move it
    small_thing: str = ""  # for "thing": what gets ticked off on Home


@dataclass(frozen=True)
class Area:
    key: str
    question: str
    options: tuple[Option, ...]
    follow: str
    follow_options: tuple[tuple[str, str], ...]  # (answer, how the goal happens)
    words: str  # a pattern that means this area, in someone's own description of their year


O = Option
AREAS: tuple[Area, ...] = (
    Area(
        "money",
        "If money felt calm this year, what would you do with it?",
        (
            O("Take a real trip", "A real trip. I’m packing already.", "Save {n} for a real trip", "money", 6000, 500),
            O("Stop buying when bored", "Honest. I like that.", "{n} no-spend days", "no_spend", 120, 10),
            O("Have a cushion", "So you can breathe. Got it.", "Put {n} aside", "money", 12000, 1000),
            O("Stop worrying about it", "Less worry, more knowing.", "{n} five-minute money check-ins", "count", 52, 4),
        ),
        "And what usually gets in the way?",
        (
            ("I shop when I’m bored", "Sit on it a night before you buy"),
            ("Eating out adds up", "Two meals out a week"),
            ("I never put it aside", "Money moves on the 1st, first"),
            ("I’m not sure", "We watch January together first"),
        ),
        r"money|sav|debt|trip|travel|lisbon|buy|spend|rent",
    ),
    Area(
        "body",
        "How do you want your body to feel?",
        (
            O("Strong", "Strong it is.", "{n} workouts", "workouts", 150, 10),
            O("Full of energy", "More spark. I’m in.", "{n} days with a walk", "count", 200, 20),
            O("Rested", "Best goal there is.", "Asleep by midnight, {n} nights", "count", 250, 20),
            O("Good to live in", "Kind, not strict. Yes.", "{n} yoga classes", "count", 50, 5),
        ),
        "When do you usually stop?",
        (
            ("Busy weeks", "A 15-minute version for busy weeks"),
            ("After I miss one", "Nothing is missed. Just the next one"),
            ("When it gets boring", "Something new every month"),
            ("I never really start", "One a week in January, that’s all"),
        ),
        r"strong|run|gym|workout|sleep|health|energy|body|walk",
    ),
    Area(
        "mind",
        "What do you want more of in your head?",
        (
            O("Quiet", "Shh. Lovely.", "{n} phone-free evenings", "thing", 100, 10, "Phone-free evening"),
            O("Something new", "Curious looks good on you.", "{n} lessons in something new", "count", 52, 4),
            O("Books", "I’ll save you a seat.", "Read {n} books", "count", 20, 2),
            O("My own ideas", "They deserve some room.", "Write on {n} days", "thing", 100, 10, "Write a page"),
        ),
        "What takes that time today?",
        (
            ("My phone", "Phone in the other room at ten"),
            ("Work", "It goes in the calendar first"),
            ("I’m too tired", "Ten minutes in the morning"),
            ("Everyone else", "One evening a week is only yours"),
        ),
        r"read|book|quiet|calm|phone|learn|write|head",
    ),
    Area(
        "love",
        "Who do you want to be closer to?",
        (
            O("My family", "They’ll love this.", "{n} calls home", "thing", 52, 4, "Call home"),
            O("My friends", "More of your people. Yes.", "{n} evenings with friends", "count", 24, 2),
            O("My partner", "Aww. Okay.", "{n} real dates", "count", 24, 2),
            O("Myself", "About time.", "{n} days just for me", "count", 12, 1),
        ),
        "What would they notice first?",
        (
            ("I call more", "A quick call, most Sundays"),
            ("I show up", "It goes in the calendar first"),
            ("I really listen", "Phones off the table"),
            ("I plan things", "You plan one thing on the 1st"),
        ),
        r"mom|dad|family|friend|love|partner|people|kids|date",
    ),
    Area(
        "work",
        "What would make you proud at work?",
        (
            O("A new role", "Big one. Let’s go.", "{n} talks about a new role", "count", 24, 2),
            O("Something I built", "Yours, start to finish.", "{n} hours on my own project", "count", 150, 10),
            O("Better hours", "Work ends. Life starts.", "Done by six, {n} days", "count", 150, 10),
            O("Being braver", "I’ll hold your hand.", "{n} brave things", "count", 12, 1),
        ),
        "What’s the smallest first step?",
        (
            ("Update my CV", "CV first, one hour this week"),
            ("Talk to someone", "One message this week"),
            ("Learn something", "Two short lessons a week"),
            ("I’m not sure", "We find it together in January"),
        ),
        r"work|job|role|career|project|boss|built",
    ),
    Area(
        "home",
        "What should home feel like?",
        (
            O("Tidy", "A clear table, a clear head.", "{n} ten-minute tidies", "count", 200, 20),
            O("Like me", "Your colors, your corners.", "Finish {n} corners", "count", 12, 1),
            O("Full of people", "Bring everyone.", "{n} dinners at home", "count", 12, 1),
            O("Somewhere new", "New keys. Exciting.", "See {n} places", "count", 24, 2),
        ),
        "What bugs you most today?",
        (
            ("The mess", "Ten minutes, one song"),
            ("It’s half finished", "One corner at a time"),
            ("I have no time", "Sunday morning, once a month"),
            ("What it costs", "A small budget for it, monthly"),
        ),
        r"home|house|flat|apartment|move|garden",
    ),
)  # fmt: skip
BY_KEY = {a.key: a for a in AREAS}

SPARKS = (
    "I took a real trip",
    "I feel strong",
    "I saw my people more",
    "I finally read again",
    "I love my work",
)
ROOM = (
    ("Very little", "We start with one. The rest wait for February."),
    ("Some", "All of them from January, gently."),
    ("A lot", "All of them from January. Go bolder if you like."),
)
