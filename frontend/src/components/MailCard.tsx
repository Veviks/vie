import { useState } from "react";

import { alertsApi } from "../alerts";
import { time } from "../format";
import { connectGmailUrl, mailApi, type Mail } from "../mail";
import { useAsync } from "../useAsync";
import { SwitchRow } from "./SwitchRow";

/** What in the last day's mail needs you. Claude reads it; Vie keeps only this summary. */
export function MailCard({ timeZone }: { timeZone: string }) {
  const mail = useAsync(() => mailApi.today(), [], "mail");
  const settings = useAsync(() => alertsApi.settings(), [], "settings");
  const [fresh, setFresh] = useState<Mail | null>(null);
  const [busy, setBusy] = useState(false);
  const data = fresh ?? mail.data;
  if (!data) return null;

  if (!data.connected) {
    return (
      <section className="card" id="mail" aria-label="Mail">
        <h2 className="section-title">Mail</h2>
        <p className="body-text">
          Let Vie read your Gmail and tell you each morning what needs you: replies, bills, dates.
          Vie keeps only the summary, never your emails.
        </p>
        <div className="button-row">
          <a className="button button--small button--dark" href={connectGmailUrl}>
            Connect Gmail
          </a>
        </div>
      </section>
    );
  }

  const refresh = async () => {
    setBusy(true);
    try {
      setFresh(await mailApi.refresh());
    } finally {
      setBusy(false);
    }
  };
  const morning = settings.data?.smart_mail_summary;

  return (
    <section className="card card--roomy mail-card" id="mail" aria-label="Mail">
      <div className="card__header">
        <h2 className="section-title">Mail</h2>
        <button type="button" className="button button--small button--outline" onClick={refresh} disabled={busy}>
          {busy ? "Checking…" : "Check again"}
        </button>
      </div>
      {data.headline && <p className="mail-card__headline">{data.headline}</p>}
      {data.items.length > 0 && (
        <ul className="mail-list">
          {data.items.map((item) => (
            <li key={item.id} className="mail-item">
              <div className="mail-item__top">
                <span className="mail-item__sender">{item.sender}</span>
                {item.needs_you && <span className="tag">Needs you</span>}
              </div>
              <span className="mail-item__subject">{item.subject}</span>
              <span className="eyebrow">
                {[item.why, item.amount, item.due && `by ${dayLabel(item.due)}`].filter(Boolean).join(" · ")}
              </span>
            </li>
          ))}
        </ul>
      )}
      {data.checked_at && <span className="eyebrow">Checked at {time(data.checked_at, timeZone)}, last 24 hours</span>}
      {morning !== undefined && (
        <SwitchRow
          label="Morning summary"
          hint="A notification at 8 AM when something needs you"
          checked={morning}
          onToggle={() => alertsApi.updateSettings({ smart_mail_summary: !morning }).then(settings.reload)}
        />
      )}
    </section>
  );
}

function dayLabel(iso: string): string {
  return new Intl.DateTimeFormat("en-US", { weekday: "short", month: "short", day: "numeric" }).format(new Date(`${iso}T12:00:00`));
}
