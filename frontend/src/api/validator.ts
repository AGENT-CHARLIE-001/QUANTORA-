import type { Issue } from './errors'

/**
 * Checks data against the generated component schemas. It covers only the JSON Schema keywords the
 * contract uses and refuses to start on any other. Rules that relate several fields are not in the
 * schema and stay with the backend.
 */
type Schema = {
  $ref?: string
  type?: string
  const?: unknown
  enum?: unknown[]
  pattern?: string
  format?: string
  minLength?: number
  maxLength?: number
  minimum?: number
  maximum?: number
  exclusiveMinimum?: number
  required?: string[]
  properties?: Record<string, Schema>
  additionalProperties?: boolean
  minProperties?: number
  items?: Schema
  minItems?: number
  maxItems?: number
  uniqueItems?: boolean
  anyOf?: Schema[]
  oneOf?: Schema[]
  discriminator?: { propertyName: string; mapping: Record<string, string> }
}

const TYPES: Record<string, (value: unknown) => boolean> = {
  string: (value) => typeof value === 'string',
  boolean: (value) => typeof value === 'boolean',
  null: (value) => value === null,
  // Larger integers have already lost precision in JSON.parse.
  integer: (value) => Number.isSafeInteger(value),
  array: Array.isArray,
  object: isObject,
}
const COUNTS = [
  'minLength', 'maxLength', 'minimum', 'maximum', 'exclusiveMinimum', 'minProperties', 'minItems', 'maxItems',
]
const ANNOTATIONS = ['title', 'description', 'default', 'examples', 'writeOnly', 'readOnly', 'deprecated']
const REF = '#/components/schemas/'
const MAX_DEPTH = 64

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

/** Half of a character. It has no UTF-8 form, so encoding would silently replace it. */
export const LONE_SURROGATE = /\p{Surrogate}/u

const isScalar = (value: unknown) => value === null || ['string', 'number', 'boolean'].includes(typeof value)

function isRealDate(text: string) {
  const day = text.slice(0, 10)
  const date = new Date(`${day}T00:00:00Z`)
  // Some engines move 30 February into March, so compare the result. The backend has no year 0.
  return day >= '0001' && !Number.isNaN(date.getTime()) && date.toISOString().startsWith(day)
}

