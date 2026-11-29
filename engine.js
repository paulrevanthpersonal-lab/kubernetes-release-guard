'use strict';

const ReleaseReplay = (() => {
  const base = {
    expected: 'v2', observed: 'v2', health: 200,
    write: 201, read: 200, matches: true
  };

  const scenarios = Object.freeze({
    regression: Object.freeze({...base, write: 503, read: null, matches: false}),
    healthy: Object.freeze({...base}),
    identity: Object.freeze({...base, observed: 'v1'}),
    timeout: Object.freeze({...base, read: null, timedOut: true})
  });

  const check = (label, outcome, detail) => ({label, outcome, detail});

  function evaluate(fixture) {
    const readinessPass = fixture.health === 200;
    const identityPass = fixture.expected === fixture.observed;
    const writeTried = readinessPass && identityPass;
    const writePass = writeTried && fixture.write === 201;
    const readPass = writePass && !fixture.timedOut && fixture.read === 200 && fixture.matches === true;
    const checks = [
      check('Readiness', readinessPass ? 'pass' : 'fail', '/health → HTTP ' + fixture.health),
      check('Build identity', readinessPass ? (identityPass ? 'pass' : 'fail') : 'skip', readinessPass ? 'Expected ' + fixture.expected + ' · observed ' + fixture.observed : 'Readiness failed'),
      check('Create ticket', writeTried ? (writePass ? 'pass' : 'fail') : 'skip', writeTried ? 'POST /tickets → HTTP ' + fixture.write : 'Skipped by preceding check'),
      check('Read back ticket', writePass ? (readPass ? 'pass' : 'fail') : 'skip', writePass ? (fixture.timedOut ? 'Probe deadline exceeded' : 'Read result matches input: ' + (readPass ? 'yes' : 'no')) : 'No verified ticket to read')
    ];
    const failed = checks.find(item => item.outcome === 'fail');
    return {checks, outcome: failed ? 'blocked' : 'promoted', failed};
  }

  function makeReport(scenario) {
    if (!Object.hasOwn(scenarios, scenario)) throw new TypeError('Unknown release scenario');
    const candidate = scenarios[scenario];
    const result = evaluate(candidate);
    const promoted = result.outcome === 'promoted';
    const trafficAfter = promoted ? candidate.expected : 'v1';
    return {
      schema: 'release-guard/replay-v1',
      simulated: true,
      scenario,
      runId: 'SIM-' + scenario.toUpperCase(),
      outcome: result.outcome,
      reason: result.failed?.label ?? 'All checks passed',
      candidate: {expected: candidate.expected, observed: candidate.observed, service: 'ticket-preview', checks: result.checks},
      active: {
        before: 'v1', after: trafficAfter, service: 'ticket-active',
        checks: [
          check('Before decision', 'pass', 'v1 · ticket write and read'),
          check('After decision', 'pass', trafficAfter + ' · ticket write and read')
        ]
      },
      events: [
        {seconds: 0, outcome: 'pass', message: 'Stable v1 accepts and returns a test ticket.'},
        {seconds: 1, outcome: 'pass', message: scenario === 'identity' ? 'Candidate v2 is requested for the preview endpoint.' : 'Candidate v2 begins serving the preview endpoint.'},
        {seconds: 2, outcome: 'pass', message: 'Candidate readiness responds HTTP 200.'},
        {seconds: scenario === 'timeout' ? 8 : 3, outcome: promoted ? 'pass' : 'fail', message: promoted ? 'Candidate ticket was created and read back.' : result.failed.label + ' check failed. Promotion blocked.'},
        {seconds: scenario === 'timeout' ? 9 : 4, outcome: 'pass', message: trafficAfter + ' verified at the active service.'}
      ]
    };
  }

  return {evaluate, makeReport};
})();

if (typeof module !== 'undefined') module.exports = ReleaseReplay;
