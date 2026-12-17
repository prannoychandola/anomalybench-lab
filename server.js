"use strict";
const http = require("node:http");
const fs = require("node:fs");
const path = require("node:path");
const {parseSeriesCsv} = require("./src/csv");
const {DETECTORS} = require("./src/detectors");
const {buildSeries} = require("./src/series");

const ROOT = __dirname;
const DATA = path.join(ROOT, "data", "nab");
const REPORT_PATH = path.join(ROOT, "results", "nab-v1.1-report.json");
const STATIC = {
  "/": ["web/index.html", "text/html; charset=utf-8"],
  "/index.html": ["web/index.html", "text/html; charset=utf-8"],
  "/app.js": ["web/app.js", "text/javascript; charset=utf-8"],
  "/style.css": ["web/style.css", "text/css; charset=utf-8"],
};

function send(res, status, type, body, headers = {}) {
  const data = Buffer.isBuffer(body) ? body : Buffer.from(body);
  res.writeHead(status, {
    "Content-Type": type,
    "Content-Length": data.length,
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'",
    "Referrer-Policy": "no-referrer",
    ...headers,
  });
  res.end(data);
}
function json(res, status, body, headers) {
  send(res, status, "application/json; charset=utf-8", JSON.stringify(body), headers);
}
function revision(file) {
  const stat = fs.statSync(file);
  return [stat.dev, stat.ino, stat.size, stat.mtimeMs, stat.ctimeMs].join(":");
}
function readReport(file) {
  const report = JSON.parse(fs.readFileSync(file, "utf8"));
  if (!report.dataset || !report.methodology || !Array.isArray(report.series) ||
      !report.development || !report.test || !report.testCategories ||
      Object.keys(DETECTORS).some(name => !Number.isFinite(report.detectors?.[name]?.threshold) ||
        report.detectors[name].threshold < 0 || report.detectors[name].threshold > 1)) {
    throw new Error("Invalid benchmark report");
  }
  return report;
}

function createServer({dataDir = DATA, reportPath = REPORT_PATH, cacheSize = 4} = {}) {
  if (!Number.isInteger(cacheSize) || cacheSize < 0 || cacheSize > 16) {
    throw new Error("cacheSize must be between 0 and 16");
  }
  const labelsPath = path.join(dataDir, "combined_windows.json");
  let currentReport = null, reportRevision = null;
  const seriesCache = new Map();

  function getReport() {
    try {
      const current = revision(reportPath);
      if (current !== reportRevision) {
        currentReport = readReport(reportPath);
        reportRevision = current;
        seriesCache.clear();
      }
      return currentReport;
    } catch {
      currentReport = null;
      reportRevision = null;
      seriesCache.clear();
      return null;
    }
  }

  const server = http.createServer((req, res) => {
    if (req.method !== "GET") return json(res, 405, {error: "Only GET requests are supported."}, {"Allow": "GET"});
    let url;
    try { url = new URL(req.url, "http://127.0.0.1"); }
    catch { return json(res, 400, {error: "Invalid request URL."}); }
    const asset = STATIC[url.pathname];
    if (asset) {
      return fs.readFile(path.join(ROOT, asset[0]), (error, data) => {
        if (error) return send(res, 500, "text/plain; charset=utf-8", "Could not read project file.");
        send(res, 200, asset[1], data);
      });
    }
    if (!["/api/report", "/api/series", "/api/health"].includes(url.pathname)) {
      return send(res, 404, "text/plain; charset=utf-8", "Not found");
    }
    const report = getReport();
    if (!report) return json(res, 503, {error: "Benchmark report is unavailable. Run npm run benchmark first."});
    if (url.pathname === "/api/health") return json(res, 200, {status: "ready", series: report.series.length});
    if (url.pathname === "/api/report") {
      return json(res, 200, {
        dataset: report.dataset, methodology: report.methodology, development: report.development,
        test: report.test, testCategories: report.testCategories, detectors: report.detectors,
        series: report.series.map(({file, category, split, rows, scorableWindows}) => ({file, category, split, rows, scorableWindows})),
      });
    }

    const file = url.searchParams.get("file"), entry = report.series.find(x => x.file === file);
    if (!entry || !file || !/^[\w.-]+\/[\w.-]+\.csv$/.test(file) || file.includes("..")) {
      return json(res, 404, {error: "Unknown benchmark series."});
    }
    try {
      const csvPath = path.join(dataDir, file);
      const key = [reportRevision, revision(csvPath), revision(labelsPath)].join("|");
      const hit = seriesCache.get(file);
      if (hit?.key === key) {
        seriesCache.delete(file);
        seriesCache.set(file, hit);
        return send(res, 200, "application/json; charset=utf-8", hit.body);
      }
      const records = parseSeriesCsv(fs.readFileSync(csvPath, "utf8"));
      const labels = JSON.parse(fs.readFileSync(labelsPath, "utf8"));
      const value = buildSeries(entry, records, labels[file] || [], report);
      const body = Buffer.from(JSON.stringify(value));
      if (cacheSize) {
        seriesCache.delete(file);
        seriesCache.set(file, {key, body});
        while (seriesCache.size > cacheSize) seriesCache.delete(seriesCache.keys().next().value);
      }
      return send(res, 200, "application/json; charset=utf-8", body);
    } catch {
      return json(res, 500, {error: "Could not load benchmark series."});
    }
  });
  server.requestTimeout = 10000;
  server.headersTimeout = 10000;
  return server;
}

if (require.main === module) {
  const port = Number(process.env.PORT || 8000);
  createServer().listen(port, "127.0.0.1", () => console.log("AnomalyBench Lab running at http://127.0.0.1:" + port));
}
module.exports = {createServer};
