-- Account deletion (App Store 5.1.1(v), Google Play user data policy).
--
-- The delete-account edge function removes the user's files, then deletes the auth user.
-- Everything below makes that one delete remove the whole account and never be blocked.
-- Measured on production 2026-11-30: these 10 constraints were the only ones without an
-- ON DELETE action on the paths from auth.users; every other link to public.users already cascades.

BEGIN;

-- auth.users -> public.users: the profile goes with the login, and from it everything
-- that already cascades (videos, analyses, match analyses, rosters, coach notes, progress).
ALTER TABLE public.users
  DROP CONSTRAINT users_auth_user_id_fkey,
  ADD CONSTRAINT users_auth_user_id_fkey FOREIGN KEY (auth_user_id) REFERENCES auth.users(id) ON DELETE CASCADE;

-- A duel belongs to both players: it goes with either player's account.
ALTER TABLE public.duels
  DROP CONSTRAINT duels_challenger_id_fkey,
  ADD CONSTRAINT duels_challenger_id_fkey FOREIGN KEY (challenger_id) REFERENCES public.users(id) ON DELETE CASCADE,
  DROP CONSTRAINT duels_opponent_id_fkey,
  ADD CONSTRAINT duels_opponent_id_fkey FOREIGN KEY (opponent_id) REFERENCES public.users(id) ON DELETE CASCADE,
  DROP CONSTRAINT duels_winner_id_fkey,
  ADD CONSTRAINT duels_winner_id_fkey FOREIGN KEY (winner_id) REFERENCES public.users(id) ON DELETE SET NULL,
  -- Duel <-> video links are optional (nullable): the other player's video stays.
  DROP CONSTRAINT duels_challenger_video_id_fkey,
  ADD CONSTRAINT duels_challenger_video_id_fkey FOREIGN KEY (challenger_video_id) REFERENCES public.videos(id) ON DELETE SET NULL,
  DROP CONSTRAINT duels_opponent_video_id_fkey,
  ADD CONSTRAINT duels_opponent_video_id_fkey FOREIGN KEY (opponent_video_id) REFERENCES public.videos(id) ON DELETE SET NULL;

ALTER TABLE public.videos
  DROP CONSTRAINT videos_duel_id_fkey,
  ADD CONSTRAINT videos_duel_id_fkey FOREIGN KEY (duel_id) REFERENCES public.duels(id) ON DELETE SET NULL;

-- Team match records and research labels outlive the person who entered them.
ALTER TABLE public.matches
  DROP CONSTRAINT matches_created_by_fkey,
  ADD CONSTRAINT matches_created_by_fkey FOREIGN KEY (created_by) REFERENCES public.users(id) ON DELETE SET NULL;

ALTER TABLE public.metric_observations
  DROP CONSTRAINT metric_observations_created_by_fkey,
  ADD CONSTRAINT metric_observations_created_by_fkey FOREIGN KEY (created_by) REFERENCES public.users(id) ON DELETE SET NULL;

-- Deprecated table (pending DROP) must not block a coach's deletion.
ALTER TABLE public._deprecated_training_plans
  DROP CONSTRAINT training_plans_coach_id_fkey,
  ADD CONSTRAINT training_plans_coach_id_fkey FOREIGN KEY (coach_id) REFERENCES public.users(id) ON DELETE CASCADE;

COMMIT;
