/** Public address of the site. Links that leave the device (share, invites, password reset)
 *  use it, because inside the mobile app `window.location.origin` is the app's local origin. */
export const SITE_URL = ((import.meta.env.VITE_PUBLIC_SITE_URL as string | undefined) || "https://www.opensport.app").replace(/\/$/, "");
