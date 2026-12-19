'use strict';
// GrandNexus #94, Codex P. Independent finite oracle. No engine, no candidate imports.
// Node: node verify.cjs [candidate.json] > report.json
function verify(input) {
  const values = Array.from({length: 8}, (_, i) => i);
  const x = i => Math.floor(i / 4);
  const y = i => Math.floor(i / 2) % 2;
  const t = i => i % 2;
  const read = {X: x, Y: y};
  const admitted = (m, i) => (m & (1 << i)) !== 0;
  const validPoint = i => Number.isInteger(i) && i >= 0 && i < 8;
  const inc = (obj, k) => { obj[k] = (obj[k] || 0) + 1; };
  function state(points) {
    if (!points.length) return 'conflict';
    if (points.every(i => t(i) === 1)) return 'yes';
    if (points.every(i => t(i) === 0)) return 'no';
    return 'unknown';
  }
  const conclusive = s => s === 'yes' || s === 'no';
  function oracle(mask) {
    const worlds = values.filter(i => admitted(mask, i));
    const prior = state(worlds);
    const table = {};
    let choice = null, best = 0;
    for (const q of ['X', 'Y']) {
      const row = [0, 1].map(bit => {
        const points = worlds.filter(i => read[q](i) === bit);
        return {state: state(points), points};
      });
      const score = row.filter(b => conclusive(b.state)).length;
      table[q] = {row, score};
      // Strict improvement preserves X before Y. Zero means no solicitation.
      if (prior === 'unknown' && score > best) {
        best = score;
        choice = q;
      }
    }
    return {mask, prior, choice, best, table};
  }

  // Source j is the grounded implication (X=xj AND Y=yj) -> T=(1-tj).
  // Reconstruct from the index. Never accept candidate-supplied formulas.
  function satisfies(i, j) {
    return x(i) !== x(j) || y(i) !== y(j) || t(i) === 1 - t(j);
  }
  function checkBranch(mask, q, bit, actual) {
    if (!actual || typeof actual !== 'object' || Array.isArray(actual)) return 'missing_branch';
    const compatible = values.filter(i => read[q](i) === bit);
    const possible = compatible.filter(i => admitted(mask, i));
    if (!possible.length) return 'inconsistent_observation';
    if (actual.state !== state(possible)) return 'wrong_state';
    const ids = actual.sources === undefined ? [] : actual.sources;
    const models = actual.models === undefined ? [] : actual.models;
    if (!Array.isArray(ids) || !Array.isArray(models)) return 'malformed_certificate';
    if (!ids.every(j => validPoint(j) && !admitted(mask, j))) return 'unregistered_source';
    if (conclusive(actual.state)) {
      if (!ids.length) return 'missing_proof';
      const replay = compatible.filter(i => ids.every(j => satisfies(i, j)));
      if (!replay.length || state(replay) !== actual.state) return 'insufficient_proof';
    } else {
      if (models.length !== 2 || !models.every(i => validPoint(i) && possible.includes(i))
          || t(models[0]) === t(models[1])) return 'missing_opposite_models';
    }
    return null;
  }

  const totals = {masks: 256, initial: {}, choices: {}, decisiveBranchesPerQuestionAsked: {},
                  selectedBranchStates: {}, scoresOnUndecidedXY: {}};
  const expected = valuesOfMasks();
  function valuesOfMasks() {
    return Array.from({length: 256}, (_, m) => oracle(m));
  }
  for (const e of expected) {
    inc(totals.initial, e.prior);
    inc(totals.choices, e.choice || 'none');
    if (e.prior === 'unknown') inc(totals.scoresOnUndecidedXY, e.table.X.score + ',' + e.table.Y.score);
    if (!e.choice) continue;
    inc(totals.decisiveBranchesPerQuestionAsked, String(e.best));
    for (const b of e.table[e.choice].row) inc(totals.selectedBranchStates, b.state);
  }

  const report = {reference: totals};
  if (input === undefined) return report;
  const findings = [];
  if (!input || !Array.isArray(input.runs)) throw new Error('Expected {"runs":[...]}');
  const tested = new Set();
  const totalsChecked = {priors: 0, choices: 0, proofs: 0, modelPairs: 0, noQuestion: 0};
  const mutations = {unregistered: 0, vacuous: 0, invalidModels: 0, removedNecessarySource: 0};
  function mustReject(m, q, bit, b, which) {
    if (!checkBranch(m, q, bit, b)) findings.push([m, q, bit, 'accepted_mutation', which]);
    else mutations[which]++;
  }
  for (const run of input.runs) {
    const m = run && run.mask;
    if (!Number.isInteger(m) || m < 0 || m > 255) { findings.push([m, 'invalid_mask']); continue; }
    if (tested.has(m)) { findings.push([m, 'duplicate_mask']); continue; }
    tested.add(m);
    const e = expected[m], q = e.choice;
    if (run.state !== e.prior) findings.push([m, 'prior', run.state, e.prior]);
    else totalsChecked.priors++;
    if (run.choice !== q) findings.push([m, 'choice', run.choice, q]);
    else totalsChecked.choices++;
    const db = run.branches;
    if (!db || typeof db !== 'object' || Array.isArray(db) ||
        Object.keys(db).sort().join(',') !== (q ? '0,1' : '') ||
        Object.keys(db).length !== (q ? 2 : 0)) {
      findings.push([m, 'wrong_branch_keys']);
      continue;
    }
    if (!q) { totalsChecked.noQuestion++; continue; }
    if (run.choice !== q) continue;
    for (const bit of [0, 1]) {
      const b = db[bit], err = checkBranch(m, q, bit, b);
      if (err) { findings.push([m, q, bit, err]); continue; }
      if (conclusive(b.state)) {
        totalsChecked.proofs++;
        const point = e.table[q].row[bit].points[0];
        mustReject(m, q, bit, {...b, sources: [...b.sources, point]}, 'unregistered');
        mustReject(m, q, bit, {...b, sources: []}, 'vacuous');
        // With X or Y fixed, each opposite-T valuation needs its own excluding source.
        const needed = values.find(i => read[q](i) === bit && t(i) !== t(point));
        mustReject(m, q, bit, {...b, sources: b.sources.filter(j => j !== needed)}, 'removedNecessarySource');
      } else {
        totalsChecked.modelPairs++;
        mustReject(m, q, bit, {...b, models: [b.models[0], b.models[0]]}, 'invalidModels');
      }
    }
  }
  for (const e of expected) if (!tested.has(e.mask)) findings.push([e.mask, 'absent']);
  report.audit = {records: input.runs.length, uniqueMasks: tested.size, checked: totalsChecked,
                  rejectedMutations: mutations, findings, pass: findings.length === 0};
  return report;
}

