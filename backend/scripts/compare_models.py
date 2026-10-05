# ruff: noqa: E501  (HTML template lines)
"""Side-by-side model comparison for Vie's Claude jobs, using the app's real prompts.

    python -m scripts.compare_models --models claude-opus-5-5 claude-sonnet-5-5 claude-haiku-4-5 \
        [--real real_expenses.json] --out ../reports/model-comparison.html

Spends real money (cents). Run it only when the cost has been agreed.
"""

import argparse
import html
import json
import time
from dataclasses import dataclass
from pathlib import Path

from app.services import agent, categorize, prompts
from app.services.reaction import Facts, describe

CATEGORIES = ["Eating out", "Groceries", "Coffee and cafés", "Transport", "Shopping"]

# (what the user typed, acceptable categories; "none" means it shouldn't be forced into one)
EXPENSES: list[tuple[str, set[str]]] = [
    ("coffee", {"Coffee and cafés"}),
    ("aroma", {"Coffee and cafés"}),
    ("cafe greg with dana", {"Coffee and cafés"}),
    ("iced latte", {"Coffee and cafés"}),
    ("shufersal", {"Groceries"}),
    ("rami levy", {"Groceries"}),
    ("supermarket", {"Groceries"}),
    ("am pm", {"Groceries"}),
    ("vegetables at the shuk", {"Groceries"}),
    ("wolt sushi", {"Eating out"}),
    ("pizza with friends", {"Eating out"}),
    ("lunch at work", {"Eating out"}),
    ("burger", {"Eating out"}),
    ("wolt groceries", {"Groceries", "Eating out"}),
    ("rav kav", {"Transport"}),
    ("gett home", {"Transport"}),
    ("taxi", {"Transport"}),
    ("fuel", {"Transport"}),
    ("parking", {"Transport"}),
    ("zara", {"Shopping"}),
    ("nail polish", {"Shopping"}),
    ("super pharm", {"Shopping"}),
    ("new running shoes", {"Shopping"}),
    ("shein order", {"Shopping"}),
    ("קפה", {"Coffee and cafés"}),
    ("שופרסל", {"Groceries"}),
    ("מונית", {"Transport"}),
    ("פיצה", {"Eating out"}),
    ("arnona", {"none"}),
    ("gym membership", {"none"}),
    ("birthday gift for noa", {"Shopping", "none"}),
    ("vet", {"none"}),
]

REACTIONS: list[tuple[str, Facts]] = [
    ("brutal", Facts("Wolt sushi", "₪140", "Eating out", "₪212", 4, "₪690", "₪980")),
    ("brutal", Facts("Coffee", "₪18", "Coffee and cafés", "₪18", 1, "₪240", "₪310")),
    ("brutal", Facts("Zara", "₪320", "Shopping", "₪350", 2, "₪520", "₪870")),
    ("brutal", Facts("Shein order", "₪95", "Shopping", "₪95", 1, "₪1,140", "₪1,610")),
    ("brutal", Facts("Pizza", "₪68", "Eating out", "₪186", 3, "₪430", "₪1,240")),
    ("brutal", Facts("Taxi home", "₪54", "Transport", "₪301", 5, "₪980", "₪410")),
    ("brutal", Facts("Shufersal", "₪260", "Groceries", "₪260", 1, "₪260", "₪760")),
    ("brutal", Facts("Nail polish", "₪40", None, "₪40", 1, "₪40", None)),
    ("direct", Facts("Wolt sushi", "₪140", "Eating out", "₪212", 4, "₪690", "₪980")),
    ("direct", Facts("Zara", "₪320", "Shopping", "₪350", 2, "₪520", "₪870")),
    ("soft", Facts("Wolt sushi", "₪140", "Eating out", "₪212", 4, "₪690", "₪980")),
    ("soft", Facts("Zara", "₪320", "Shopping", "₪350", 2, "₪520", "₪870")),
]

PRICES = {  # USD per million tokens (input, output)
    "claude-opus-5-5": (4.0, 20.0),
    "claude-sonnet-5-5": (2.0, 10.0),
    "claude-haiku-4-5": (1.0, 5.0),
}

# Per user per day, from the plan: ~5 expenses sorted, ~5 reactions.
DAILY = {"categorize": 5, "reaction": 5}


@dataclass
class Result:
    output: str
    seconds: float
    cost: float
    ok: bool | None = None
    category: str | None = None


def cost(model: str, reply: agent.Reply) -> float:
    price_in, price_out = PRICES[model]
    return (reply.input_tokens * price_in + reply.output_tokens * price_out) / 1_000_000


def run_categorize(model: str, text: str) -> Result:
    content = "Categories: " + ", ".join(f'"{n}"' for n in CATEGORIES) + f"\nExpense: {text}"
    start = time.time()
    try:
        reply = agent._send(
            model, prompts.CATEGORIZE, content, 2000, categorize._schema(CATEGORIES)
        )
    except Exception as exc:  # noqa: BLE001 - report every failure in the table
        return Result(f"error: {type(exc).__name__}", time.time() - start, 0.0, False)
    try:
        data = json.loads(reply.text)
        category = data["category"]
        shown = f"{category} · {data['clean_name']} · {float(data['confidence']):.2f}"
    except (ValueError, KeyError, TypeError):
        category, shown = None, f"bad output: {reply.text[:80]}"
    result = Result(shown, time.time() - start, cost(model, reply))
    result.category = category
    return result


