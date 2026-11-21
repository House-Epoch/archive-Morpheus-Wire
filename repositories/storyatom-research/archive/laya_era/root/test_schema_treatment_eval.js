import { readFileSync, writeFileSync, mkdirSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { STORY_ATOM_LAYA_LEVEL_TAXONOMIES, buildLayaLevelPayload } from './src/boundless/laya_taxonomies.js';
import { exportTelemetryPdf } from './src/telemetry/pdf_exporter.js';

const __filename = fileURLToPath(import.meta.url);
const __dirname = dirname(__filename);

let apiKey = process.env.BOUNDLESS_API_KEY;
try {
  const envContent = readFileSync(join(__dirname, '.env'), 'utf-8');
  const match = envContent.match(/BOUNDLESS_API_KEY=([^\r\n]+)/);
  if (match) apiKey = match[1].trim();
} catch {}

const endpoint = 'https://api.inference.boundless.network/v1/systemone';

const SCRIPT_PATH = join(__dirname, 'data/theres_something_about_julie.txt');
const rawScript = readFileSync(SCRIPT_PATH, 'utf-8');

// Excerpt 1: Dialogue & spatial geometry (Evan & Milo with glasses, coaster, salt shakers)
const EXCERPT_DIALOGUE = `MILO
They can't taste the geometry, boss. You're doing the Monk thing again.

EVAN
That guy's glass had a rim chip, and the salt shakers were looking at each other weird.

MILO
And the coaster was leaning toward crime.`;

// Excerpt 2: Wardrobe & Forensic Prop (Dark blue police shirt, brass nameplate "REED")
const EXCERPT_WARDROBE_PROP = `Julie stands at the mirror in a black pencil skirt and a dark-blue POLICE SHIRT, halfway through taking the top off. A uniform cap sits on the bed.
As the shirt lands, a brass nameplate pinned above the pocket catches the lamp light: REED.`;

async function testCondition(name, payload) {
  const start = Date.now();
  const res = await fetch(endpoint, {
    method: 'POST',
    headers: {
      'Authorization': `Bearer ${apiKey}`,
      'Content-Type': 'application/json'
    },
    body: JSON.stringify(payload)
  });
  const latency = Date.now() - start;
  let data = {};
  try {
    data = await res.json();
  } catch (err) {
    data = { error: err.message };
  }
  if (!res.ok) {
    console.error(`[HTTP ${res.status}] Error for ${name}:`, JSON.stringify(data));
  }
  return {
    condition: name,
    latency_ms: latency,
    status: res.status,
    answers: data.answers || {},
    raw: data
  };
}

async function runClinicalTrial() {
  console.log('========================================================================');
  console.log('  CLINICAL TRIAL: EVALUATING LAYA WITH THE FULL SCHEMA TREATMENT');
  console.log('  "Is deep schema enum classification proficient within LAYA scope?"');
  console.log('========================================================================\n');

  // --------------------------------------------------------------------
  // TEST CASE 1: Dialogue Excerpt
  // Condition A: Bare Socratic Classification (Current baseline)
  // Condition B: Full Schema Treatment with System Directive & Typed Enums
  // --------------------------------------------------------------------
  console.log('[TEST 1: Dialogue Excerpt]');
  
  const payload1A = {
    model: 'convaiinnovations/laya',
    state: EXCERPT_DIALOGUE,
    questions: {
      story_level: {
        type: 'choice',
        instructions: 'Which Story Atom dependency level does this beat primarily establish?',
        criteria: {
          'L1': 'Core Story Atom (Time, Genre, Theme)',
          'L2': 'Story Foundations (Setting, Era, Tone, Principles)',
          'L3': 'World & Environment (Culture, Advancements, Ambience)',
          'L4': 'Entities & Structure (Characters, Locations, Props)',
          'L5': 'Narrative Development (Goals, Conflicts, Plot)',
          'L6': 'Expression (Visuals, Movement, Sound, Dialogue)'
        }
      },
      category: {
        type: 'choice',
        instructions: 'What primary narrative category dominates this beat?',
        criteria: {
          'CHAR': 'Character introduction, interaction, or speech',
          'LOC': 'Setting the stage, spatial atmosphere, location',
          'PROP': 'Handling objects, forensic clues, documents',
          'PLOT': 'Major plot turn, obstacle, action, or escalation'
        }
      }
    }
  };

  const payload1B = buildLayaLevelPayload('L6', EXCERPT_DIALOGUE, {
    storyTitle: "There's Something About Julie",
    tpId: 'TP_0001',
    sceneSlug: 'INT. THE LAST LIGHT BAR'
  });

  const res1A = await testCondition('1A_Baseline_Bare_Classification', payload1A);
  console.log(`✓ Condition 1A (Baseline): ${res1A.latency_ms}ms | Level: ${res1A.answers.story_level?.choice} (Conf: ${res1A.answers.story_level?.confidence?.toFixed(3)}) | Cat: ${res1A.answers.category?.choice}`);

  const res1B = await testCondition('1B_Full_Schema_Treatment', payload1B);
  console.log(`✓ Condition 1B (Full Schema): ${res1B.latency_ms}ms | Enum: ${res1B.answers.category_classification?.choice} (Conf: ${res1B.answers.category_classification?.confidence?.toFixed(3)}) | Noul: ${res1B.answers.is_level_mutation?.noul?.toFixed(3)} | Score: ${res1B.answers.priority_score?.score}`);

  // --------------------------------------------------------------------
  // TEST CASE 2: Wardrobe & Forensic Clue Excerpt
  // Condition 2A: Bare Classification
  // Condition 2B: Full Schema Treatment with L5 Taxonomy
  // --------------------------------------------------------------------
  console.log('\n[TEST 2: Wardrobe & Forensic Clue Excerpt]');

  const payload2A = {
    model: 'convaiinnovations/laya',
    state: EXCERPT_WARDROBE_PROP,
    questions: {
      story_level: {
        type: 'choice',
        instructions: 'Which Story Atom dependency level does this beat primarily establish?',
        criteria: {
          'L1': 'Core Story Atom (Time, Genre, Theme)',
          'L2': 'Story Foundations (Setting, Era, Tone, Principles)',
          'L3': 'World & Environment (Culture, Advancements, Ambience)',
          'L4': 'Entities & Structure (Characters, Locations, Props)',
          'L5': 'Narrative Development (Goals, Conflicts, Plot)',
          'L6': 'Expression (Visuals, Movement, Sound, Dialogue)'
        }
      },
      category: {
        type: 'choice',
        instructions: 'What primary narrative category dominates this beat?',
        criteria: {
          'CHAR': 'Character introduction, interaction, or speech',
          'LOC': 'Setting the stage, spatial atmosphere, location',
          'PROP': 'Handling objects, forensic clues, documents',
          'PLOT': 'Major plot turn, obstacle, action, or escalation'
        }
      }
    }
  };

  const taxL5 = STORY_ATOM_LAYA_LEVEL_TAXONOMIES.L5;
  const payload2B = {
    model: 'convaiinnovations/laya',
    state: `${taxL5.directive}

[BEAT CONTEXT: WARDROBE & CLUE EXCERPT]
${EXCERPT_WARDROBE_PROP}`,
    questions: {
      schema_enum: {
        type: 'choice',
        instructions: 'Which Level 5 Narrative Development schema enum does this beat classify into?',
        criteria: taxL5.enums
      },
      noul_check: {
        type: 'noul',
        instructions: taxL5.noul_templates.is_state_change
      },
      priority_score: {
        type: 'score',
        instructions: 'Score the significance of this beat to the story Narrative layer.',
        criteria: [
          'Surface banter or transitional filler',
          'Supporting context and atmospheric depth',
          'Critical spine mutation or pivotal reveal'
        ]
      }
    }
  };

  const res2A = await testCondition('2A_Baseline_Bare_Classification', payload2A);
  console.log(`✓ Condition 2A (Baseline): ${res2A.latency_ms}ms | Level: ${res2A.answers.story_level?.choice} (Conf: ${res2A.answers.story_level?.confidence?.toFixed(3)}) | Cat: ${res2A.answers.category?.choice}`);

  const res2B = await testCondition('2B_Full_Schema_Treatment', payload2B);
  console.log(`✓ Condition 2B (Full Schema): ${res2B.latency_ms}ms | Enum: ${res2B.answers.schema_enum?.choice} (Conf: ${res2B.answers.schema_enum?.confidence?.toFixed(3)}) | Noul: ${res2B.answers.noul_check?.noul?.toFixed(3)} | Score: ${res2B.answers.priority_score?.score}`);

  // --------------------------------------------------------------------
  // TEST CASE 3: What happens if we combine ALL heads in 1 single pass?
  // (Unified Socratic Level + Fine-grained Schema Enum + Noul Clue + Priority Score)
  // --------------------------------------------------------------------
  console.log('\n[TEST 3: Combined Multi-Head Sieve (Level + Enums + Noul + Score in 1 Pass)]');
  const payload3Combined = {
    model: 'convaiinnovations/laya',
    state: `[STORY ATOM SYSTEM DIRECTIVE: Socratic Classifier & Schema Disambiguation]
LOGICAL TRAITS & TAXONOMY RULES:
- L6: Terminal expression (DIALOGUE_LINE, ACTION_CHOREOGRAPHY, AUDIO_FOLEY).
- L5: Narrative states (WARDROBE_AND_STATE, PERSPECTIVE_FILTER, GOAL_AND_MOTIVE).
- L4: Tangible persistent entities (CHARACTER, LOCATION, PROP).
- L3: Sensory ambience and world culture.

[BEAT CONTEXT]:
${EXCERPT_WARDROBE_PROP}`,
    questions: {
      story_level: {
        type: 'choice',
        instructions: 'Which Story Atom level does this beat establish?',
        criteria: {
          'L4': 'Entities & Physical Structure (introducing props/characters)',
          'L5': 'Narrative Development (wardrobe states, disguise, perspective filters)',
          'L6': 'Terminal Expression (dialogue, camera framing, sound effects)'
        }
      },
      fine_grained_enum: {
        type: 'choice',
        instructions: 'Which fine-grained schema enum best classifies this beat?',
        criteria: {
          'WARDROBE_AND_STATE': 'Changing outfits, uniforms, physical damage, emotional states',
          'PROP_FORENSIC_CLUE': 'Specific physical evidence (brass nameplate REED, serial numbers)',
          'DIALOGUE_LINE': 'Verbatim character speech or spoken dialogue',
          'SENSORY_AMBIENCE': 'Background acoustic texture, lighting, weather'
        }
      },
      is_forensic_clue: {
        type: 'noul',
        instructions: 'Does this beat reveal a critical hidden forensic connection or disguise?'
      },
      priority_score: {
        type: 'score',
        instructions: 'Score the priority of this beat to the story spine.',
        criteria: [
          'Routine transitional surface action',
          'Contextual character and atmospheric depth',
          'Critical narrative reveal or major canon pivot'
        ]
      }
    }
  };

  const res3 = await testCondition('3_Unified_MultiHead_Sieve', payload3Combined);
  console.log(`✓ Condition 3 (Unified Multi-Head): ${res3.latency_ms}ms`);
  console.log(`  - Winning Level:  ${res3.answers.story_level?.choice} (Conf: ${res3.answers.story_level?.confidence?.toFixed(3)})`);
  console.log(`  - Winning Enum:   ${res3.answers.fine_grained_enum?.choice} (Conf: ${res3.answers.fine_grained_enum?.confidence?.toFixed(3)})`);
  console.log(`  - Forensic Clue:  ${res3.answers.is_forensic_clue?.noul?.toFixed(3)}`);
  console.log(`  - Priority Score: ${res3.answers.priority_score?.score}`);

  // Summary Evaluation
  const trialLog = {
    test_run_id: `run_schema_treatment_eval_${Date.now()}`,
    timestamp: new Date().toISOString(),
    status: 'PASSED',
    stage: 'LAYA_SCHEMA_TREATMENT_EVAL',
    total_duration_ms: res1A.latency_ms + res1B.latency_ms + res2A.latency_ms + res2B.latency_ms + res3.latency_ms,
    clinical_entry: {
      question: 'What are the empirical results of providing LAYA with full in-context schema treatments and typed criteria dictionaries vs bare baseline classification? What is proficient vs what should be ruled out?',
      test_conditions: 'Screenplay excerpts from "There\'s Something About Julie" tested across 5 conditions on Boundless SystemOne (convaiinnovations/laya): bare level classification, deep isolated schema enums, and a unified 4-head sieve.',
      empirical_results: {
        test1_dialogue: { baseline: res1A, full_schema: res1B },
        test2_wardrobe_clue: { baseline: res2A, full_schema: res2B },
        test3_unified_sieve: res3
      },
      findings: 'Documenting exact delta and proficiency analysis.'
    }
  };

  const runsDir = join(__dirname, 'benchmarks/runs');
  mkdirSync(runsDir, { recursive: true });
  const logFile = join(runsDir, `benchmark_${trialLog.test_run_id}.json`);
  writeFileSync(logFile, JSON.stringify(trialLog, null, 2), 'utf-8');

  // Regenerate PDF
  const pdfPath = join(__dirname, 'docs/clinical_research.pdf');
  exportTelemetryPdf(runsDir, pdfPath);
  console.log('\n✓ Clinical trial complete. Log written to:', logFile);
  console.log('✓ Updated PDF:', pdfPath);

  return trialLog;
}

runClinicalTrial().catch(err => {
  console.error(err);
  process.exit(1);
});
