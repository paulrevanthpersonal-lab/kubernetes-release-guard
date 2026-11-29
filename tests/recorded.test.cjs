const { test } = require('node:test');
const assert = require('node:assert/strict');
const { recordedReleases } = require('../engine.js');
const evidence = require('../examples/cluster-evidence.json');

test('reads real cluster evidence and rejects fabricated or inconsistent promotion rows', () => {
  const releases = recordedReleases(evidence);
  assert.deepEqual(releases.map(row => [row.version, row.phase, row.active]), [
    ['v2', 'Failed', 'v1'], ['v3', 'Successful', 'v3']
  ]);
  assert.throws(() => recordedReleases({...evidence, simulated: true}), /cluster evidence/);
  const altered = structuredClone(evidence);
  altered.releases[1].active_probe.observed = 'v2';
  assert.throws(() => recordedReleases(altered), /inconsistent/);
});
