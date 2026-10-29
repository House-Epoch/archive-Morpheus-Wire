// One JSON line per chat-turn event on stderr (visible in the deploy stream). The fields are ids, tool names, models,
// statuses and timings only: never message text, tool arguments, answers or keys. Callers pass only those fields.
export function turnLog(event, write = line => process.stderr.write(line)) {
  write(JSON.stringify({ ts: new Date().toISOString(), ...event }) + '\n');
}
