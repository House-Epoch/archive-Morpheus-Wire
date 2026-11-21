import { z } from "zod";
import { OpaqueId } from "./ids.js";

export const CheckOutcomeSchema = z.enum([
  "pass",
  "fail",
  "not_tested",
  "inconclusive",
]);

export const ValidationCheckSchema = z
  .object({
    check_id: z.string().min(1),
    method: z.string().min(1),
    method_version: z.string().min(1),
    outcome: CheckOutcomeSchema,
    evidence: z.string(),
    mandatory: z.boolean(),
  })
  .strict();

export const ValidationReportSchema = z
  .object({
    id: OpaqueId,
    checks: z.array(ValidationCheckSchema).min(1),
  })
  .strict();

export type ValidationReport = z.infer<typeof ValidationReportSchema>;

export function reportIsPublishable(report: ValidationReport): boolean {
  return report.checks.every((check) => {
    if (!check.mandatory) return true;
    return check.outcome === "pass";
  });
}
