const anchors: Record<string, string> = { opus_context: 'Story estimate', supplied_audio: 'Supplied audio', audio_first_tts: 'Audio first' };
const sources: Record<string, string> = { model_estimate: 'Story estimate', user_edit: 'Edited', workspace_override: 'Output override', measured_audio: 'Measured audio', media_observed: 'Observed media' };
export const timeAnchorLabel = (value: string) => anchors[value] ?? 'Timing pending';
export const durationSourceLabel = (value: string) => sources[value] ?? 'Timing pending';
