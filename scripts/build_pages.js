"use strict";
const fs = require("node:fs");
const path = require("node:path");
const { parseSeriesCsv } = require("../src/csv");
const { buildSeries } = require("../src/series");

const ROOT = path.resolve(__dirname, "..");
const DATA = path.join(ROOT, "data", "nab");
const OUTPUT = path.join(ROOT, "_site");
const REPORT = JSON.parse(fs.readFileSync(path.join(ROOT, "results", "nab-v1.1-report.json"), "utf8"));
const LABELS = JSON.parse(fs.readFileSync(path.join(DATA, "combined_windows.json"), "utf8"));

function writeJson(file, value) {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, JSON.stringify(value));
}

function loadSeries(entry) {
  const records = parseSeriesCsv(fs.readFileSync(path.join(DATA, entry.file), "utf8"));
  return buildSeries(entry, records, LABELS[entry.file] || [], REPORT);
}

function run() {
  fs.rmSync(OUTPUT, { recursive: true, force: true });
  fs.cpSync(path.join(ROOT, "web"), OUTPUT, { recursive: true });
  const dataDir = path.join(OUTPUT, "data");
  const publicReport = {
    dataset: {
      name: REPORT.dataset.name,
      version: REPORT.dataset.version,
      seriesCount: REPORT.dataset.seriesCount,
      observations: REPORT.dataset.observations,
      scorableWindows: REPORT.dataset.scorableWindows,
    },
    methodology: REPORT.methodology,
    development: REPORT.development,
    test: REPORT.test,
    testCategories: REPORT.testCategories,
    detectors: REPORT.detectors,
    series: REPORT.series.map(({ file, category, split, rows, scorableWindows }) => ({ file, category, split, rows, scorableWindows })),
  };
  writeJson(path.join(dataDir, "report.json"), publicReport);
  const testSeries = REPORT.series.filter(item => item.split === "test");
  for (const entry of testSeries) {
    writeJson(path.join(dataDir, "series", `${entry.file}.json`), loadSeries(entry));
  }
  console.log(`Built ${path.relative(ROOT, OUTPUT)} with the dashboard, report, and ${testSeries.length} held-out series.`);
}

try { run(); }
catch (error) { console.error(error.stack || error); process.exitCode = 1; }