export function createValidator(schemas: Record<string, unknown>) {
  const patterns = new Map<string, RegExp>()

  function resolve(ref: unknown): Schema {
    const name = typeof ref === 'string' && ref.startsWith(REF) ? ref.slice(REF.length) : ''
    if (!Object.hasOwn(schemas, name)) throw new Error(`Unknown schema reference ${String(ref)}`)
    return schemas[name] as Schema
  }

  /** Accepts a keyword only in the form that `find` implements. */
  function isSupported(schema: Schema, keyword: string, value: unknown): boolean {
    if (COUNTS.includes(keyword)) return Number.isSafeInteger(value)
    if (ANNOTATIONS.includes(keyword)) return true
    switch (keyword) {
      case '$ref':
        return Boolean(resolve(value))
      case 'type':
        return typeof value === 'string' && Object.hasOwn(TYPES, value)
      case 'const':
        return isScalar(value)
      case 'enum':
        return Array.isArray(value) && value.every(isScalar)
      case 'pattern':
        patterns.set(value as string, new RegExp(value as string, 'u'))
        return typeof value === 'string'
      case 'format':
        // The pattern beside a date checks its shape. The format adds the calendar.
        return value === 'password' || ((value === 'date' || value === 'date-time') && Boolean(schema.pattern))
      case 'required':
        return Array.isArray(value) && value.every((key) => Object.hasOwn(schema.properties ?? {}, key))
      case 'additionalProperties':
        return value === false && schema.type === 'object'
      case 'uniqueItems':
        return typeof value === 'boolean' && schema.items?.type === 'string'
      case 'properties':
        return isObject(value) && Object.values(value).every(check)
      case 'items':
        return check(value)
      case 'anyOf':
        return Array.isArray(value) && value.every(check)
      case 'oneOf': {
        // Each branch must be reachable by its tag, or choosing by tag would not equal oneOf.
        const mapped = new Set(Object.values(schema.discriminator?.mapping ?? {}))
        return (
          Array.isArray(value) &&
          value.length === mapped.size &&
          value.every((branch: Schema) => mapped.has(branch.$ref ?? '') && check(branch))
        )
      }
      case 'discriminator': {
        const { propertyName, mapping } = value as NonNullable<Schema['discriminator']>
        return (
          Array.isArray(schema.oneOf) &&
          Object.entries(mapping).every(([tag, ref]) => {
            const branch = resolve(ref)
            const property = branch.properties?.[propertyName]
            const tags = property?.enum ?? [property?.const]
            return tags.includes(tag) && branch.required?.includes(propertyName)
          })
        )
      }
      default:
        return false
    }
  }

  function check(schema: unknown): boolean {
    if (!isObject(schema)) throw new Error('Unsupported schema form')
    for (const [keyword, value] of Object.entries(schema)) {
      if (!isSupported(schema, keyword, value)) throw new Error(`Unsupported schema keyword ${keyword}`)
    }
    return true
  }

  Object.values(schemas).forEach(check)

  function find(schema: Schema, value: unknown, path: string, depth: number): Issue | null {
    const fail = (rule: string) => ({ path: path || 'body', rule })
    if (depth > MAX_DEPTH) return fail('depth')
    if (schema.type && !TYPES[schema.type]!(value)) return fail('type')
    if ('const' in schema && value !== schema.const) return fail('const')
    if (schema.enum && !schema.enum.includes(value)) return fail('enum')

    if (typeof value === 'string') {
      if (LONE_SURROGATE.test(value)) return fail('surrogate')
      const { minLength, maxLength, pattern, format } = schema
      if (minLength !== undefined || maxLength !== undefined) {
        const length = [...value].length // Code points, as in JSON Schema and Python.
        if (length < (minLength ?? 0)) return fail('minLength')
        if (length > (maxLength ?? Infinity)) return fail('maxLength')
      }
      if (pattern && !patterns.get(pattern)!.test(value)) return fail('pattern')
      if (format?.startsWith('date') && !isRealDate(value)) return fail('format')
    }

    if (typeof value === 'number') {
      if (value < (schema.minimum ?? -Infinity)) return fail('minimum')
      if (value > (schema.maximum ?? Infinity)) return fail('maximum')
      if (value <= (schema.exclusiveMinimum ?? -Infinity)) return fail('exclusiveMinimum')
    }

    if (Array.isArray(value)) {
      if (value.length < (schema.minItems ?? 0)) return fail('minItems')
      if (value.length > (schema.maxItems ?? Infinity)) return fail('maxItems')
      if (schema.uniqueItems && new Set(value).size !== value.length) return fail('uniqueItems')
      if (schema.items) {
        for (const [index, item] of value.entries()) {
          const issue = find(schema.items, item, `${path}[${index}]`, depth + 1)
          if (issue) return issue
        }
      }
    }

    if (isObject(value)) {
      const properties = schema.properties ?? {}
      for (const key of schema.required ?? []) {
        if (!Object.hasOwn(value, key)) return { path: path ? `${path}.${key}` : key, rule: 'required' }
      }
      const keys = Object.keys(value)
      if (keys.length < (schema.minProperties ?? 0)) return fail('minProperties')
      for (const key of keys) {
        if (Object.hasOwn(properties, key)) {
          const issue = find(properties[key]!, value[key], path ? `${path}.${key}` : key, depth + 1)
          if (issue) return issue
        } else if (schema.additionalProperties === false) {
          return fail('additionalProperties') // The unknown key itself could carry anything.
        }
      }
    }

    if (schema.$ref) {
      const issue = find(resolve(schema.$ref), value, path, depth + 1)
      if (issue) return issue
    }
    if (schema.anyOf && !schema.anyOf.some((branch) => !find(branch, value, path, depth + 1))) {
      return fail('anyOf')
    }
    if (schema.discriminator) {
      const { propertyName, mapping } = schema.discriminator
      const tag = isObject(value) && Object.hasOwn(value, propertyName) ? value[propertyName] : undefined
      if (typeof tag !== 'string' || !Object.hasOwn(mapping, tag)) return fail('discriminator')
      return find(resolve(mapping[tag]), value, path, depth + 1)
    }
    return null
  }

  /** Returns the first problem, or null when the value matches the named schema. */
  return (name: string, value: unknown) => find(resolve(REF + name), value, '', 0)
}
