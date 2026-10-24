// Studio money: the dev wallet, prefs, the job cost log, model answers, explore and image records.
//   createMoney({ backend, dir, rest }) -> { wallet, prefs, costs, answers, explore, images }
// backend 'file' keeps everything under dir (FILE_DIR); backend 'supabase' keeps it in the studio_* tables (db/money.mjs).
//   costs.record(entry), answers.record(entry): append (file) or insert (supabase).
import { appendFile, mkdir } from 'node:fs/promises';
import path from 'node:path';
import { createFileWallet } from './wallet.mjs';
import { createPrefs } from './higgsfield.mjs';
import { createFileExploreStore } from './explore-images.mjs';
import { createFileImageStore } from './images.mjs';
import {
  createSupabaseAnswerLog, createSupabaseCostLog, createSupabaseExploreStore, createSupabaseImageStore,
  createSupabasePrefs, createSupabaseWallet,
} from './db/money.mjs';

/** The job cost log: one JSON line per entry, stamped with the time when the entry has none. */
export function createFileCostLog(file) {
  return {
    async record(entry) {
      await mkdir(path.dirname(file), { recursive: true });
      await appendFile(file, JSON.stringify({ at: new Date().toISOString(), ...entry }) + '\n');
    },
  };
}

/** Raw model answers: one JSON line per answer, exactly as given. */
export function createFileAnswerLog(file) {
  return {
    async record(entry) {
      await mkdir(path.dirname(file), { recursive: true });
      await appendFile(file, JSON.stringify(entry) + '\n');
    },
  };
}

export function createMoney({ backend = 'file', dir, rest = null }) {
  if (backend === 'supabase') {
    if (!rest) throw new Error('supabase_not_configured');
    return {
      wallet: createSupabaseWallet({ rest }),
      prefs: createSupabasePrefs({ rest }),
      costs: createSupabaseCostLog({ rest }),
      answers: createSupabaseAnswerLog({ rest }),
      explore: createSupabaseExploreStore({ rest }),
      images: createSupabaseImageStore({ rest }),
    };
  }
  return {
    wallet: createFileWallet(dir),
    prefs: createPrefs(dir),
    costs: createFileCostLog(path.join(dir, 'studio-costs.jsonl')),
    answers: createFileAnswerLog(path.join(dir, 'answers.jsonl')),
    // Explore keeps its own default folder on the file backend (as before this change).
    explore: createFileExploreStore(),
    images: createFileImageStore(dir),
  };
}
