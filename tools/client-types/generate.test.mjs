import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import fs, {
  cpSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, statSync, symlinkSync, writeFileSync,
} from "node:fs";
import { syncBuiltinESMExports } from "node:module";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import { check, generate } from "./generate.mjs";

const CONTRACT = "contracts/openapi.json";
const TYPES = "frontend/src/api/generated/schema.ts";
const SCHEMAS = "frontend/src/api/generated/schemas.json";
const decimal = { type: "string", pattern: "^-?[0-9]+\\.[0-9]{2}$" };
const EXAMPLE = {
  openapi: "3.1.0",
  info: { title: "Example", version: "1" },
  paths: {},
  components: {
    schemas: {
      Money: decimal,
      Trade: {
        type: "object",
        description: "First line\r\nsecond line",
        required: ["gross", "stop"],
        properties: {
          gross: { $ref: "#/components/schemas/Money" },
          stop: { anyOf: [decimal, { type: "null" }] },
          note: { type: "string", maxLength: 500 },
          hypothetical: { type: "boolean", default: true },
        },
      },
    },
  },
};

/** A temporary repository holding the given contract, or the real one. */
function repository(t, contract) {
  const root = mkdtempSync(join(tmpdir(), "client-types-"));
  t.after(() => rmSync(root, { recursive: true }));
  mkdirSync(join(root, "contracts"));
  if (contract) writeFileSync(join(root, CONTRACT), JSON.stringify(contract));
  else cpSync(join(import.meta.dirname, "../..", CONTRACT), join(root, CONTRACT));
  const path = (name) => join(root, name);
  return {
    root,
    path,
    read: (name) => readFileSync(path(name), "utf8"),
    edit: (name, change) => writeFileSync(path(name), change(readFileSync(path(name), "utf8"))),
    snapshot: () =>
      readdirSync(root, { recursive: true })
        .sort()
        .map((name) => {
          const stat = statSync(path(name));
          return [name, stat.mtimeMs, stat.isFile() ? readFileSync(path(name), "hex") : null];
        }),
  };
}

test("the real contract generates the same LF files every time and passes the check", async (t) => {
  const [first, second] = [repository(t), repository(t)];
  await generate(first.root);
  await generate(second.root);
  await generate(second.root);
  for (const name of [TYPES, SCHEMAS]) {
    assert.equal(first.read(name), second.read(name));
    assert.ok(!first.read(name).includes("\r"));
  }
  assert.deepEqual(JSON.parse(first.read(SCHEMAS)), JSON.parse(first.read(CONTRACT)).components.schemas);
  assert.deepEqual(await check(first.root), []);
});

test("types keep decimal strings, nullability and optional defaults", async (t) => {
  const repo = repository(t, EXAMPLE);
  await generate(repo.root);
  const types = repo.read(TYPES);
  assert.match(types, /^\/\/ Generated from contracts\/openapi\.json\. Do not edit\.\n/);
  assert.ok(!types.includes("\r"));
  for (const line of [
    /\bMoney: string;/,
    /\bgross: components\["schemas"\]\["Money"\];/,
    /\bstop: string \| null;/,
    /\bnote\?: string;/,
    /\bhypothetical\?: boolean;/,
  ]) assert.match(types, line);
  assert.equal(JSON.parse(repo.read(SCHEMAS)).Trade.properties.gross.$ref, "#/components/schemas/Money");
});

test("check accepts a CRLF checkout but no other line ending change", async (t) => {
  const repo = repository(t, EXAMPLE);
  await generate(repo.root);
  for (const name of [CONTRACT, TYPES, SCHEMAS]) repo.edit(name, (text) => text.replaceAll("\n", "\r\n"));
  assert.deepEqual(await check(repo.root), []);
  repo.edit(TYPES, (text) => text.replace("\r\n", "\n"));
  assert.deepEqual(await check(repo.root), [`${TYPES} is out of date`]);
});

