import { createRoot } from "react-dom/client";
import App from "./App.tsx";
import "./index.css";
import "./redesign.css";
import "./i18n";
import { setupNativeApp } from "./native/app";

setupNativeApp();

const root = createRoot(document.getElementById("root")!);

root.render(<App />);
