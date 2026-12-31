-- Requests for a full-match analysis, left by clubs on the public /clubs page.
-- Anyone may submit one; only admins (public.admin_users) can read it and change its status.

CREATE TABLE public.club_analysis_requests (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  created_at timestamptz NOT NULL DEFAULT now(),
  club text NOT NULL CHECK (char_length(btrim(club)) BETWEEN 1 AND 120),
  contact_name text NOT NULL CHECK (char_length(btrim(contact_name)) BETWEEN 1 AND 120),
  phone text NOT NULL CHECK (char_length(phone) <= 40 AND char_length(regexp_replace(phone, '\D', '', 'g')) BETWEEN 10 AND 15),
  channel text NOT NULL CHECK (channel IN ('whatsapp', 'telegram')),
  video_url text CHECK (char_length(video_url) <= 500),
  comment text CHECK (char_length(comment) <= 1000),
  language text CHECK (char_length(language) <= 8),
  status text NOT NULL DEFAULT 'new' CHECK (status IN ('new', 'contacted', 'done', 'declined'))
);

ALTER TABLE public.club_analysis_requests ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON public.club_analysis_requests FROM anon, authenticated;
GRANT INSERT ON public.club_analysis_requests TO anon, authenticated;
GRANT SELECT, UPDATE ON public.club_analysis_requests TO authenticated;

CREATE POLICY "anyone submits a new request" ON public.club_analysis_requests
  FOR INSERT TO anon, authenticated WITH CHECK (status = 'new');

CREATE POLICY "admins read requests" ON public.club_analysis_requests
  FOR SELECT TO authenticated USING (public.is_admin());

CREATE POLICY "admins update requests" ON public.club_analysis_requests
  FOR UPDATE TO authenticated USING (public.is_admin()) WITH CHECK (public.is_admin());
