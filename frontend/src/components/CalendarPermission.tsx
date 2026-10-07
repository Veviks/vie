import { loginUrl } from "../api";

/** Shown when Vie can read the calendar but not edit it yet. */
export function CalendarPermission({ connected }: { connected: boolean }) {
  return (
    <section className="card card--accent">
      <span className="eyebrow">{connected ? "One more step" : "Calendar not connected"}</span>
      <p className="body-text body-text--on-accent">
        {connected
          ? "To add and change events from Vie, let it edit your Google Calendar. You'll approve it once with Google."
          : "Connect your Google Calendar to see and plan your days here."}
      </p>
      <div className="button-row">
        <a className="button button--small button--dark" href={`${loginUrl}?consent=true`}>
          {connected ? "Allow Vie to edit your calendar" : "Connect Google Calendar"}
        </a>
      </div>
    </section>
  );
}
