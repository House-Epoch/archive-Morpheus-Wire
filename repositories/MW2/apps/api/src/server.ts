import { z } from "zod";
import { buildApp } from "./app.js";
const parsed = z
  .object({
    DATABASE_URL: z.string().url(),
    SUPABASE_URL: z.string().url(),
    SUPABASE_PUBLISHABLE_KEY: z.string().min(10),
    PORT: z.coerce.number().int().min(1).max(65535).default(3000),
  })
  .safeParse(process.env);
if (!parsed.success) {
  console.error(
    "Missing or invalid configuration keys:",
    parsed.error.issues.map((i) => i.path.join(".")).join(", "),
  );
  process.exit(1);
}
const env = parsed.data;
const app = buildApp({
  databaseUrl: env.DATABASE_URL,
  supabaseUrl: env.SUPABASE_URL,
  publishableKey: env.SUPABASE_PUBLISHABLE_KEY,
  workerEnabled: !!process.env.OPENAI_API_KEY && process.env.MW2_WORKER_DISABLED !== 'true',
});
for (const signal of ["SIGINT", "SIGTERM"] as const)
  process.on(signal, () => {
    void app.close();
  });
await app.listen({ port: env.PORT, host: "0.0.0.0" });
