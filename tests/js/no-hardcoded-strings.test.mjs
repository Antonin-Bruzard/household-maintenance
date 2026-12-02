// Guard against hardcoded UI strings: every label must go through the I18N
// dictionaries (fr/en) at the top of each frontend file, so the panel and the
// card stay bilingual. This test strips the I18N and STYLE blocks and fails on
// any remaining string literal that looks like human interface text.
import { test } from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const FRONTEND = path.resolve(here, "..", "..", "custom_components", "household_maintenance", "frontend");
const FILES = [path.join(FRONTEND, "panel.js"), path.join(FRONTEND, "household-maintenance-card.js")];

function stripBlock(source, marker) {
  const start = source.indexOf(marker);
  if (start === -1) return source;
  const close = source.indexOf("\n};\n", start);
  if (close === -1) return source;
  return source.slice(0, start) + source.slice(close + 4);
}

// Remove the I18N dictionaries and the CSS STYLE block; also drop line comments
// and block comments so we only inspect code.
function scrub(source) {
  let out = stripBlock(source, "const I18N = {");
  out = stripBlock(out, "const STYLE = `");
  out = out.replace(/\/\/[^\n]*/g, "").replace(/\/\*[\s\S]*?\*\//g, "");
  return out;
}

function looksLikeUiText(value) {
  if (/[éèêëàâäùûüôöîïçœ]/i.test(value)) return true;
  const words = value.split(/\s+/).filter(Boolean);
  if (words.length < 2) return false;
  return words.every((word) => /^[a-z]+$/i.test(word) || /^[a-z]+\d*$/.test(word));
}

test("no hardcoded interface string outside the I18N dictionaries", () => {
  for (const file of FILES) {
    const source = scrub(fs.readFileSync(file, "utf8"));
    // String literals used as a label-ish prop: text:, placeholder:, aria-label:,
    // title:, or a bare textContent assignment.
    const pattern = /\b(?:text|placeholder|label|title|textContent)\s*[:=]\s*(['"])(.*?)\1/g;
    const offenders = [];
    let match;
    while ((match = pattern.exec(source)) !== null) {
      const value = match[2];
      if (looksLikeUiText(value)) offenders.push(value);
    }
    assert.deepEqual(offenders, [], `${path.basename(file)} hardcodes interface text: ${offenders.join(", ")}`);
  }
});
