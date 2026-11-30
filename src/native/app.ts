import { Capacitor, SystemBars, SystemBarsStyle } from "@capacitor/core";
import { LocalNotifications } from "@capacitor/local-notifications";
import { Share } from "@capacitor/share";

/** True inside the Android / iOS app, false on the website. */
export const isNativeApp = Capacitor.isNativePlatform();
const platform = Capacitor.getPlatform();

/** Runs once, before React renders. */
export function setupNativeApp() {
  if (!isNativeApp) return;
  document.documentElement.dataset.nativeApp = platform;
  if (platform === "ios") {
    // iOS lays the web view under the status bar and home indicator. With viewport-fit=cover the page
    // gets env(safe-area-inset-*), which the sticky header and the bottom nav pad by (redesign.css).
    // Android needs nothing: Capacitor pads the web view itself when the page does not ask for cover.
    const viewport = document.querySelector('meta[name="viewport"]');
    if (!viewport) throw new Error("index.html has no viewport meta tag");
    viewport.setAttribute("content", `${viewport.getAttribute("content")}, viewport-fit=cover`);
  }
}

/** Status bar icons: light over the dark landing header on iOS (the header sits under the bar there), dark otherwise. */
export function setStatusBarStyle(darkHeader: boolean) {
  if (!isNativeApp) return;
  void SystemBars.setStyle({ style: platform === "ios" && darkHeader ? SystemBarsStyle.Dark : SystemBarsStyle.Light });
}

/** System share sheet: native in the app; on the website the Web Share API, or the link is copied. */
export async function shareLink(title: string, url: string): Promise<"shared" | "copied"> {
  if (isNativeApp) {
    await Share.share({ title, url });
    return "shared";
  }
  if (navigator.share) {
    await navigator.share({ title, url });
    return "shared";
  }
  await navigator.clipboard.writeText(url);
  return "copied";
}

/** The person closed the share sheet without sharing. */
export function isShareCancelled(error: unknown) {
  return (error instanceof DOMException && error.name === "AbortError") || (error instanceof Error && /cancel/i.test(error.message));
}

const RETEST_REMINDER_ID = 7001;
const WEEK_MS = 7 * 24 * 60 * 60 * 1000;

/** After a test, remind the player in a week to film the same kick again. Replaces the previous reminder. */
export async function scheduleRetestReminder(title: string, body: string) {
  if (!isNativeApp) return;
  const { display } = await LocalNotifications.requestPermissions();
  if (display !== "granted") return; // The player said no; nothing to schedule.
  await LocalNotifications.cancel({ notifications: [{ id: RETEST_REMINDER_ID }] });
  await LocalNotifications.schedule({
    notifications: [{ id: RETEST_REMINDER_ID, title, body, schedule: { at: new Date(Date.now() + WEEK_MS), allowWhileIdle: true }, isExactNotification: false }],
  });
}
