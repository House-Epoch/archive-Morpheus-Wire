-- agent: Roxy. Transcripts follow owned editor media; no direct project_id exists.
-- NOT VALID preserves pre-existing unrelated orphan records while protecting new writes.
ALTER TABLE public.studio_editor_transcripts
  ADD CONSTRAINT studio_editor_transcripts_media_fk
  FOREIGN KEY (user_id, editor_media_id)
  REFERENCES public.studio_editor_media(user_id, id) ON DELETE CASCADE NOT VALID;
