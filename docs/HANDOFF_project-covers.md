# Handoff: project covers (core + database)

The project library (`src/ui/library.jsx`) shows each project as a 2:3 cover tile, streaming-app style. It already
draws a real cover when the project list carries one (`cover_url` on each project); until then each project shows its
own seeded stand-in art. Storing and serving covers needs the shared core and the database, which this repository does
not own. Changes for `morpheus-cloud-mcp`, then `npm run sync-core` here:

## 1. Database (new additive migration)

- `alter table public.mwcp_projects add column cover_asset_id uuid null references public.mwcp_media(id) on delete set null;`
  (use the media table's real name and key).
- `list_projects` returns it: add `cover_asset_id` to the selected columns.
- New gateway action `set_project_cover(project_id, asset_id, expected_revision?)`: checks the asset belongs to the
  project and owner, is a ready image, then sets `cover_asset_id`. Not a graph revision; no idempotency key needed
  beyond the usual.

## 2. Core tools

- `list_projects` and `open_workspace` (library branch): sign a short-lived preview URL for each `cover_asset_id`
  (as media previews are signed today) and return it as `cover_url` on each project.
- New tool `set_project_cover` (scope `projects:write`, `media:read`): `{ project_id, asset_id }`. Receipt: "Set the
  cover of <project>". Add it to `REFRESH_AFTER` handling so an open library refreshes.

## 3. "Make my cover image" (model instructions)

Add to the server instructions (or the plugin's skill) so the model knows the flow when a user asks for a cover:

> When the user asks to make, generate or change their project's cover image: read the project (name, logline,
> main cast and places from the graph), write one image prompt for a cinematic poster — portrait, 2:3 (1024×1536),
> a single strong subject, no text or lettering, in the project's media style. Generate it with the connected image
> provider, import it into the project's media, then call `set_project_cover` with that asset. Tell the user the
> cover is set; the library shows it on their project's tile.

2:3 portrait is the canonical cover shape (it is what the tiles and the desktop studio's covers use, and 1024×1536 is
a size the image models accept).

## 4. Check

After deploying: ask the chat "make my cover image" on a project, then open the library — the project's tile and the
Continue hero show the generated cover. Click **Refresh tools** on the ChatGPT app after the deploy so it sees the new
tool.
