import { Link } from "react-router";

import { useAuth, useMe } from "../auth";
import { NotificationsCard } from "../components/NotificationsCard";
import { ThemeCard } from "../components/ThemeCard";
import { WhatsAppCard } from "../components/WhatsAppCard";

/** Temporary until Settings is designed: who you are, Calendar status, sign out. */
export function Account() {
  const me = useMe();
  const { signOut } = useAuth();

  return (
    <>
      <header className="home-header">
        <Link to="/" className="icon-button" aria-label="Back">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <path d="m15 18-6-6 6-6" />
          </svg>
        </Link>
      </header>
      <h1 className="title">Account</h1>
      <section className="card">
        <p className="body-text">
          {me.is_demo ? (
            <>You're in the demo, as Maya.</>
          ) : (
            <>
              Signed in as <span className="emphasis">{me.email}</span>
              {me.is_admin && " · admin"}
            </>
          )}
        </p>
        <span className="status">
          <span className={"status__dot " + (me.calendar_connected ? "status__dot--ok" : "status__dot--down")} />
          {me.is_demo ? "A sample calendar" : me.calendar_connected ? "Google Calendar connected" : "Google Calendar not connected"}
        </span>
        <button className="button button--secondary" onClick={() => void signOut()}>
          {me.is_demo ? "Leave the demo" : "Sign out"}
        </button>
      </section>
      <ThemeCard />

      <NotificationsCard />
      <WhatsAppCard />
      <p className="fine-print">
        <a href={`${import.meta.env.VITE_API_URL ?? "http://localhost:8000"}/privacy`}>Privacy policy</a>
      </p>
    </>
  );
}
