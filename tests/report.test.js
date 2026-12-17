"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const {compare} = require("../scripts/verify_report");
test("report verification allows timing differences but rejects metric drift", () => {
  const expected = {generatedAt:"old", metric:0.123, count:43, nested:{runtime:{milliseconds:10, observationsPerSecond:20}}};
  const actual = {generatedAt:"new", metric:0.12300000001, count:43, nested:{runtime:{milliseconds:20, observationsPerSecond:10}}};
  compare(expected, actual);
  assert.throws(() => compare(expected, {...actual, metric:0.124}), /metric/);
  assert.throws(() => compare(expected, {...actual, count:44}), /count/);
  assert.throws(() => compare(expected, {...actual, additional:1}), /fields/);
});
