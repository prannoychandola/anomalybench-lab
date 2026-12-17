"use strict";
const fs = require("node:fs");

function compare(expected, actual, location = []) {
  const name = location.join(".") || "<root>";
  const field = location.at(-1);
  if ((location.length === 1 && field === "generatedAt") ||
      (location.at(-2) === "runtime" && ["milliseconds", "observationsPerSecond"].includes(field)) ||
      (location[0] === "series" && location[2] === "detectors" && field === "runtimeMs")) return;
  if (typeof expected === "number" && typeof actual === "number") {
    // Counts and discrete values must agree; allow tiny floating-point drift.
    if (Number.isInteger(expected) && Number.isInteger(actual) ? expected !== actual :
        !Number.isFinite(actual) || Math.abs(expected - actual) > 1e-9 * Math.max(1, Math.abs(expected))) {
      throw new Error(`Benchmark value changed at ${name}: ${expected} -> ${actual}`);
    }
    return;
  }
  if (expected === actual) return;
  if (!expected || !actual || typeof expected !== "object" || typeof actual !== "object" ||
      Array.isArray(expected) !== Array.isArray(actual)) {
    throw new Error(`Benchmark value changed at ${name}`);
  }
  const keys = Object.keys(expected).sort(), observed = Object.keys(actual).sort();
  if (JSON.stringify(keys) !== JSON.stringify(observed)) throw new Error(`Benchmark fields changed at ${name}`);
  for (const key of keys) compare(expected[key], actual[key], [...location, key]);
}

if (require.main === module) {
  const [expected, actual] = process.argv.slice(2);
  if (!expected || !actual) throw new Error("Usage: node scripts/verify_report.js EXPECTED.json ACTUAL.json");
  compare(JSON.parse(fs.readFileSync(expected,"utf8")), JSON.parse(fs.readFileSync(actual,"utf8")));
  console.log("Benchmark report matches committed results (excluding generation time and runtime measurements).");
}
module.exports = {compare};
