import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

/** Every application source file, tests and generated types excluded. */
function files(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return name === "test" ? [] : files(path);
    return /\.(ts|tsx)$/.test(name) && name !== "schema.ts" ? [path] : [];
  });
}
const source = files(join(__dirname, "..")).map((path) => [path, readFileSync(path, "utf8")] as const);

describe("frontend source", () => {
  it("keeps no session or data in browser storage and writes nothing to the console", () => {
    for (const [path, text] of source) {
      // The colour theme preference is the one exception, in one file, under one key.
      const checked = path.endsWith(join("lib", "theme.ts")) ? text.replace(/window\.localStorage\.(setItem|removeItem)\(THEME_KEY(, pref)?\)/g, "") : text;
      expect(checked, path).not.toMatch(/localStorage|sessionStorage|indexedDB|document\.cookie|console\.\w/);
    }
  });
  it("public/theme.js reads only the theme preference", () => {
    const script = readFileSync(join(__dirname, "..", "..", "public", "theme.js"), "utf8");
    expect(script.match(/localStorage\.\w+\([^)]*\)/g)).toEqual(['localStorage.getItem("latelier-theme")']);
    expect(script).not.toMatch(/sessionStorage|cookie|fetch|XMLHttpRequest/);
  });
  it("sends no bearer token and calls only its own origin", () => {
    for (const [path, text] of source) {
      expect(text, path).not.toMatch(/Authorization|Bearer/);
      expect(text, path).not.toMatch(/https?:\/\/(?!www\.w3\.org)/);
    }
  });
});
