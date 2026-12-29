import { useEffect } from "react";
import { Link } from "react-router";

import { alertsApi } from "../alerts";
import { useKept } from "../kept";

export function Bell() {
  const [unread, setUnread] = useKept<number>("unread");

  useEffect(() => {
    const load = () => void alertsApi.unread().then(setUnread).catch(() => undefined);
    load();
    // Refresh when the app comes back to the foreground, e.g. after tapping a notification.
    document.addEventListener("visibilitychange", load);
    return () => document.removeEventListener("visibilitychange", load);
  }, []);

  return (
    <Link to="/alerts" className="icon-button bell" aria-label={unread ? `Alerts, ${unread} new` : "Alerts"}>
      <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9" />
        <path d="M10.3 21a1.94 1.94 0 0 0 3.4 0" />
      </svg>
      {unread !== null && unread > 0 && <span className="bell__dot" />}
    </Link>
  );
}
