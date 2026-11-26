/**
 * Emit JSON Schema 2020-12 from the Zod or TypeBox definitions of the shapes.
 *
 * Usage: node src/emit.ts zod|typebox [OUTPUT-DIRECTORY]
 *
 * Writes `<shape>.json` for every expressible shape and `inexpressible.json` for the
 * rest, in the canonical JSON form of the repository. The default output directory is
 * `../corpus/<library>` relative to this project.
 */
import { mkdirSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { z } from "zod";
import { isInexpressible } from "./inexpressible.ts";
import { SHAPES as TYPEBOX_SHAPES } from "./typebox-shapes.ts";
import { SHAPES as ZOD_SHAPES } from "./zod-shapes.ts";

type Json = null | boolean | number | string | Json[] | { [key: string]: Json };

const HERE = dirname(fileURLToPath(import.meta.url));

function canonical(value: Json): string {
  return `${JSON.stringify(value, null, 2)}\n`;
}

/** A JSON value of the data a schema object holds: symbols and functions are dropped. */
function toJson(value: unknown): Json {
  return JSON.parse(JSON.stringify(value)) as Json;
}

function emitZod(schema: z.ZodType): Json {
  return toJson(z.toJSONSchema(schema, { target: "draft-2020-12", io: "input" }));
}

function main(argv: string[]): number {
  const library = argv[0];
  if (library !== "zod" && library !== "typebox") {
    process.stderr.write("usage: node src/emit.ts zod|typebox [OUTPUT-DIRECTORY]\n");
    return 2;
  }
  const out = argv[1] ?? resolve(HERE, "..", "..", "corpus", library);
  mkdirSync(out, { recursive: true });
  const shapes: Record<string, unknown> = library === "zod" ? ZOD_SHAPES : TYPEBOX_SHAPES;
  const inexpressible: { [shape: string]: Json } = {};
  for (const [name, shape] of Object.entries(shapes)) {
    if (isInexpressible(shape)) {
      inexpressible[name] = shape.inexpressible;
      continue;
    }
    const schema = library === "zod" ? emitZod(shape as z.ZodType) : toJson(shape);
    writeFileSync(join(out, `${name}.json`), canonical(schema));
  }
  writeFileSync(join(out, "inexpressible.json"), canonical(inexpressible));
  return 0;
}

process.exitCode = main(process.argv.slice(2));
