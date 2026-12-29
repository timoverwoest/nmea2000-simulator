// ESLint as in the Home Assistant frontend: @eslint/js recommended plus the extra core rules
// of its eslint.config.mjs, kept in tests/eslint-ha.json. The web interface is plain
// JavaScript without a build step, so the TypeScript and Lit plugins do not apply.
import { readFileSync } from "node:fs";
import js from "@eslint/js";

const ha = JSON.parse(
  readFileSync(new URL("./tests/eslint-ha.json", import.meta.url), "utf8")
);

export default [
  { ignores: ["lokaal/**", "node_modules/**"] },
  js.configs.recommended,
  {
    files: ["nmea2000_simulator/n2ksim/web/static/js/*.js"],
    languageOptions: {
      ecmaVersion: 2022,
      sourceType: "module",
      globals: ha.globals.browser,
    },
    rules: ha.rules,
  },
];