test("check reports a changed or missing file and a changed contract", async (t) => {
  const repo = repository(t, EXAMPLE);
  assert.deepEqual(await check(repo.root), [`${TYPES} is missing`, `${SCHEMAS} is missing`]);
  for (const name of [TYPES, SCHEMAS]) {
    await generate(repo.root);
    repo.edit(name, (text) => `${text} `);
    assert.deepEqual(await check(repo.root), [`${name} is out of date`]);
    rmSync(repo.path(name));
    assert.deepEqual(await check(repo.root), [`${name} is missing`]);
  }
  await generate(repo.root);
  repo.edit(CONTRACT, (text) => text.replace('"maxLength":500', '"maxLength":501'));
  assert.ok((await check(repo.root)).includes(`${SCHEMAS} is out of date`));
});

test("check reports an extra file", async (t) => {
  const repo = repository(t, EXAMPLE);
  await generate(repo.root);
  const extra = "frontend/src/api/generated/old.ts";
  writeFileSync(repo.path(extra), "");
  assert.deepEqual(await check(repo.root), [`${extra} is not generated. Remove it`]);
});

test("the command exits 1 on drift and 0 without", (t) => {
  const repo = repository(t, EXAMPLE);
  const tool = "tools/client-types";
  mkdirSync(repo.path(tool), { recursive: true });
  cpSync(join(import.meta.dirname, "generate.mjs"), repo.path(`${tool}/generate.mjs`));
  // A junction needs no extra rights on Windows. Other systems ignore the type.
  symlinkSync(join(import.meta.dirname, "node_modules"), repo.path(`${tool}/node_modules`), "junction");
  const run = (...options) =>
    spawnSync(process.execPath, [repo.path(`${tool}/generate.mjs`), ...options], { encoding: "utf8" });
  assert.equal(run().status, 0);
  assert.equal(run("--check").status, 0);
  repo.edit(TYPES, (text) => `${text} `);
  const drift = run("--check");
  assert.equal(drift.status, 1);
  assert.match(drift.stderr, /schema\.ts is out of date/);
});

test("check writes nothing, whether it passes or fails", async (t) => {
  const repo = repository(t, EXAMPLE);
  let before = repo.snapshot();
  assert.equal((await check(repo.root)).length, 2);
  assert.deepEqual(repo.snapshot(), before);
  await generate(repo.root);
  before = repo.snapshot();
  assert.deepEqual(await check(repo.root), []);
  assert.deepEqual(repo.snapshot(), before);
});

test("a failed generate restores both files, or leaves neither", async (t) => {
  const repo = repository(t, EXAMPLE);
  const failSecondRename = async () => {
    const { renameSync } = fs;
    let calls = 0;
    const mocked = t.mock.method(fs, "renameSync", (...args) => {
      calls += 1;
      if (calls === 2) throw new Error("disk full");
      renameSync(...args);
    });
    syncBuiltinESMExports();
    try {
      await assert.rejects(generate(repo.root), /disk full/);
    } finally {
      mocked.mock.restore();
      syncBuiltinESMExports();
    }
  };
  const folder = repo.path("frontend/src/api/generated");
  await failSecondRename();
  assert.deepEqual(readdirSync(folder), []);

  await generate(repo.root);
  const before = [repo.read(TYPES), repo.read(SCHEMAS)];
  repo.edit(CONTRACT, (text) => text.replace('"note"', '"remark"'));
  await failSecondRename();
  assert.deepEqual([repo.read(TYPES), repo.read(SCHEMAS)], before);
  assert.deepEqual(readdirSync(folder).sort(), ["schema.ts", "schemas.json"]);
});

test("a dangling $ref is an error, not an unknown type", async (t) => {
  const repo = repository(t, EXAMPLE);
  repo.edit(CONTRACT, (text) => text.replace("#/components/schemas/Money", "#/components/schemas/Gone"));
  await assert.rejects(generate(repo.root));
  await assert.rejects(check(repo.root));
});
