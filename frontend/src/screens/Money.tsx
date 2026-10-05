import { useState } from "react";
import { Link } from "react-router";

import { useMe } from "../auth";
import { EditExpenseSheet } from "../components/EditExpenseSheet";
import { ExpenseRow } from "../components/ExpenseRow";
import { HarshnessCard } from "../components/HarshnessCard";
import { QuickLog } from "../components/QuickLog";
import { monthName, shekels } from "../format";
import { moneyApi, type Expense } from "../money";
import { useAsync } from "../useAsync";

export function Money() {
  const me = useMe();
  const today = useAsync(() => moneyApi.today(), []);
  const categories = useAsync(() => moneyApi.categories(), []);
  const [editing, setEditing] = useState<Expense | null>(null);
  const now = new Date();

  return (
    <>
      <header className="home-header">
        <span />
        <Link to="/money/expenses" className="button button--chip">
          All expenses
        </Link>
      </header>

      <div className="greeting">
        <span className="greeting__date">{monthName(now.getFullYear(), now.getMonth() + 1)}</span>
        <h1 className="title">Money</h1>
      </div>

      <section className="card card--roomy">
        <QuickLog label="Log an expense" labelClassName="section-title" onLogged={today.reload} />
      </section>

      <section className="card card--roomy">
        <div className="card__header">
          <h2 className="section-title">Today</h2>
          {today.data && <span className="eyebrow">{shekels(today.data.today_total)}</span>}
        </div>
        {today.error && <p className="body-text">{today.error}</p>}
        {today.data && today.data.expenses.length === 0 && (
          <p className="body-text">Nothing logged today. Type what you bought and how much, like "coffee 18".</p>
        )}
        {today.data && today.data.expenses.length > 0 && (
          <div className="expense-list">
            {today.data.expenses.map((e) => (
              <ExpenseRow key={e.id} expense={e} timeZone={me.timezone} onOpen={setEditing} />
            ))}
          </div>
        )}
      </section>

      <HarshnessCard />

      <p className="fine-print">Budgets and your daily pace arrive here soon.</p>

      {editing && categories.data && (
        <EditExpenseSheet
          expense={editing}
          categories={categories.data}
          timeZone={me.timezone}
          onClose={() => setEditing(null)}
          onSaved={() => {
            setEditing(null);
            today.reload();
          }}
          onCategoryAdded={categories.reload}
        />
      )}
    </>
  );
}
