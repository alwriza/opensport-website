import { serve } from "https://deno.land/std@0.168.0/http/server.ts";
import { createClient, type SupabaseClient } from "https://esm.sh/@supabase/supabase-js@2";

/**
 * Deletes the caller's account: their files in Storage, then their auth user.
 * Deleting the auth user removes public.users and everything that cascades from it
 * (see migrations/20261130_account_deletion.sql).
 * Files go first so that a failure leaves the account in place and the user can retry.
 */

const corsHeaders = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers": "authorization, x-client-info, apikey, content-type",
};

// Every bucket that stores user files under `{app user id}/...`.
const BUCKETS = ["videos", "player-videos", "match-videos", "match-results"] as const;
type Bucket = (typeof BUCKETS)[number];

function json(body: unknown, status: number) {
  return new Response(JSON.stringify(body), { status, headers: { ...corsHeaders, "Content-Type": "application/json" } });
}

/** All object paths under `prefix/`, at any depth (Storage lists one folder level per call). */
async function listAll(admin: SupabaseClient, bucket: Bucket, prefix: string): Promise<string[]> {
  const paths: string[] = [];
  const folders = [prefix];
  while (folders.length) {
    const folder = folders.pop()!;
    for (let offset = 0; ; offset += 1000) {
      const { data, error } = await admin.storage.from(bucket).list(folder, { limit: 1000, offset });
      if (error) throw new Error(`list ${bucket}/${folder}: ${error.message}`);
      for (const item of data) {
        const path = `${folder}/${item.name}`;
        if (item.id === null) folders.push(path);
        else paths.push(path);
      }
      if (data.length < 1000) break;
    }
  }
  return paths;
}

async function userFiles(admin: SupabaseClient, appUserId: string): Promise<Map<Bucket, Set<string>>> {
  const files = new Map<Bucket, Set<string>>(BUCKETS.map((bucket) => [bucket, new Set<string>()]));

  const { data: videos, error: videosError } = await admin.from("videos").select("storage_path").eq("user_id", appUserId);
  if (videosError) throw new Error(`videos: ${videosError.message}`);
  for (const video of videos) if (video.storage_path) files.get("videos")!.add(video.storage_path);

  const { data: matches, error: matchesError } = await admin
    .from("match_analyses").select("video_path, annotated_video_path, results_path").eq("user_id", appUserId);
  if (matchesError) throw new Error(`match_analyses: ${matchesError.message}`);
  for (const match of matches) {
    if (match.video_path) files.get("match-videos")!.add(match.video_path);
    if (match.annotated_video_path) files.get("match-results")!.add(match.annotated_video_path);
    if (match.results_path) files.get("match-results")!.add(match.results_path);
  }

  for (const bucket of BUCKETS) for (const path of await listAll(admin, bucket, appUserId)) files.get(bucket)!.add(path);
  return files;
}

serve(async (req) => {
  if (req.method === "OPTIONS") return new Response(null, { headers: corsHeaders });
  if (req.method !== "POST") return json({ error: "method_not_allowed" }, 405);

  const authHeader = req.headers.get("Authorization");
  if (!authHeader) return json({ error: "missing_authorization" }, 401);

  const url = Deno.env.get("SUPABASE_URL")!;
  const caller = createClient(url, Deno.env.get("SUPABASE_ANON_KEY")!, { global: { headers: { Authorization: authHeader } } });
  const { data: { user }, error: authError } = await caller.auth.getUser();
  if (authError || !user) return json({ error: "unauthorized" }, 401);

  const admin = createClient(url, Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!, { auth: { persistSession: false } });

  try {
    const { data: appUser, error: appUserError } = await admin.from("users").select("id").eq("auth_user_id", user.id).maybeSingle();
    if (appUserError) throw new Error(`users: ${appUserError.message}`);

    let removed = 0;
    if (appUser) {
      for (const [bucket, set] of await userFiles(admin, appUser.id)) {
        const paths = [...set];
        for (let i = 0; i < paths.length; i += 100) {
          const { error } = await admin.storage.from(bucket).remove(paths.slice(i, i + 100));
          if (error) throw new Error(`remove ${bucket}: ${error.message}`);
        }
        removed += paths.length;
      }
    }

    const { error: deleteError } = await admin.auth.admin.deleteUser(user.id);
    if (deleteError) throw new Error(`deleteUser: ${deleteError.message}`);

    console.log("account deleted", { authUserId: user.id, appUserId: appUser?.id ?? null, filesRemoved: removed });
    return json({ deleted: true }, 200);
  } catch (error) {
    console.error("delete-account failed", { authUserId: user.id, error: String(error) });
    return json({ error: "delete_failed" }, 500);
  }
});
