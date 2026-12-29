import { useState } from "react";
import { Link } from "react-router";

import { useMe } from "../auth";
import { PageLoader } from "../components/Breath";
import { SitOnItCard } from "../components/SitOnItCard";
import { BudgetsCard } from "../components/BudgetsCard";
import { CompareCard } from "../components/CompareCard";
import { EditExpenseSheet } from "../components/EditExpenseSheet";
import { ExpenseRow } from "../components/ExpenseRow";
import { MoneyAlertsCard } from "../components/MoneyAlertsCard";
import { MoneyPillar } from "../components/MoneyPillar";
import { MoneyWeekCard } from "../components/MoneyWeekCard";
import { PaceCard, type Period } from "../components/PaceCard";
import { QuickLog } from "../components/QuickLog";
import { WishListCard } from "../components/WishListCard";
import { cycleLabel, monthName, shekels } from "../format";
import { crewApi } from "../life";
import { useLook } from "../look";
import { moneyApi, type Expense } from "../money";
import { useAsync } from "../useAsync";

const periods: { value: Period; label: string }[] = [
  { value: "today", label: "Today" },
  { value: "week", label: "Week" },
  { value: "month", label: "Month" },
];

export function Money() {
  const me = useMe();
  useLook("money");
  const [period, setPeriod] = useState<Period>("today");
  const pace = useAsync(() => moneyApi.pace(), [], "pace");
  const crew = useAsync(() => crewApi.all(), [], "crew");
  const today = useAsync(() => moneyApi.today(), [], "money.today");
  const compare = useAsync(() => moneyApi.compare(), [], "compare");
  const week = useAsync(() => moneyApi.week(), [], "money.week");
  const categories = useAsync(() => moneyApi.categories(), [], "categories");
  const [editing, setEditing] = useState<Expense | null>(null);
  const now = new Date();

  const refresh = () => {
    pace.reload();
    crew.reload();
    today.reload();
    compare.reload();
  };

  return (
    <>
      <header className="home-header">
        <div className="greeting">
        <span className="greeting__date">
          {pace.data ? cycleLabel(pace.data.cycle_start, pace.data.cycle_end) : monthName(now.getFullYear(), now.getMonth() + 1)}
        </span>
          <h1 className="title">Money</h1>
        </div>
        <Link to="/money/expenses" className="button button--chip">
          All expenses
        </Link>
      </header>

      <div className="segmented segmented--card segmented--money" role="radiogroup" aria-label="Period">
        {periods.map((p) => (
          <button
            key={p.value}
            type="button"
            role="radio"
            aria-checked={period === p.value}
            className={"segmented__option" + (period === p.value ? " segmented__option--on" : "")}
            onClick={() => setPeriod(p.value)}
          >
            {p.label}
          </button>
        ))}
      </div>

      {pace.error && <p className="body-text">{pace.error}</p>}
      {!pace.data && !pace.error && <PageLoader />}
      {pace.data && <PaceCard pace={pace.data} period={period} level={crew.data?.find((c) => c.area === "money")?.level ?? 3} />}

      <section className="card card--roomy">
        <QuickLog label="What did you buy?" labelClassName="section-title" onLogged={refresh} />
      </section>

      <SitOnItCard />

      <MoneyPillar />

      {pace.data && <BudgetsCard pace={pace.data} />}

      {week.data && <MoneyWeekCard data={week.data} />}

      {compare.data && <CompareCard data={compare.data} />}

      <WishListCard onBought={refresh} />

      <MoneyAlertsCard />

      <section className="card">
        <div className="card__header">
          <h2 className="section-title">Today</h2>
          {today.data && <span className="eyebrow">{shekels(today.data.today_total)}</span>}
        </div>
        {today.data && today.data.expenses.length === 0 && <p className="body-text">Nothing logged today.</p>}
        {today.data && today.data.expenses.length > 0 && (
          <div className="expense-list">
            {today.data.expenses.map((e) => (
              <ExpenseRow key={e.id} expense={e} timeZone={me.timezone} onOpen={setEditing} />
            ))}
          </div>
        )}
      </section>

      {editing && categories.data && (
        <EditExpenseSheet
          expense={editing}
          categories={categories.data}
          timeZone={me.timezone}
          onClose={() => setEditing(null)}
          onSaved={() => {
            setEditing(null);
            refresh();
          }}
          onCategoryAdded={categories.reload}
        />
      )}
    </>
  );
}