// Separate seen development examples. These never enter the 256-mask score.
function controls() {
  const tests = {};
  const check = (name, got, want) => {
    tests[name] = {observed: got, expected: want, pass: got === want};
  };
  // P = pilot, S = red seal, U = urgent, T = re-read, H = auxiliary proposition.
  const bits = [0, 1], worlds = [];
  for (const P of bits) for (const S of bits) for (const U of bits)
    for (const T of bits) for (const H of bits) worlds.push({P, S, U, T, H});
  const rules = {
    F1: w => w.P,
    R1: w => !(w.P && w.S) || w.T,
    R2: w => !(w.P && !w.S) || !w.T,
    R3: w => !w.U || w.T,
    L1: w => !w.T || w.H,
    L2: w => !w.H || w.T
  };
  const full = ['F1', 'R1', 'R2', 'R3'];
  function verdict(ids, facts) {
    const retained = worlds.filter(w => ids.every(id => rules[id](w))
      && Object.entries(facts).every(([k, v]) => w[k] === v));
    const signs = new Set(retained.map(w => w.T));
    return signs.size === 0 ? 'conflict' : signs.size === 2 ? 'unknown' :
      signs.has(1) ? 'yes' : 'no';
  }
  // Snapshot provenance is independent input, frozen before the proposed question.
  const observable = {S: 'prior', U: 'prior', statusLight: 'downstream', colorCode: 'unverified'};
  const admissible = k => observable[k] === 'prior';
  const ask = (k, bit) => !admissible(k) ? 'reject' :
    verdict(full, bit === null ? {} : {[k]: bit});
  check('unobserved', verdict(full, {}), 'unknown');
  check('red', ask('S', 1), 'yes');
  check('explicitlyNoRed', ask('S', 0), 'no');
  check('refusalNoChange', ask('S', null), 'unknown');
  check('urgent', ask('U', 1), 'yes');
  check('notUrgent', ask('U', 0), 'unknown');
  check('redSupportOnly', verdict(['F1', 'R1'], {S: 1}), 'yes');
  check('negativeSupportOnly', verdict(['F1', 'R2'], {S: 0}), 'no');
  check('conflictFullBase', verdict(full, {S: 0, U: 1}), 'conflict');
  check('ruleRemoved', verdict(full.filter(k => k !== 'R1'), {S: 1}), 'unknown');
  check('unanchoredCycle', verdict(['L1', 'L2'], {}), 'unknown');
  check('rejectTargetAsInput', ask('T', 1), 'reject');
  check('downstreamObservation', ask('statusLight', 1), 'reject');
  check('undocumentedOrigin', ask('colorCode', 0), 'reject');
  // One object has a counterexample to "all"; a second may still be positive.
  const possibleSecond = new Set();
  for (const a of bits) for (const b of bits) if (!a) possibleSecond.add(b);
  check('notAllDoesNotFixSecond', possibleSecond.size, 2);
  return {tests, pass: Object.values(tests).every(x => x.pass)};
}

function report(input) {
  const result = verify(input);
  result.development = controls();
  return result;
}

if (typeof require !== 'undefined' && require.main === module) {
  const file = process.argv[2];
  const result = report(file ? JSON.parse(require('node:fs').readFileSync(file, 'utf8')) : undefined);
  console.log(JSON.stringify(result, null, 2));
  if (!result.development.pass || result.audit?.pass === false) process.exitCode = 1;
}
