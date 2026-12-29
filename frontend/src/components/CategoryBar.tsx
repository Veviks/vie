import { shekels } from "../format";
import type { MoneyToday } from "../money";

const swatches = ["var(--money-bar)", "var(--love-bar)", "var(--mind-bar)"];

/** Today's spend split by category: the top two, then everything else. */
export function CategoryBar({ items }: { items: MoneyToday["by_category"] }) {
  if (!items.length) return null;
  const top = items.slice(0, 2);
  const rest = items.slice(2).reduce((sum, i) => sum + i.amount, 0);
  const parts = rest ? [...top, { category_id: -1, name: "Other", amount: rest }] : top;

  return (
    <>
      <div className="category-bar" aria-hidden="true">
        {parts.map((p, i) => (
          <span key={p.category_id ?? "none"} style={{ flex: p.amount, background: swatches[i] }} />
        ))}
      </div>
      <ul className="category-legend">
        {parts.map((p, i) => (
          <li key={p.category_id ?? "none"}>
            <span className="category-legend__name">
              <span className="dot" style={{ background: swatches[i] }} />
              {p.name}
            </span>
            <span className="category-legend__amount">{shekels(p.amount)}</span>
          </li>
        ))}
      </ul>
    </>
  );
}
