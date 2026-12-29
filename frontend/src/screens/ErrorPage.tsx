import { useEffect } from "react";
import { isRouteErrorResponse, useRouteError } from "react-router";

import { reportCrash } from "../api";
import { Brand } from "../components/Brand";

/** Any page that doesn't exist, or a screen that broke. */
export function ErrorPage() {
  const error = useRouteError();
  const missing = isRouteErrorResponse(error) && error.status === 404;

  useEffect(() => {
    if (!missing) reportCrash(error);
  }, [error, missing]);

  // The page may exist in a newer version than the one saved on this device: look for it now.
  // main.tsx reloads by itself once it's in.
  useEffect(() => {
    void navigator.serviceWorker
      ?.getRegistration()
      .then((registration) => registration?.update())
      .catch(() => undefined);
  }, []);

  return (
    <main className="screen screen--auth">
      <Brand />
      <div className="auth-actions">
        <section className="card card--compact" role="alert">
          <h2 className="card__heading">{missing ? "This page isn't here" : "Something went wrong"}</h2>
          <p className="body-text">{missing ? "The link may be old, or have a typo in it." : "It's Vie, not you. Loading it again usually helps."}</p>
        </section>
        {/* Full page loads on purpose, so the newest version is what opens. */}
        {!missing && (
          <button type="button" className="button button--primary" onClick={() => window.location.reload()}>
            Try again
          </button>
        )}
        <a className={"button " + (missing ? "button--primary" : "button--quiet")} href="/">
          Go to Vie
        </a>
      </div>
    </main>
  );
}
