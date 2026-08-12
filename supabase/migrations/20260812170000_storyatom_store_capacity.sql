-- Story Atom's authored SQLite checkpoint grows with the complete scene,
-- dialogue, movement, frame, and video-prompt history. A production comic
-- reached 65,966,080 bytes after its frame-authoring wave, while the private
-- project-assets bucket inherited Supabase's 50 MiB default and rejected the
-- only durable copy with EntityTooLarge.
--
-- Keep this state in Supabase Object Storage (never on a persistent local
-- project volume) and leave headroom for the remaining authoring wave.

begin;

insert into storage.buckets (id, name, public, file_size_limit)
values ('project-assets', 'project-assets', false, 536870912)
on conflict (id) do update
set file_size_limit = greatest(
    coalesce(storage.buckets.file_size_limit, 0),
    excluded.file_size_limit
);

commit;
