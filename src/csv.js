"use strict";

function parseCsvLine(line) {
  const cells = [];
  let cell = "", quoted = false;
  for (let i = 0; i < line.length; i++) {
    const ch = line[i];
    if (ch === '"') {
      if (quoted && line[i + 1] === '"') { cell += '"'; i++; }
      else quoted = !quoted;
    } else if (ch === "," && !quoted) {
      cells.push(cell); cell = "";
    } else cell += ch;
  }
  if (quoted) throw new Error("CSV row contains an unterminated quoted field.");
  cells.push(cell);
  return cells;
}

// NAB timestamps without an offset describe UTC. Avoid host-time-zone-dependent
// label alignment, especially on daylight-saving transitions.
function parseTimestamp(value) {
  if (typeof value !== "string" || !value.trim()) return NaN;
  const text = value.trim().replace(" ", "T");
  const unzoned = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?$/.test(text);
  return Date.parse(unzoned ? text + "Z" : text);
}

function parseSeriesCsv(text) {
  const lines = text.replace(/^\uFEFF/, "").split(/\r?\n/).filter(line => line.trim());
  if (lines.length < 2) throw new Error("CSV has no observation rows.");
  const headers = parseCsvLine(lines[0]).map(x => x.trim().toLowerCase());
  if (new Set(headers).size !== headers.length) throw new Error("CSV headers must be unique.");
  const timeIndex = headers.indexOf("timestamp");
  const valueIndex = headers.indexOf("value");
  if (timeIndex < 0 || valueIndex < 0) {
    throw new Error(`CSV must have timestamp and value columns (found: ${JSON.stringify(headers)}).`);
  }
  const records = lines.slice(1).map((line, i) => {
    const cells = parseCsvLine(line);
    if (cells.length !== headers.length) throw new Error(`Row ${i + 2} has an unexpected column count.`);
    const timestamp = cells[timeIndex]?.trim() || null;
    const rawValue = cells[valueIndex]?.trim();
    const value = rawValue === "" || rawValue == null ? NaN : Number(rawValue);
    if (!Number.isFinite(value)) throw new Error(`Row ${i + 2} has an invalid numeric value.`);
    const time = timestamp ? parseTimestamp(timestamp) : NaN;
    if (timestamp && !Number.isFinite(time)) throw new Error(`Row ${i + 2} has an invalid timestamp.`);
    // Missing timestamps are retained for causal detector input but excluded
    // from timestamp-window metrics because their label cannot be established.
    return { timestamp, time: Number.isFinite(time) ? time : null, value };
  });
  // Preserve source row order: streaming detectors must see the original sequence.
  return records;
}

module.exports = { parseCsvLine, parseSeriesCsv, parseTimestamp };
