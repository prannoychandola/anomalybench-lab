"use strict";
const {DETECTORS} = require("./detectors");
const {evaluateSeries, locateWindows} = require("./metrics");

function buildSeries(entry, records, rawWindows, report) {
  const models = {};
  for (const [name, detect] of Object.entries(DETECTORS)) {
    const scores = detect(records.map(row => row.value));
    const threshold = report.detectors[name].threshold;
    const metrics = evaluateSeries(records, scores, rawWindows, threshold);
    models[name] = {
      threshold,
      scores,
      predictions: metrics.prediction,
      metrics: {
        nab: metrics.rawNabScores.standard,
        precision: metrics.precision,
        recall: metrics.recall,
        f1: metrics.f1,
        eventRecall: metrics.eventRecall,
        detectedEvents: metrics.detectedEvents,
        windowCount: metrics.windowCount,
        meanDetectionDelayPoints: metrics.meanDetectionDelayPoints,
        falseAlertEpisodes: metrics.falseAlertEpisodes,
        alertEpisodes: metrics.alertEpisodes,
        alertPrecision: metrics.alertPrecision,
      },
    };
  }
  return {
    file: entry.file,
    category: entry.category,
    split: entry.split,
    records: records.map(row => ({ timestamp: row.timestamp, time: row.time, value: row.value })),
    windows: locateWindows(records, rawWindows).map(({ start, end }) => [start, end]),
    models,
  };
}

module.exports = {buildSeries};
