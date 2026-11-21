import { existsSync, readFileSync } from 'node:fs';

// The callable skills. Each lives in skills/<dir>/SKILL.md; the frontmatter is stripped. Hosts reach them two ways:
// prompts/list and prompts/get (picked by the person in hosts that show prompts) and the get_skill tool (the model loads
// one itself; ChatGPT and most chat hosts have no prompt picker). Both serve the same text.
// Story graphing is Story Atom's (story_atom_skill); Morpheus Wire keeps the media skills only.
const SKILL_FILES = [
  ['morpheus_media_style', 'morpheus-media-style', 'Make ONE style reference picture, confirm it, link it as the STYLE REFERENCE every later image borrows its look from, and transfer style when a workspace differs.'],
  ['morpheus_generate_references', 'morpheus-generate-references', 'Cast images: confirm states, then the identities, states, locations and props the workspace needs (references wave or generate_all), and promote the creator\'s photos.'],
  ['morpheus_director_boards', 'morpheus-director-boards', 'Generate, review and approve the storyboard (1 to 6 frames, one at a time); the director board is composed from it and formats the clip prompt.'],
  ['morpheus_video', 'morpheus-video', 'Render one Seedance clip (720p by default) per accepted storyboard, inspect it, carry its ending, and fix single moments with clip edits.'],
  ['morpheus_audio_and_assembly', 'morpheus-audio-and-assembly', 'Set the A1 master song, plan the VO narration, choose clip sound and assemble the final film.'],
  ['morpheus_provider_execution', 'morpheus-provider-execution', 'The exact plan-to-paid-job procedure and route table (models, sizes, fallbacks, the 720p video default).'],
  ['morpheus_base_references', 'morpheus_base_references', 'Establish approved canonical identities from the Story Atom graph and existing sources.'],
  ['morpheus_state_references', 'morpheus_state_references', 'Edit approved base identities into scoped wardrobe, condition and location states.'],
  ['morpheus_reference_identity_tagging', 'morpheus_reference_identity_tagging', 'Keep a tagged copy of every approved reference for generation and the clean copy for the person.'],
  ['morpheus_visual_review_and_refinement', 'morpheus_visual_review_and_refinement', 'Inspect image results, explain defects and target only necessary edits.'],
  ['morpheus_output_routing', 'morpheus_output_routing', 'Route creator intent to video, comic, product showcase, music video, trailer, still image or custom output format.'],
  ['morpheus_comic_production', 'comic_production', 'Produce sequential comic pages (1..6 panels per page at 2:3), letter dialogue and sound effects, and export PDF/ZIP comic bundles.'],
  ['morpheus_product_showcase', 'product_showcase', 'Produce product showcases, commercials, and feature reels using variable-length beat picks (1 to 6 time points), prop/state grids, and timeline assembly.'],
  ['morpheus_music_video', 'music_video', 'Produce music videos synchronized to a master audio track (A1), mapping sequential time points to musical bars and phrases.'],
  ['morpheus_trailer_production', 'trailer_production', 'Plan, arrange, and produce a non-linear trailer from the Story Atom graph with spoiler protection and ducked V.O. narration.'],
  ['morpheus_spatial_staging', 'spatial_staging', 'Build 3D location worlds and stage multi-character or product camera blocking in SpatialLang via custom_world and custom_scene.'],
  ['morpheus_workflow_orchestrator', 'morpheus-workflow-orchestrator', 'Start or resume media work on a workspace in the operator flow order (style reference, cover, cast images, storyboards, director board, clips, assembly) and route each stage to its skill, with gates, recovery and truthful reporting.'],
];

const read = path => {
  const url = new URL(path, import.meta.url);
  if (!existsSync(url)) throw new Error('Missing Morpheus skill file: ' + path);
  return readFileSync(url, 'utf8').replace(/\r\n/g, '\n');
};
const body = text => text.replace(/^---\n[\s\S]*?\n---\n/, '').trim();

export const SKILLS = SKILL_FILES.map(([name, dir, description]) => ({ name, description, path: `skills/${dir}/SKILL.md`, text: body(read(`../../skills/${dir}/SKILL.md`)) }));
export const SKILL_NAMES = SKILLS.map(s => s.name);
export const skillByName = name => SKILLS.find(s => s.name === name) || null;

export const ORCHESTRATION_PROMPTS = SKILLS.map(({ name, description, text }) => ({ name, description, text }));
