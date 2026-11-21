/**
 * Dependency-free recursive JSON Schema 2020-12 closed-schema validator.
 * Reports exact JSON paths and distinguishes `unknown_field` from `invalid_shape`.
 */

const ISO_DATETIME_RE = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$/;
const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

function isPlainObject(v) {
  return v !== null && typeof v === 'object' && !Array.isArray(v);
}

function matchesType(value, expectedType) {
  switch (expectedType) {
    case 'null':
      return value === null;
    case 'boolean':
      return typeof value === 'boolean';
    case 'string':
      return typeof value === 'string';
    case 'number':
      return typeof value === 'number' && Number.isFinite(value);
    case 'integer':
      return typeof value === 'number' && Number.isInteger(value);
    case 'array':
      return Array.isArray(value);
    case 'object':
      return isPlainObject(value);
    default:
      return false;
  }
}

function resolveRef(ref, rootSchema) {
  if (typeof ref !== 'string' || !ref.startsWith('#/')) {
    return null;
  }
  const parts = ref.slice(2).split('/').map((s) => s.replace(/~1/g, '/').replace(/~0/g, '~'));
  let cur = rootSchema;
  for (const part of parts) {
    if (!cur || typeof cur !== 'object' || !(part in cur)) return null;
    cur = cur[part];
  }
  return cur;
}

function deepEqual(a, b) {
  if (Object.is(a, b)) return true;
  if (typeof a !== typeof b || a === null || b === null) return false;
  if (Array.isArray(a) && Array.isArray(b)) {
    return a.length === b.length && a.every((item, idx) => deepEqual(item, b[idx]));
  }
  if (isPlainObject(a) && isPlainObject(b)) {
    const ka = Object.keys(a);
    const kb = Object.keys(b);
    return ka.length === kb.length && ka.every((k) => k in b && deepEqual(a[k], b[k]));
  }
  return false;
}

