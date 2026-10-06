import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { createBrowserRouter, RouterProvider } from "react-router";

import { AuthProvider } from "./auth";
import { Layout } from "./components/Layout";
import { RequireAuth } from "./components/RequireAuth";
import { Account } from "./screens/Account";
import { Alerts } from "./screens/Alerts";
import { AuthCallback } from "./screens/AuthCallback";
import { Body } from "./screens/Body";
import { EditBudgets } from "./screens/EditBudgets";
import { Expenses } from "./screens/Expenses";
import { Home } from "./screens/Home";
import { Login } from "./screens/Login";
import { Manifesto } from "./screens/Manifesto";
import { Money } from "./screens/Money";
import { NotInvited } from "./screens/NotInvited";
import { Welcome } from "./screens/Welcome";
import "./styles/global.css";

const router = createBrowserRouter([
  { path: "/login", element: <Login /> },
  { path: "/not-invited", element: <NotInvited /> },
  { path: "/auth", element: <AuthCallback /> },
  {
    element: <RequireAuth />,
    children: [
      { path: "/welcome", element: <Welcome /> },
      {
        element: <Layout />,
        children: [
          { path: "/", element: <Home /> },
          { path: "/money", element: <Money /> },
          { path: "/money/expenses", element: <Expenses /> },
          { path: "/money/budgets", element: <EditBudgets /> },
          { path: "/account", element: <Account /> },
          { path: "/alerts", element: <Alerts /> },
          { path: "/body", element: <Body /> },
          { path: "/manifesto", element: <Manifesto /> },
        ],
      },
    ],
  },
]);

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <AuthProvider>
      <RouterProvider router={router} />
    </AuthProvider>
  </StrictMode>,
);
