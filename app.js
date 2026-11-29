'use strict';

const get = (id) => document.getElementById(id);
const buttons = [...document.querySelectorAll('[data-case]')];
const reduced = window.matchMedia('(prefers-reduced-motion: reduce)');
let report = ReleaseReplay.makeReport('regression');
let timer;
let recordedRequest = 0;

function element(tag, text, classes) {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  if (classes) node.className = classes;
  return node;
}

function renderChecks(container, checks) {
  container.replaceChildren(...checks.map(({label, outcome, detail}) => {
    const entry = element('div', '', 'check');
    const information = element('div', label);
    information.append(element('small', detail));
    const state = {pass: 'PASS', fail: 'FAIL', skip: 'SKIPPED'}[outcome];
    entry.append(information, element('strong', state, outcome));
    return entry;
  }));
}

function addEvent({seconds, outcome, message}) {
  const item = element('li', '', 'event');
  const time = element('time', 'T+' + String(seconds).padStart(2, '0') + 's');
  time.dateTime = 'PT' + seconds + 'S';
  const dot = element('span', '', 'dot ' + outcome);
  dot.setAttribute('aria-hidden', 'true');
  item.append(time, dot, element('span', message));
  get('events').append(item);
}

function render({animated = false} = {}) {
  window.clearTimeout(timer);
  get('events').replaceChildren();
  get('run-id').textContent = report.runId;
  get('candidate-version').textContent = report.candidate.expected;
  get('stable-version').textContent = report.active.after;
  renderChecks(get('candidate-checks'), report.candidate.checks);
  renderChecks(get('stable-checks'), report.active.checks);
  const promoted = report.outcome === 'promoted';

  function finish() {
    get('decision').dataset.tone = promoted ? 'green' : 'red';
    get('decision-icon').textContent = promoted ? '✓' : '!';
    get('decision-title').textContent = promoted ? 'Candidate promoted' : 'Promotion blocked';
    get('decision-copy').textContent = promoted
      ? 'The expected build completed the workflow and is now active.'
      : report.reason + ' failed. The stable version still serves traffic.';
    get('action-tag').textContent = promoted ? 'ACTIVE UPDATED' : 'STABLE HELD';
    get('results').setAttribute('aria-busy', 'false');
    get('run').disabled = false;
    get('export').disabled = false;
    get('status').textContent = get('decision-title').textContent + '. ' + get('decision-copy').textContent;
  }

  if (!animated || reduced.matches) {
    report.events.forEach(addEvent);
    finish();
    return;
  }

  get('decision').dataset.tone = 'violet';
  get('decision-icon').textContent = '↻';
  get('decision-title').textContent = 'Replaying the release';
  get('decision-copy').textContent = 'Checking the preview service and the active version.';
  get('action-tag').textContent = 'REPLAY RUNNING';
  get('results').setAttribute('aria-busy', 'true');
  get('run').disabled = true;
  get('export').disabled = true;
  get('candidate-checks').replaceChildren();
  get('stable-checks').replaceChildren();
  get('stable-version').textContent = report.active.before;

  function advance(index) {
    addEvent(report.events[index]);
    if (index + 1 < report.events.length) {
      timer = window.setTimeout(() => advance(index + 1), 280);
      return;
    }
    get('stable-version').textContent = report.active.after;
    renderChecks(get('candidate-checks'), report.candidate.checks);
    renderChecks(get('stable-checks'), report.active.checks);
    finish();
  }

  timer = window.setTimeout(() => advance(0), 180);
}

buttons.forEach(button => button.addEventListener('click', () => {
  buttons.forEach(option => option.setAttribute('aria-pressed', String(option === button)));
  report = ReleaseReplay.makeReport(button.dataset.case);
  render();
}));

get('run').addEventListener('click', () => render({animated: true}));
get('export').addEventListener('click', () => {
  const payload = new Blob([JSON.stringify(report, null, 2) + '\n'], {type: 'application/json'});
  const url = URL.createObjectURL(payload);
  const link = element('a');
  link.href = url;
  link.download = report.runId.toLowerCase() + '.json';
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  get('status').textContent = 'Evidence JSON downloaded.';
});

function showRecorded(evidence, source) {
  const releases = ReleaseReplay.recordedReleases(evidence);
  get('recorded-rows').replaceChildren(...releases.map(release => {
    const card = element('article', '', 'panel');
    card.append(element('h3', release.version + ' · ' + release.phase),
      element('p', 'Active build verified: ' + release.active),
      element('p', 'Decision and verification: ' + release.durationMs.toLocaleString() + ' ms'),
      element('p', 'Argo analysis: ' + release.analysisRun));
    return card;
  }));
  get('recorded-status').textContent = source + ' · ' + evidence.environment;
}

async function loadRecorded(read, source) {
  const request = ++recordedRequest;
  get('recorded-status').textContent = 'Loading cluster evidence…';
  try {
    const evidence = await read();
    if (request === recordedRequest) showRecorded(evidence, source);
  } catch (error) {
    if (request !== recordedRequest) return;
    get('recorded-rows').replaceChildren();
    get('recorded-status').textContent = 'Could not load cluster evidence. ' + error.message;
  }
}

get('load-recorded').addEventListener('click', () => loadRecorded(async () => {
  const response = await fetch('./examples/cluster-evidence.json');
  if (!response.ok) throw new Error('The CI report is unavailable.');
  return response.json();
}, 'Recorded GitHub Actions run'));

get('recorded-file').addEventListener('change', ({target}) => {
  const [file] = target.files;
  if (!file) return;
  loadRecorded(async () => {
    if (file.size > 2_000_000) throw new Error('Select a JSON report below 2 MB.');
    return JSON.parse(await file.text());
  }, 'Imported cluster report');
});

render();