function validateNode(schema, value, rootSchema, path, errors) {
  if (!schema || typeof schema !== 'object') return;

  if (schema.$ref) {
    const target = resolveRef(schema.$ref, rootSchema);
    if (!target) {
      errors.push({ code: 'invalid_schema_ref', jsonPath: path, message: `Unresolved $ref: ${schema.$ref}` });
      return;
    }
    validateNode(target, value, rootSchema, path, errors);
  }

  if (schema.allOf) {
    for (const sub of schema.allOf) {
      validateNode(sub, value, rootSchema, path, errors);
    }
  }

  if (schema.anyOf) {
    const passed = schema.anyOf.some((sub) => {
      const subErrors = [];
      validateNode(sub, value, rootSchema, path, subErrors);
      return subErrors.length === 0;
    });
    if (!passed) {
      errors.push({ code: 'invalid_shape', jsonPath: path, message: 'Value did not match anyOf branch' });
    }
  }

  if (schema.oneOf) {
    let matches = 0;
    for (const sub of schema.oneOf) {
      const subErrors = [];
      validateNode(sub, value, rootSchema, path, subErrors);
      if (subErrors.length === 0) matches += 1;
    }
    if (matches !== 1) {
      errors.push({ code: 'invalid_shape', jsonPath: path, message: `Expected exactly 1 oneOf match, got ${matches}` });
    }
  }

  if (schema.not) {
    const subErrors = [];
    validateNode(schema.not, value, rootSchema, path, subErrors);
    if (subErrors.length === 0) {
      errors.push({ code: 'invalid_shape', jsonPath: path, message: 'Value matched forbidden "not" schema' });
    }
  }

  if (schema.if) {
    const ifErrors = [];
    validateNode(schema.if, value, rootSchema, path, ifErrors);
    if (ifErrors.length === 0 && schema.then) {
      validateNode(schema.then, value, rootSchema, path, errors);
    } else if (ifErrors.length > 0 && schema.else) {
      validateNode(schema.else, value, rootSchema, path, errors);
    }
  }

  if (schema.const !== undefined && !deepEqual(value, schema.const)) {
    errors.push({ code: 'invalid_shape', jsonPath: path, message: `Expected constant ${JSON.stringify(schema.const)}` });
  }

  if (schema.enum && !schema.enum.some((entry) => deepEqual(value, entry))) {
    errors.push({
      code: 'invalid_shape',
      jsonPath: path,
      message: `Expected one of [${schema.enum.map((e) => JSON.stringify(e)).join(', ')}]`,
    });
  }

  if (schema.type !== undefined) {
    const allowed = Array.isArray(schema.type) ? schema.type : [schema.type];
    if (!allowed.some((t) => matchesType(value, t))) {
      errors.push({
        code: 'invalid_shape',
        jsonPath: path,
        message: `Expected type ${allowed.join(' | ')}, got ${value === null ? 'null' : Array.isArray(value) ? 'array' : typeof value}`,
      });
      return;
    }
  }

  if (typeof value === 'string') {
    if (schema.minLength !== undefined && value.length < schema.minLength) {
      errors.push({ code: 'invalid_shape', jsonPath: path, message: `String length ${value.length} < minLength ${schema.minLength}` });
    }
    if (schema.maxLength !== undefined && value.length > schema.maxLength) {
      errors.push({ code: 'invalid_shape', jsonPath: path, message: `String length ${value.length} > maxLength ${schema.maxLength}` });
    }
    if (schema.pattern !== undefined && !new RegExp(schema.pattern).test(value)) {
      errors.push({ code: 'invalid_shape', jsonPath: path, message: `String failed pattern ${schema.pattern}` });
    }
    if (schema.format === 'date-time' && !ISO_DATETIME_RE.test(value)) {
      errors.push({ code: 'invalid_shape', jsonPath: path, message: 'Expected ISO-8601 date-time string' });
    }
    if (schema.format === 'uuid' && !UUID_RE.test(value)) {
      errors.push({ code: 'invalid_shape', jsonPath: path, message: 'Expected UUID string' });
    }
  }

  if (typeof value === 'number') {
    if (schema.minimum !== undefined && value < schema.minimum) {
      errors.push({ code: 'invalid_shape', jsonPath: path, message: `Number ${value} < minimum ${schema.minimum}` });
    }
    if (schema.exclusiveMinimum !== undefined && value <= schema.exclusiveMinimum) {
      errors.push({ code: 'invalid_shape', jsonPath: path, message: `Number ${value} <= exclusiveMinimum ${schema.exclusiveMinimum}` });
    }
    if (schema.maximum !== undefined && value > schema.maximum) {
      errors.push({ code: 'invalid_shape', jsonPath: path, message: `Number ${value} > maximum ${schema.maximum}` });
    }
    if (schema.exclusiveMaximum !== undefined && value >= schema.exclusiveMaximum) {
      errors.push({ code: 'invalid_shape', jsonPath: path, message: `Number ${value} >= exclusiveMaximum ${schema.exclusiveMaximum}` });
    }
  }

  if (Array.isArray(value)) {
    if (schema.minItems !== undefined && value.length < schema.minItems) {
      errors.push({ code: 'invalid_shape', jsonPath: path, message: `Array length ${value.length} < minItems ${schema.minItems}` });
    }
    if (schema.maxItems !== undefined && value.length > schema.maxItems) {
      errors.push({ code: 'invalid_shape', jsonPath: path, message: `Array length ${value.length} > maxItems ${schema.maxItems}` });
    }
    if (schema.uniqueItems) {
      for (let i = 0; i < value.length; i += 1) {
        for (let j = i + 1; j < value.length; j += 1) {
          if (deepEqual(value[i], value[j])) {
            errors.push({ code: 'invalid_shape', jsonPath: `${path}[${j}]`, message: 'Duplicate array item violates uniqueItems' });
            break;
          }
        }
      }
    }
    if (Array.isArray(schema.prefixItems)) {
      for (let i = 0; i < schema.prefixItems.length; i += 1) {
        if (i < value.length) {
          validateNode(schema.prefixItems[i], value[i], rootSchema, `${path}[${i}]`, errors);
        }
      }
    }
    if (schema.items && typeof schema.items === 'object') {
      const startIdx = Array.isArray(schema.prefixItems) ? schema.prefixItems.length : 0;
      for (let i = startIdx; i < value.length; i += 1) {
        validateNode(schema.items, value[i], rootSchema, `${path}[${i}]`, errors);
      }
    } else if (schema.items === false && Array.isArray(schema.prefixItems) && value.length > schema.prefixItems.length) {
      errors.push({
        code: 'invalid_shape',
        jsonPath: path,
        message: `Tuple length ${value.length} exceeds prefixItems length ${schema.prefixItems.length}`,
      });
    }
  }

  if (isPlainObject(value)) {
    const props = schema.properties || {};
    if (Array.isArray(schema.required)) {
      for (const req of schema.required) {
        if (!(req in value)) {
          errors.push({ code: 'invalid_shape', jsonPath: `${path}.${req}`, message: `Missing required property "${req}"` });
        }
      }
    }
    for (const [key, val] of Object.entries(value)) {
      if (key in props) {
        validateNode(props[key], val, rootSchema, `${path}.${key}`, errors);
      } else if (schema.additionalProperties === false) {
        errors.push({
          code: 'unknown_field',
          jsonPath: `${path}.${key}`,
          message: `Unknown property "${key}" is rejected by closed schema`,
        });
      } else if (isPlainObject(schema.additionalProperties)) {
        validateNode(schema.additionalProperties, val, rootSchema, `${path}.${key}`, errors);
      }
    }
  }
}

/**
 * Validates `data` against a JSON Schema 2020-12 closed schema.
 * @param {Record<string, unknown>} schema
 * @param {unknown} data
 * @returns {{ valid: boolean, errors: Array<{ code: string, jsonPath: string, message: string }> }}
 */
export function validateJsonSchema(schema, data) {
  const errors = [];
  validateNode(schema, data, schema, '$', errors);
  return { valid: errors.length === 0, errors };
}
