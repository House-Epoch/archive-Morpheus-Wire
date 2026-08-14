-- Comic pages are primary paid media, not generic project files. Reclassify
-- existing rows so cold replicas can restore their Story Atom CID pointers
-- without scanning every miscellaneous project file on each workspace load.

update public.morpheuswire_project_assets
set
    asset_kind = 'comic_page',
    updated_at = timezone('utc', now())
where asset_kind = 'project_file'
  and logical_path ~ '^comic/pages/[^/]+\.(png|jpg|jpeg|webp)$';
