import { describe, expect, test } from "bun:test";
import Ajv2020 from "ajv/dist/2020.js";
import examples from "./examples.json";
import request from "./request.schema.json";
import response from "./response.schema.json";

const schemas = new Ajv2020({ strict: true });

for (const [name, schema, cases] of [
  ["requests", request, examples.requests],
  ["responses", response, examples.responses],
] as const) {
  const validate = schemas.compile(schema);
  describe(name, () => {
    for (const [index, sample] of cases.entries()) {
      test(`example ${index + 1}`, () => {
        expect(validate(sample.value)).toBe(sample.valid);
      });
    }
  });
}
