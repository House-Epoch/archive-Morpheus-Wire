import { z } from "zod";
import { RecordRefSchema, ScopeSchema, type RecordRef } from "./scope.js";

export const DependencyKindSchema = z.enum([
  "derived_from",
  "uses_representation",
  "depicts_instance",
  "refers_to_dialogue",
  "captured_from",
  "placed_on",
  "conditioned_on_predecessor",
  "imported_from",
]);

export type DependencyKind = z.infer<typeof DependencyKindSchema>;

export const DependencyEdgeSchema = z
  .object({
    kind: DependencyKindSchema,
    from: RecordRefSchema,
    to: RecordRefSchema,
    scope: ScopeSchema,
  })
  .strict()
  .superRefine((edge, ctx) => {
    if (
      edge.from.id === edge.to.id &&
      edge.from.revision_id === edge.to.revision_id &&
      edge.from.record_type === edge.to.record_type
    ) {
      ctx.addIssue({
        code: z.ZodIssueCode.custom,
        message: "dependency edge cannot be a self-loop",
      });
    }
  });

export type DependencyEdge = z.infer<typeof DependencyEdgeSchema>;

const DERIVATION_KINDS: ReadonlySet<DependencyKind> = new Set([
  "derived_from",
  "conditioned_on_predecessor",
  "imported_from",
]);

export function findDerivationCycle(
  edges: readonly DependencyEdge[],
): string[] | undefined {
  const graph = new Map<string, string[]>();
  const key = (ref: RecordRef) =>
    `${ref.record_type}:${ref.id}@${ref.revision_id}`;
  for (const edge of edges) {
    if (!DERIVATION_KINDS.has(edge.kind)) continue;
    const a = key(edge.from);
    const b = key(edge.to);
    const list = graph.get(a) ?? [];
    list.push(b);
    graph.set(a, list);
  }
  const visiting = new Set<string>();
  const visited = new Set<string>();
  const stack: string[] = [];

  const visit = (node: string): string[] | undefined => {
    if (visiting.has(node)) {
      const i = stack.indexOf(node);
      return stack.slice(i).concat(node);
    }
    if (visited.has(node)) return undefined;
    visiting.add(node);
    stack.push(node);
    for (const next of graph.get(node) ?? []) {
      const cycle = visit(next);
      if (cycle) return cycle;
    }
    stack.pop();
    visiting.delete(node);
    visited.add(node);
    return undefined;
  };

  for (const node of graph.keys()) {
    const cycle = visit(node);
    if (cycle) return cycle;
  }
  return undefined;
}

export const ChangeSetSchema = z
  .object({
    id: z.string().min(1),
    proposed_edit: z.string().min(1),
    changed_properties: z.array(z.string()),
    preserved_properties: z.array(z.string()),
    affected_current_uses: z.array(RecordRefSchema),
    target_revisions: z.array(RecordRefSchema),
    estimate_millicredits: z.number().int().nonnegative(),
    exclusions: z.array(z.string()),
    replacement_map: z.array(
      z
        .object({
          from: RecordRefSchema,
          to: RecordRefSchema,
        })
        .strict(),
    ),
  })
  .strict();
