import { useEffect, useRef, useState, type FormEvent } from "react";

import { ApiError } from "../api";
import { amountInput, time } from "../format";
import { moneyApi, type Category, type Expense } from "../money";
import { leave } from "./leave";

type Props = {
  expense: Expense;
  categories: Category[];
  timeZone: string;
  onClose: () => void;
  onSaved: () => void;
  onCategoryAdded: (category: Category) => void;
};

export function EditExpenseSheet({ expense, categories, timeZone, onClose, onSaved, onCategoryAdded }: Props) {
  const [name, setName] = useState(expense.name);
  const [amount, setAmount] = useState(amountInput(expense.amount));
  const [categoryId, setCategoryId] = useState<number | null>(expense.category_id);
  const [alwaysSort, setAlwaysSort] = useState(expense.always_sort_here);
  const [newCategory, setNewCategory] = useState<string | null>(null);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const dialog = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const el = dialog.current;
    el?.showModal();
    return () => leave(el);
  }, []);

  const run = async (action: () => Promise<unknown>) => {
    setBusy(true);
    setError(null);
    try {
      await action();
      onSaved();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't save. Try again.");
    } finally {
      setBusy(false);
    }
  };

  const save = (event: FormEvent) => {
    event.preventDefault();
    void run(() =>
      moneyApi.update(expense.id, {
        name: name.trim() || expense.name,
        amount,
        ...(categoryId != null ? { category_id: categoryId } : {}),
        always_sort_here: alwaysSort && categoryId != null,
      }),
    );
  };

  const addCategory = async () => {
    if (!newCategory?.trim()) return;
    try {
      const created = await moneyApi.createCategory(newCategory.trim());
      onCategoryAdded(created);
      setCategoryId(created.id);
      setNewCategory(null);
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't add that category.");
    }
  };

  const when = new Intl.DateTimeFormat("en-US", { weekday: "long", timeZone }).format(new Date(expense.occurred_at));
  const sortLabel = `Always sort "${(name.trim() || expense.name).toLowerCase()}" here`;

  return (
    <dialog ref={dialog} className="sheet" aria-labelledby="edit-title" onCancel={onClose} onClick={(e) => e.target === dialog.current && onClose()}>
      <form className="sheet__body" onSubmit={save}>
        <span className="sheet__handle" aria-hidden="true" />
        <div className="sheet__heading">
          <h2 id="edit-title" className="sheet__title">
            Edit expense
          </h2>
          <span className="eyebrow">
            {when}, {time(expense.occurred_at, timeZone)}.{expense.needs_review && " Vie wasn't sure about this one."}
          </span>
        </div>

        <div className="field-grid">
          <label className="field">
            <span className="field__label">What</span>
            <input className="field__input" type="text" value={name} maxLength={200} onChange={(e) => setName(e.target.value)} />
          </label>
          <label className="field">
            <span className="field__label">Amount</span>
            <span className="field__money">
              <span aria-hidden="true">₪</span>
              <input className="field__input" type="text" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} />
            </span>
          </label>
        </div>

        <div className="field">
          <span className="field__label" id="category-label">
            Category
          </span>
          <div className="category-grid" role="radiogroup" aria-labelledby="category-label">
            {categories.map((c) => (
              <button
                key={c.id}
                type="button"
                role="radio"
                aria-checked={categoryId === c.id}
                className={"category-option" + (categoryId === c.id ? " category-option--selected" : "")}
                onClick={() => setCategoryId(c.id)}
              >
                {categoryId === c.id && (
                  <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                    <path d="M20 6 9 17l-5-5" />
                  </svg>
                )}
                {c.name}
              </button>
            ))}
            {newCategory === null ? (
              <button type="button" className="category-option category-option--new" onClick={() => setNewCategory("")}>
                New category
              </button>
            ) : (
              <span className="new-category">
                <input
                  className="field__input"
                  type="text"
                  aria-label="New category name"
                  placeholder="Name"
                  maxLength={60}
                  autoFocus
                  value={newCategory}
                  onChange={(e) => setNewCategory(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") {
                      e.preventDefault();
                      void addCategory();
                    }
                  }}
                />
                <button type="button" className="text-button" onClick={() => void addCategory()}>
                  Add
                </button>
              </span>
            )}
          </div>
        </div>

        <div className="switch-row">
          <span className="switch-row__text">
            <span>{sortLabel}</span>
            <span className="eyebrow">Vie learns from your fixes</span>
          </span>
          <button
            type="button"
            role="switch"
            aria-checked={alwaysSort}
            aria-label={sortLabel}
            className="switch"
            disabled={categoryId == null}
            onClick={() => setAlwaysSort(!alwaysSort)}
          >
            <span className="switch__knob" />
          </button>
        </div>

        {error && (
          <p className="notice" role="alert">
            {error}
          </p>
        )}

        <button className="button button--primary" type="submit" disabled={busy}>
          Save
        </button>
        {confirmDelete ? (
          <div className="confirm-delete" role="group" aria-label="Confirm delete">
            <span>Delete this expense?</span>
            <button type="button" className="text-button" onClick={() => setConfirmDelete(false)}>
              Keep it
            </button>
            <button type="button" className="text-button text-button--danger" disabled={busy} onClick={() => void run(() => moneyApi.remove(expense.id))}>
              Delete
            </button>
          </div>
        ) : (
          <button type="button" className="text-button text-button--danger" onClick={() => setConfirmDelete(true)}>
            Delete expense
          </button>
        )}
      </form>
    </dialog>
  );
}
