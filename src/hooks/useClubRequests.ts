import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { SupabaseClient } from "@supabase/supabase-js";
import { supabase } from "@/integrations/supabase/client";

/**
 * Match-analysis requests from the public /clubs page
 * (supabase/migrations/20261231_club_analysis_requests.sql). Anyone can insert;
 * only admins can read and update. The table is not in the generated Database type yet.
 */
const db = () => supabase as unknown as SupabaseClient;
const KEY = "club-requests";

export type ClubRequestChannel = "whatsapp" | "telegram";
export type ClubRequestStatus = "new" | "contacted" | "done" | "declined";
export const CLUB_REQUEST_STATUSES: ClubRequestStatus[] = ["new", "contacted", "done", "declined"];

export type NewClubRequest = {
  club: string;
  contact_name: string;
  phone: string;
  channel: ClubRequestChannel;
  video_url: string | null;
  comment: string | null;
  language: string;
};

export type ClubRequestRow = NewClubRequest & { id: string; created_at: string; status: ClubRequestStatus };

export async function submitClubRequest(request: NewClubRequest) {
  const { error } = await db().from("club_analysis_requests").insert(request);
  if (error) throw error;
}

export function useClubRequests() {
  return useQuery({
    queryKey: [KEY],
    queryFn: async () => {
      const { data, error } = await db().from("club_analysis_requests").select("*").order("created_at", { ascending: false });
      if (error) throw error;
      return data as ClubRequestRow[];
    },
  });
}

export function useSetClubRequestStatus() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, status }: { id: string; status: ClubRequestStatus }) => {
      const { error } = await db().from("club_analysis_requests").update({ status }).eq("id", id);
      if (error) throw error;
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: [KEY] }),
  });
}

/** International digits of a number; a Kazakh local "8 7xx…" becomes "7 7xx…". */
export function phoneDigits(phone: string) {
  const digits = phone.replace(/\D/g, "");
  return digits.length === 11 && digits.startsWith("8") ? `7${digits.slice(1)}` : digits;
}

/** Chat links by phone number: WhatsApp takes digits only, Telegram takes +digits. */
export const whatsappUrl = (phone: string) => `https://wa.me/${phoneDigits(phone)}`;
export const telegramUrl = (phone: string) => `https://t.me/+${phoneDigits(phone)}`;
