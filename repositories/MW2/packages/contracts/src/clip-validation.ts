export type ClipMachineCheckInput = {
  full_decode: boolean;
  native_audio: boolean;
  duration_delta_ticks: number;
  generate_audio: boolean;
  prompt_forbids_music: boolean;
  dialogue_cue_count: number;
  predecessor_required: boolean;
  predecessor_present: boolean;
};

export type ClipMachineValidation = {
  full_decode: boolean;
  expected_duration: boolean;
  native_audio_present: boolean;
  dialogue_correctness: 'native_audio_with_cues' | 'no_cues' | 'failed_closed_no_audio';
  music_absence: 'prompt_constrained' | 'failed_closed_constraint_missing';
  continuity: 'first_segment' | 'predecessor_clip' | 'failed_closed_predecessor_missing';
  continuation_eligible: boolean;
  review_required: false;
  validated_clip: boolean;
  machine_reasons: string[];
};

const DURATION_TOLERANCE_TICKS = 12_000;

export function machineValidateClip(input: ClipMachineCheckInput): ClipMachineValidation {
  const reasons: string[] = [];
  if (!input.full_decode) reasons.push('clip_decode_failed');
  if (!input.native_audio) reasons.push('clip_native_audio_missing');
  const expected_duration = Math.abs(input.duration_delta_ticks) <= DURATION_TOLERANCE_TICKS;
  if (!expected_duration) reasons.push('clip_duration_outside_segment');

  let dialogue: ClipMachineValidation['dialogue_correctness'] = 'no_cues';
  if (input.dialogue_cue_count > 0) {
    if (input.native_audio) dialogue = 'native_audio_with_cues';
    else { dialogue = 'failed_closed_no_audio'; reasons.push('clip_dialogue_audio_missing'); }
  }

  let music: ClipMachineValidation['music_absence'] = 'prompt_constrained';
  if (!input.generate_audio || !input.prompt_forbids_music) {
    music = 'failed_closed_constraint_missing';
    reasons.push('clip_music_constraint_missing');
  }

  let continuity: ClipMachineValidation['continuity'] = 'first_segment';
  if (input.predecessor_required) {
    if (input.predecessor_present) continuity = 'predecessor_clip';
    else { continuity = 'failed_closed_predecessor_missing'; reasons.push('clip_predecessor_missing'); }
  }

  const ok = reasons.length === 0;
  return {
    full_decode: input.full_decode,
    expected_duration,
    native_audio_present: input.native_audio,
    dialogue_correctness: dialogue,
    music_absence: music,
    continuity,
    continuation_eligible: ok,
    review_required: false,
    validated_clip: ok,
    machine_reasons: reasons,
  };
}
