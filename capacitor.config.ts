import type { CapacitorConfig } from "@capacitor/cli";

// The app ships the site's own build (`npm run build:app` → dist): it opens instantly,
// shows the app's own screens without a network round trip, and talks to the same Supabase.
// Links meant for other people (share, invites, password reset) use SITE_URL (src/lib/site.ts),
// never the app's local origin.
const config: CapacitorConfig = {
  appId: "app.opensport",
  appName: "OPENsport",
  webDir: "dist",
  backgroundColor: "#F3F1EC",
  plugins: {
    SplashScreen: { launchShowDuration: 800, backgroundColor: "#000000" },
    LocalNotifications: { smallIcon: "ic_stat_opensport", iconColor: "#0E5C3A" },
  },
};

export default config;