def run_reaction(model: str, harshness: str, facts: Facts) -> Result:
    system = prompts.REACTION.format(harshness=prompts.HARSHNESS[harshness])
    start = time.time()
    try:
        reply = agent._send(model, system, describe(facts), 1500, None)
    except Exception as exc:  # noqa: BLE001
        return Result(f"error: {type(exc).__name__}", time.time() - start, 0.0, False)
    return Result(reply.text.strip(), time.time() - start, cost(model, reply))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--models", nargs="+", required=True)
    parser.add_argument("--real", type=Path, help="JSON list of real expense descriptions")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    expenses: list[tuple[str, set[str] | None]] = []
    if args.real and args.real.exists():
        expenses += [(d, None) for d in json.loads(args.real.read_text())]
    expenses += [(text, expected) for text, expected in EXPENSES]

    sorting: dict[str, list[Result]] = {}
    for model in args.models:
        rows = []
        for text, expected in expenses:
            result = run_categorize(model, text)
            if expected is not None and result.ok is None:
                result.ok = result.category in expected
            rows.append(result)
        sorting[model] = rows
        print(f"{model}: sorting done")

    reactions: dict[str, list[Result]] = {
        model: [run_reaction(model, h, f) for h, f in REACTIONS] for model in args.models
    }
    print("reactions done")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(render(args.models, expenses, sorting, reactions))
    total = sum(r.cost for rows in [*sorting.values(), *reactions.values()] for r in rows)
    print(f"report: {args.out}  total spent: ${total:.3f}")


def render(
    models: list[str],
    expenses: list[tuple[str, set[str] | None]],
    sorting: dict[str, list[Result]],
    reactions: dict[str, list[Result]],
) -> str:
    e = html.escape

    def summary(model: str) -> str:
        scored = [r for r in sorting[model] if r.ok is not None]
        right = sum(1 for r in scored if r.ok)
        avg_sort = sum(r.cost for r in sorting[model]) / len(sorting[model])
        avg_react = sum(r.cost for r in reactions[model]) / len(reactions[model])
        monthly = 30 * (DAILY["categorize"] * avg_sort + DAILY["reaction"] * avg_react)
        speed = sum(r.seconds for r in sorting[model] + reactions[model]) / (
            len(sorting[model]) + len(reactions[model])
        )
        return (
            f"<tr><th>{e(model)}</th><td>{right} of {len(scored)}</td>"
            f"<td>{speed:.1f}s</td><td>{avg_sort * 100:.2f}¢</td><td>{avg_react * 100:.2f}¢</td>"
            f"<td>${monthly:.2f}</td></tr>"
        )

    head = "".join(f"<th>{e(m)}</th>" for m in models)
    sort_rows = []
    for i, (text, expected) in enumerate(expenses):
        cells = []
        for model in models:
            r = sorting[model][i]
            mark = "" if r.ok is None else ("ok" if r.ok else "miss")
            cells.append(f'<td class="{mark}">{e(r.output)}</td>')
        want = "your real expense" if expected is None else " or ".join(sorted(expected))
        sort_rows.append(f"<tr><th>{e(text)}<small>{e(want)}</small></th>{''.join(cells)}</tr>")

    react_rows = []
    for i, (harshness, facts) in enumerate(REACTIONS):
        cells = "".join(f"<td>{e(reactions[m][i].output)}</td>" for m in models)
        context = (
            f"{facts.amount} {facts.name}, {facts.today_total} today, {facts.week_total} this week"
        )
        react_rows.append(
            f"<tr><th>{e(harshness.title())}<small>{e(context)}</small></th>{cells}</tr>"
        )

    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Model comparison</title>
<style>
:root{{--bg:#f4f1f0;--card:#fdfcfb;--soft:#e3dbd9;--accent:#f8e4e8;--text:#2c2627;--sub:#6e6366;--rose:#6b2a3d}}
body{{margin:0;background:var(--bg);color:var(--text);font:300 15px/1.5 "Albert Sans","Heebo",system-ui,sans-serif}}
main{{max-width:1100px;margin:0 auto;padding:32px 16px;display:flex;flex-direction:column;gap:20px}}
h1{{font-weight:200;font-size:38px;margin:0}} h2{{font-weight:400;font-size:19px;margin:0 0 12px}}
section{{background:var(--card);border-radius:28px;padding:20px;overflow-x:auto}}
table{{border-collapse:collapse;width:100%;min-width:640px}} th,td{{text-align:left;vertical-align:top;padding:10px 12px;border-top:1px solid var(--soft)}}
thead th{{border-top:none;color:var(--sub);font-weight:400;font-size:13px}} tbody th{{font-weight:400;width:22%}}
small{{display:block;color:var(--sub);font-size:12px}} td.ok{{}} td.miss{{background:var(--accent);color:var(--rose)}}
p{{margin:0;color:var(--sub)}}
</style></head><body><main>
<h1>Which Claude for Vie?</h1>
<p>Same prompts the app uses. Sorting: {len(expenses)} expenses ({sum(1 for _, x in expenses if x is None)} of them yours). Reactions: {len(REACTIONS)} purchases. Pink cells are sorting misses. Monthly cost assumes about 5 sorted expenses and 5 reactions a day, for one person.</p>
<section><h2>Summary</h2><table><thead><tr><th>Model</th><th>Sorted right</th><th>Avg wait</th><th>Per sort</th><th>Per reaction</th><th>Per month</th></tr></thead>
<tbody>{"".join(summary(m) for m in models)}</tbody></table></section>
<section><h2>Reactions</h2><table><thead><tr><th>Harshness</th>{head}</tr></thead><tbody>{"".join(react_rows)}</tbody></table></section>
<section><h2>Sorting</h2><table><thead><tr><th>You typed</th>{head}</tr></thead><tbody>{"".join(sort_rows)}</tbody></table></section>
</main></body></html>"""


if __name__ == "__main__":
    main()
