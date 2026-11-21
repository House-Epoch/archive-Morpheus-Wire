import { mkdirSync, rmSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { CONTRACT_DEFINITIONS } from '../src/registry/namespaces.mjs';
import { buildDualSchemas, DEPENDENCY_TABLE } from '../src/registry/dual-schema.mjs';
import { ModelRegistry } from '../src/registry/model-registry.mjs';
import { generateTypeDeclarations } from '../src/types/generate-dts.mjs';

const __dirname = dirname(fileURLToPath(import.meta.url));
const repoRoot = resolve(__dirname, '..');
const generatedDir = join(repoRoot, 'generated');
const schemasDir = join(generatedDir, 'schemas');

rmSync(generatedDir, { recursive: true, force: true });
mkdirSync(schemasDir, { recursive: true });

const catalogEntries = [];

for (const def of CONTRACT_DEFINITIONS) {
  const baseFile = `${def.slug}.schema.json`;
  writeFileSync(join(schemasDir, baseFile), `${JSON.stringify(def.schema, null, 2)}\n`, 'utf8');

  const entry = {
    contractId: def.contractId,
    slug: def.slug,
    owner: def.owner,
    mutability: def.mutability,
    supportsDualSchema: def.supportsDualSchema,
    schemaFile: `generated/schemas/${baseFile}`,
  };

  if (def.supportsDualSchema) {
    const dual = buildDualSchemas(def.schema);
    const workerFile = `${def.slug}.worker-input.schema.json`;
    const storedFile = `${def.slug}.stored.schema.json`;
    writeFileSync(join(schemasDir, workerFile), `${JSON.stringify(dual.worker_input, null, 2)}\n`, 'utf8');
    writeFileSync(join(schemasDir, storedFile), `${JSON.stringify(dual.stored, null, 2)}\n`, 'utf8');
    entry.workerInputSchemaFile = `generated/schemas/${workerFile}`;
    entry.storedSchemaFile = `generated/schemas/${storedFile}`;
  }

  catalogEntries.push(entry);
}

const dts = generateTypeDeclarations(CONTRACT_DEFINITIONS, buildDualSchemas);
writeFileSync(join(generatedDir, 'types.d.ts'), dts, 'utf8');

const catalog = {
  package: '@morpheus/contracts',
  version: '1.0.0',
  goalVersion: 9,
  namespaceCount: catalogEntries.length,
  modelRegistry: ModelRegistry,
  dependencyTableKeys: Object.keys(DEPENDENCY_TABLE),
  contracts: catalogEntries,
};

const catalogJson = `${JSON.stringify(catalog, null, 2)}\n`;
writeFileSync(join(repoRoot, 'catalog.json'), catalogJson, 'utf8');
writeFileSync(join(generatedDir, 'catalog.json'), catalogJson, 'utf8');

console.log(
  `Generated ${catalogEntries.length} contracts (${catalogEntries.filter((e) => e.supportsDualSchema).length} dual worker_input/stored pairs), types.d.ts, and catalog.json`,
);
