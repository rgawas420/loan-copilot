import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App.jsx";
import ConsentBanner from "./consent.jsx";
import { registerServiceWorker } from "./pwa.js";
import { startTraffic } from "./traffic.js";
import "./styles.css";
import "./skin-pb.css";

registerServiceWorker();
startTraffic();                  // Admin > Traffic: count this page (TRAFFIC.md)

createRoot(document.getElementById("root")).render(
  <StrictMode>
    <App />
    <ConsentBanner />
  </StrictMode>,
);
