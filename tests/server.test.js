"use strict";
const {test} = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const {once} = require("node:events");
const {createServer} = require("../server");
const {DETECTORS} = require("../src/detectors");
const {parseSeriesCsv} = require("../src/csv");
const {buildSeries} = require("../src/series");

test("real HTTP routes, cache invalidation, static payload parity and error contracts", async () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "anomaly-test-"));
  const file = "category/example.csv", csv = path.join(tmp, file), reportPath = path.join(tmp, "report.json");
  fs.mkdirSync(path.dirname(csv));
  const fixture = Array.from({length: 40}, (_, i) => `2024-01-01T00:00:${String(i).padStart(2,"0")}Z,${i % 6}`).join("\n");
  fs.writeFileSync(csv, "timestamp,value\n" + fixture);
  const entry = {file, category:"category", split:"test", rows:40, scorableWindows:0};
  const report = {dataset:{seriesCount:1}, methodology:{}, development:{}, test:{}, testCategories:{},
    detectors:Object.fromEntries(Object.keys(DETECTORS).map(name => [name,{threshold:0.9}])), series:[entry]};
  fs.writeFileSync(reportPath, JSON.stringify(report));
  fs.writeFileSync(path.join(tmp,"combined_windows.json"), "{}");
  const server = createServer({dataDir:tmp,reportPath,cacheSize:1}).listen(0,"127.0.0.1");
  try {
    await once(server,"listening");
    const base = `http://127.0.0.1:${server.address().port}`;
    const get = route => fetch(base + route);
    const health = await get("/api/health");
    assert.deepEqual(await health.json(), {status:"ready",series:1});
    assert.equal(health.headers.get("cache-control"), "no-store");
    assert.equal((await get("/")).status, 200);
    assert.equal((await get("/api/report")).status, 200);
    const query = "/api/series?file=" + encodeURIComponent(file);
    const first = await (await get(query)).json();
    assert.deepEqual(first, JSON.parse(JSON.stringify(buildSeries(entry,parseSeriesCsv(fs.readFileSync(csv,"utf8")),[],report))));
    assert.deepEqual(await (await get(query)).json(), first);
    fs.appendFileSync(csv, "\n2024-01-01T00:00:40Z,99");
    const changed = await (await get(query)).json();
    assert.equal(changed.records.length, 41);
    assert.equal(changed.records.at(-1).value, 99);
    assert.equal((await get("/api/series?file=../../etc/passwd")).status, 404);
    const rejected = await fetch(base + "/api/report", {method:"POST"});
    assert.equal(rejected.status,405);
    assert.equal(rejected.headers.get("allow"),"GET");
    fs.unlinkSync(reportPath);
    assert.equal((await get("/api/health")).status,503);
    assert.equal((await get("/")).status,200);
  } finally {
    server.closeAllConnections?.();
    await new Promise(resolve => server.close(resolve));
    fs.rmSync(tmp,{recursive:true,force:true});
  }
});
