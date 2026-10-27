// THE PROJECT COVER (Rule-Clear-Authority detail 10): the cover lives in Story Atom, owned by the project, input directly from
// the chat's explore pick with no media-service hop. story_atom_projects {action: 'cover', project_id, cover: {media_id} | {url, mime?}}.
// Story Atom keeps a reference, not the bytes: sa_projects.cover_media_id holds the media id, or the https url of the picture.
const fail = code => { throw new Error(code); };
const MAX_REF = 2048;

export async function setCover(store, project_id, cover) {
  const media_id = typeof cover?.media_id === 'string' && cover.media_id.trim() ? cover.media_id.trim() : null;
  const url = typeof cover?.url === 'string' && cover.url.trim() ? cover.url.trim() : null;
  if (!media_id === !url) fail('COVER_REQUIRED');   // exactly one of media_id / url
  if (url && !/^https:\/\/\S+$/.test(url)) fail('INVALID_COVER_URL');
  const ref = media_id ?? url;
  if (ref.length > MAX_REF) fail('INVALID_COVER');
  const row = await store.update('sa_projects', { id: project_id }, { cover_media_id: ref });
  return { project_id, cover_media_id: row.cover_media_id, cover_url: url, ...(cover?.mime ? { mime: String(cover.mime) } : {}) };
}
