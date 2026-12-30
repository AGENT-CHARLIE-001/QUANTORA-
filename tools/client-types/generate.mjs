// Generates the frontend's API types and schemas from contracts/openapi.json.
//
// schema.ts    TypeScript types from openapi-typescript. A property with a default stays optional.
// schemas.json The contract's components.schemas object, unchanged, keyed by schema name.
//              $ref values stay as "#/components/schemas/X", so X is the key to look up in this file.
import { existsSync, mkdirSync, readFileSync, readdirSync, renameSync, rmSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import openapiTS, { astToString } from "openapi-typescript";

const INPUT = "contracts/openapi.json";
const OUTPUT_DIR = "frontend/src/api/generated";
const HEADER = `// Generated from ${INPUT}. Do not edit.
// Regenerate from the repository root: npm --prefix tools/client-types run generate

`;

/** Returns every output as [repository path, exact LF content]. */
async function render(root) {
  const contract = JSON.parse(readFileSync(join(root, INPUT), "utf8"));
  const schemas = contract.components?.schemas;
  if (!schemas) throw new Error(`${INPUT} has no components.schemas`);
  const json = `${JSON.stringify(schemas, null, 2)}\n`;
  // defaultNonNullable: false is the CLI's --default-non-nullable=false.
  const types = astToString(await openapiTS(contract, { defaultNonNullable: false }));
  return [
    [`${OUTPUT_DIR}/schema.ts`, (HEADER + types).replace(/\r\n?/g, "\n")],
    [`${OUTPUT_DIR}/schemas.json`, json],
  ];
}

function readIfPresent(path) {
  try {
    return readFileSync(path);
  } catch (error) {
    if (error.code === "ENOENT") return undefined;
    throw error;
  }
}

/** Writes both outputs, or restores what was there if either write fails. */
export async function generate(root) {
  const files = (await render(root)).map(([path, content]) => {
    const target = join(root, path);
    return { path, content, target, temporary: `${target}.tmp`, previous: readIfPresent(target) };
  });
  const replaced = [];
  try {
    for (const { target, temporary, content } of files) {
      mkdirSync(dirname(target), { recursive: true });
      writeFileSync(temporary, content);
    }
    for (const file of files) {
      renameSync(file.temporary, file.target);
      replaced.push(file);
    }
  } catch (error) {
    for (const { target, previous } of replaced) {
      if (previous) writeFileSync(target, previous);
      else rmSync(target);
    }
    throw error;
  } finally {
    for (const { temporary } of files) rmSync(temporary, { force: true });
  }
  return files.map(({ path }) => path);
}

/** Returns one message per missing, changed or extra output. Never writes. */
export async function check(root) {
  const files = await render(root);
  const problems = files.flatMap(([path, content]) => {
    const actual = readIfPresent(join(root, path));
    if (!actual) return [`${path} is missing`];
    // Git may check the whole file out with CRLF. Any other difference is drift.
    const accepted = [content, content.replaceAll("\n", "\r\n")];
    return accepted.some((text) => actual.equals(Buffer.from(text))) ? [] : [`${path} is out of date`];
  });
  const expected = files.map(([path]) => path);
  const folder = join(root, OUTPUT_DIR);
  const present = existsSync(folder) ? readdirSync(folder).sort() : [];
  const extra = present.map((name) => `${OUTPUT_DIR}/${name}`).filter((path) => !expected.includes(path));
  return [...problems, ...extra.map((path) => `${path} is not generated. Remove it`)];
}

if (import.meta.main) {
  const root = join(import.meta.dirname, "../..");
  if (process.argv.includes("--check")) {
    const problems = await check(root);
    for (const problem of problems) console.error(problem);
    if (problems.length > 0) {
      console.error("Run from the repository root: npm --prefix tools/client-types run generate");
      process.exitCode = 1;
    } else {
      console.log(`Generated client files match ${INPUT}`);
    }
  } else {
    for (const path of await generate(root)) console.log(`Wrote ${path}`);
  }
}
