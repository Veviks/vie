import { shekels, time } from "../format";
import type { Expense } from "../money";

type Props = { expense: Expense; timeZone: string; onOpen?: (expense: Expense) => void };

export function ExpenseRow({ expense, timeZone, onOpen }: Props) {
  const content = (
    <>
      <span className="expense-row__text">
        <span className="expense-row__name">
          {expense.name}
          {expense.needs_review && <span className="tag">Check</span>}
        </span>
        <span className="expense-row__meta">
          {expense.category_name ?? "Not sorted yet"}, {time(expense.occurred_at, timeZone)}
        </span>
      </span>
      <span className="expense-row__amount">{shekels(expense.amount)}</span>
    </>
  );
  return onOpen ? (
    <button type="button" className="expense-row" onClick={() => onOpen(expense)}>
      {content}
    </button>
  ) : (
    <div className="expense-row">{content}</div>
  );
}
