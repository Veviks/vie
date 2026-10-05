import { Link, useLocation } from "react-router";

import { loginUrl } from "../api";
import { Brand } from "../components/Brand";

export function NotInvited() {
  const email = new URLSearchParams(useLocation().hash.slice(1)).get("email");

  return (
    <main className="screen screen--auth">
      <Brand />
      <div className="auth-actions">
        <section className="card card--compact">
          <h2 className="card__heading">You're not on the list yet</h2>
          <p className="body-text">
            Vie is invite-only. Ask Eva to add {email ? <span className="emphasis">{email}</span> : "your email"}, then try again.
          </p>
        </section>
        <a className="button button--primary" href={loginUrl}>
          Try another account
        </a>
        <Link className="button button--quiet" to="/login" replace>
          Back
        </Link>
      </div>
    </main>
  );
}
