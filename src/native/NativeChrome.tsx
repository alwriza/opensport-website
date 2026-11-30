import { useEffect, useState } from "react";
import { useLocation } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { WifiOff } from "lucide-react";
import { isNativeApp, setStatusBarStyle } from "@/native/app";

// Routes that open with the dark landing header (navbar.tsx `landing`).
const DARK_HEADER_ROUTES = ["/", "/demo/home", "/about"];

/** App-only chrome: status bar style per screen and a notice while the device is offline. */
export function NativeChrome() {
  const { pathname } = useLocation();
  const { t } = useTranslation("account");
  const [online, setOnline] = useState(() => navigator.onLine);

  useEffect(() => setStatusBarStyle(DARK_HEADER_ROUTES.includes(pathname)), [pathname]);

  useEffect(() => {
    const update = () => setOnline(navigator.onLine);
    window.addEventListener("online", update);
    window.addEventListener("offline", update);
    return () => {
      window.removeEventListener("online", update);
      window.removeEventListener("offline", update);
    };
  }, []);

  if (!isNativeApp || online) return null;
  return (
    <div role="status" className="native-offline">
      <WifiOff aria-hidden="true" />
      <span>{t("native.offline")}</span>
    </div>
  );
}
