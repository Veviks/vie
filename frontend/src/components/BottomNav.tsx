import type { ReactNode } from "react";
import { NavLink } from "react-router";

import { yearApi } from "../life";
import { useAsync } from "../useAsync";
import { VieIcon } from "./VieIcon";

const icon = (path: ReactNode) => (
  <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    {path}
  </svg>
);

const tabs = [
  { to: "/", label: "Home", icon: icon(<path d="M3 10.5 12 3l9 7.5V20a1 1 0 0 1-1 1h-5v-6h-6v6H4a1 1 0 0 1-1-1z" />) },
  {
    to: "/money",
    label: "Money",
    icon: icon(
      <>
        <rect x="3" y="6" width="18" height="13" rx="3" />
        <path d="M3 10h18" />
        <path d="M16 14.5h2" />
      </>,
    ),
  },
  { to: "/body", label: "Body", icon: icon(<path d="M22 12h-4l-3 9L9 3l-3 9H2" />) },
  { to: "/manifesto", label: "Manifesto", icon: icon(<path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z" />) },
];

// Only in the computer layout's sidebar; on the phone these are reached from the screens.
const more = [
  { to: "/calendar", label: "Calendar" },
  { to: "/alerts", label: "Alerts" },
  { to: "/account", label: "Account" },
];

/** The year has its own tab around New Year; the rest of the year it's reached from Manifesto. */
function YearTab() {
  const tab = useAsync(() => yearApi.tab(), [], "year.tab");
  if (!tab.data?.open) return null;
  return (
    <NavLink to="/year" className={({ isActive }) => "bottom-nav__tab bottom-nav__tab--year" + (isActive ? " bottom-nav__tab--active" : "")}>
      {tab.data.year}
    </NavLink>
  );
}

/** The pill at the bottom on a phone; a sidebar on a computer. */
export function BottomNav() {
  return (
    <nav aria-label="Main" className="bottom-nav">
      <div className="bottom-nav__brand" aria-hidden="true">
        <VieIcon size={40} />
        <span>Vie</span>
      </div>
      {tabs.map((tab) => (
        <NavLink key={tab.to} to={tab.to} end={tab.to === "/"} aria-label={tab.label} className={({ isActive }) => "bottom-nav__tab" + (isActive ? " bottom-nav__tab--active" : "")}>
          {() => (
            <>
              {tab.icon}
              <span className="bottom-nav__label">{tab.label}</span>
            </>
          )}
        </NavLink>
      ))}
      <YearTab />
      <div className="bottom-nav__more">
        {more.map((link) => (
          <NavLink key={link.to} to={link.to} className={({ isActive }) => "bottom-nav__link" + (isActive ? " bottom-nav__link--active" : "")}>
            {link.label}
          </NavLink>
        ))}
      </div>
    </nav>
  );
}
