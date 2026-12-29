import { useState, type FormEvent } from "react";

import { ApiError } from "../api";
import { amountInput, shekels } from "../format";
import { useAsync } from "../useAsync";
import { wishesApi, type Wish } from "../wishes";

/** Things you want to buy, with money put aside toward each. Buying one logs it as spent. */
export function WishListCard({ onBought }: { onBought: () => void }) {
  const wishes = useAsync(() => wishesApi.all(), [], "wishes");
  const [list, setList] = useState<Wish[] | null>(null);
  const [open, setOpen] = useState<number | null>(null);
  const [adding, setAdding] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const items = list ?? wishes.data;

  const run = async (action: () => Promise<Wish[] | void>) => {
    setError(null);
    try {
      const next = await action();
      if (next) setList(next);
      return true;
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't save that. Try again.");
      return false;
    }
  };

  const totalSaved = items?.reduce((n, w) => n + w.saved, 0) ?? 0;

  return (
    <section className="card card--roomy">
      <div className="card__header">
        <h2 className="section-title">Wish list</h2>
        {items && items.length > 0 && <span className="eyebrow">{totalSaved ? `${shekels(totalSaved)} put aside` : `${items.length} ${items.length === 1 ? "wish" : "wishes"}`}</span>}
      </div>

      {items && items.length === 0 && !adding && <p className="body-text">Things you want, and the money you put aside for them. Buying from here logs it as spent.</p>}

      {items && items.length > 0 && (
        <div className="wish-list">
          {items.map((w) => (
            <WishRow
              key={w.id}
              wish={w}
              open={open === w.id}
              onToggle={() => setOpen(open === w.id ? null : w.id)}
              run={run}
              onBought={(text) => {
                setOpen(null);
                setList((all) => (all ?? items).filter((x) => x.id !== w.id));
                setMessage(text);
                onBought();
              }}
            />
          ))}
        </div>
      )}

      {message && (
        <p className="confirmation" role="status">
          <span className="confirmation__text">{message}</span>
        </p>
      )}

      {adding ? (
        <AddWish
          onCancel={() => setAdding(false)}
          onAdd={async (name, price, link) => {
            if (await run(() => wishesApi.add(name, price, link))) setAdding(false);
          }}
        />
      ) : (
        <button
          type="button"
          className="dashed-button"
          onClick={() => {
            setAdding(true);
            setMessage(null);
          }}
        >
          Add a wish
        </button>
      )}

      {error && (
        <p className="notice" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}

type RowProps = {
  wish: Wish;
  open: boolean;
  onToggle: () => void;
  run: (action: () => Promise<Wish[] | void>) => Promise<boolean>;
  onBought: (message: string) => void;
};

function WishRow({ wish: w, open, onToggle, run, onBought }: RowProps) {
  const [amount, setAmount] = useState("");
  const [mode, setMode] = useState<"actions" | "edit" | "buy" | "remove">("actions");
  const done = w.left === 0;

  const aside = async (e: FormEvent, takeBack = false) => {
    e.preventDefault();
    if (amount.trim() && (await run(() => wishesApi.aside(w.id, amount, takeBack)))) setAmount("");
  };

  return (
    <div className={"wish" + (open ? " wish--open" : "")}>
      <button type="button" className="wish__head" aria-expanded={open} onClick={onToggle}>
        <span className="wish__top">
          <span className="wish__name">{w.name}</span>
          <span className="wish__price">{shekels(w.price)}</span>
        </span>
        <span className="progress" aria-hidden="true">
          <span className={"progress__fill" + (done ? " progress__fill--done" : "")} style={{ width: `${w.percent}%` }} />
        </span>
        <span className="wish__meta">
          {done ? "Fully put aside. It's yours when you're ready." : w.saved ? `${shekels(w.saved)} put aside, ${shekels(w.left)} to go` : "Nothing put aside yet"}
          {w.days_of_line && !done ? ` · ${w.days_of_line} ${w.days_of_line === 1 ? "day" : "days"} of your daily line` : ""}
        </span>
      </button>

      {open && mode === "actions" && (
        <div className="wish__actions">
          {!done && (
            <form className="wish__aside" onSubmit={(e) => void aside(e)}>
              <label className="visually-hidden" htmlFor={`aside-${w.id}`}>
                Amount to put aside
              </label>
              <input id={`aside-${w.id}`} className="pill-input" inputMode="decimal" placeholder="₪100" value={amount} onChange={(e) => setAmount(e.target.value)} />
              <button type="submit" className="button button--dark button--compact" disabled={!amount.trim()}>
                Put aside
              </button>
            </form>
          )}
          <div className="wish__buttons">
            <button type="button" className="button button--outline button--small" onClick={() => setMode("buy")}>
              Bought it
            </button>
            <button type="button" className="text-button" onClick={() => setMode("edit")}>
              Edit
            </button>
            {w.saved > 0 && (
              <button type="button" className="text-button" onClick={(e) => amount.trim() && void aside(e, true)} disabled={!amount.trim()} title="Type an amount above, then take it back">
                Take back
              </button>
            )}
            <button type="button" className="text-button text-button--danger" onClick={() => setMode("remove")}>
              Remove
            </button>
            {w.link && (
              <a className="text-button" href={w.link} target="_blank" rel="noreferrer">
                Open link
              </a>
            )}
          </div>
        </div>
      )}

      {open && mode === "buy" && (
        <div className="confirm-delete" role="group" aria-label="Confirm purchase">
          <span>Log {shekels(w.price)} for {w.name} as spent today?</span>
          <button type="button" className="text-button" onClick={() => setMode("actions")}>
            Not yet
          </button>
          <button
            type="button"
            className="text-button"
            onClick={async () => {
              let text = "";
              const ok = await run(async () => {
                const res = await wishesApi.bought(w.id);
                text = `${shekels(res.amount)} for ${w.name} logged${res.category_name ? ` in ${res.category_name}` : ""}. Enjoy it.`;
              });
              if (ok) onBought(text);
            }}
          >
            Log it
          </button>
        </div>
      )}

      {open && mode === "remove" && (
        <div className="confirm-delete" role="group" aria-label="Confirm remove">
          <span>Take {w.name} off your list?</span>
          <button type="button" className="text-button" onClick={() => setMode("actions")}>
            Keep it
          </button>
          <button type="button" className="text-button text-button--danger" onClick={() => void run(() => wishesApi.remove(w.id).then(() => wishesApi.all()))}>
            Remove
          </button>
        </div>
      )}

      {open && mode === "edit" && (
        <AddWish
          initial={w}
          onCancel={() => setMode("actions")}
          onAdd={async (name, price, link) => {
            if (await run(() => wishesApi.edit(w.id, name, price, link))) setMode("actions");
          }}
        />
      )}
    </div>
  );
}

function AddWish({ initial, onAdd, onCancel }: { initial?: Wish; onAdd: (name: string, price: string, link: string) => void; onCancel: () => void }) {
  const [name, setName] = useState(initial?.name ?? "");
  const [price, setPrice] = useState(initial ? amountInput(initial.price) : "");
  const [link, setLink] = useState(initial?.link ?? "");
  return (
    <form
      className="wish-form"
      onSubmit={(e) => {
        e.preventDefault();
        if (name.trim() && price.trim()) onAdd(name, price, link);
      }}
    >
      <div className="field-grid">
        <label className="field">
          <span className="field__label">What you want</span>
          <input className="field__input" autoFocus={!initial} maxLength={80} placeholder="Linen dress" value={name} onChange={(e) => setName(e.target.value)} />
        </label>
        <label className="field wish-form__price">
          <span className="field__label">Price</span>
          <input className="field__input" inputMode="decimal" placeholder="₪450" value={price} onChange={(e) => setPrice(e.target.value)} />
        </label>
      </div>
      <label className="field">
        <span className="field__label">Link (optional)</span>
        <input className="field__input" type="url" inputMode="url" maxLength={500} placeholder="https://" value={link} onChange={(e) => setLink(e.target.value)} />
      </label>
      <div className="button-row">
        <button type="submit" className="button button--dark button--small button--grow" disabled={!name.trim() || !price.trim()}>
          {initial ? "Save" : "Add to wish list"}
        </button>
        <button type="button" className="text-button" onClick={onCancel}>
          Cancel
        </button>
      </div>
    </form>
  );
}
