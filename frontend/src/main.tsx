import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { createBrowserRouter, RouterProvider } from "react-router";

import { Layout } from "./components/Layout";
import { Body } from "./screens/Body";
import { Home } from "./screens/Home";
import { Manifesto } from "./screens/Manifesto";
import { Money } from "./screens/Money";
import "./styles/global.css";

const router = createBrowserRouter([
  {
    element: <Layout />,
    children: [
      { path: "/", element: <Home /> },
      { path: "/money", element: <Money /> },
      { path: "/body", element: <Body /> },
      { path: "/manifesto", element: <Manifesto /> },
    ],
  },
]);

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <RouterProvider router={router} />
  </StrictMode>,
);
