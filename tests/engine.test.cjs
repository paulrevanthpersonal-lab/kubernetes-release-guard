'use strict';
const {test} = require('node:test');
const assert = require('node:assert/strict');
const {evaluate, makeReport} = require('../engine.js');

test('ready pod with a broken ticket workflow cannot replace stable', () => {
  const report = makeReport('regression');
  assert.equal(report.candidate.checks[0].outcome, 'pass');
  assert.equal(report.reason, 'Create ticket');
  assert.equal(report.outcome, 'blocked');
  assert.equal(report.active.after, 'v1');
});

test('healthy candidate passes every check and replaces stable', () => {
  const report = makeReport('healthy');
  assert.ok(report.candidate.checks.every(check => check.outcome === 'pass'));
  assert.equal(report.active.after, 'v2');
  assert.equal(report.outcome, 'promoted');
});

test('wrong preview build is blocked before a write', () => {
  const report = makeReport('identity');
  assert.equal(report.reason, 'Build identity');
  assert.equal(report.candidate.checks[2].outcome, 'skip');
});

test('timeout during readback blocks an otherwise valid deployment', () => {
  const report = makeReport('timeout');
  assert.equal(report.reason, 'Read back ticket');
  assert.equal(report.active.after, 'v1');
});

test('successful HTTP response with an incorrect payload cannot pass', () => {
  const report = evaluate({expected:'v2', observed:'v2', health:200, write:201, read:200, matches:false});
  assert.equal(report.outcome, 'blocked');
  assert.equal(report.failed.label, 'Read back ticket');
});

test('unknown scenario raises instead of producing a misleading pass', () => {
  assert.throws(() => makeReport('__proto__'), TypeError);
});
