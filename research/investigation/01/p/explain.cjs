'use strict';
// Post hoc explanation of the archived lot, separate from the #308 acceptance gate.
// Run with node explain.cjs selection.json after verify.cjs has accepted that file.
function backwardWitness() {
  const counts = {X:0, Y:0, none:0, opportunities:0, wins:0, losses:0, ties:0};
  for(let m=0;m<256;m++){
    const pts = Array.from({length:8},(_,i)=>i).filter(i=>m & (1<<i));
    const bits = (q,i) => (i >> q) & 1;
    const width = (q,ps=pts) => new Set(ps.map(i=>bits(q,i))).size;
    const useful = q => width(0)===2 && [0,1].some(v=>width(0,pts.filter(i=>bits(q,i)===v))===1);
    const x = useful(2), y = useful(1);
    const b = x && width(1)===1 ? 'X' : y && width(2)===1 ? 'Y' : 'none';
    counts[b]++;
    if(x||y) counts.opportunities++;
    const got = b==='X' ? x : b==='Y' ? y : false;
    counts[(x||y)===got ? 'ties' : got ? 'losses' : 'wins']++;
  }
  return counts;
}

// The only allowed source form rules out one triple. For a fixed observation,
// either sign of T has exactly two possible triples, differing on the other axis.
// Both have to be ruled out to exclude that sign. Test this identity directly.
function byPairs(registry) {
  function signPossible(t) {
    return [0,2,4,6].some(offset => !registry.has(offset + t));
  }
  if (!(signPossible(0) && signPossible(1))) return {choice:null, branches:{}};
  let score = 0, choice = null, branches = {};
  for (const [q, step, other] of [['X',4,2], ['Y',2,4]]) {
    const row = {};
    let count = 0;
    for (const b of [0,1]) {
      const pairs = [0,1].map(t=>[step*b+t,step*b+t+other]);
      const absent = pairs.map(p=>p.every(i=>registry.has(i)));
      if (absent[0] && absent[1]) { count = 0; break; }
      if (!absent[0] && !absent[1]) row[b] = {state:'unknown',sources:[]};
      else {
        count++;
        row[b] = {state: absent[0] ? 'yes' : 'no', sources:pairs[absent[0] ? 0 : 1]};
      }
    }
    if (count>score) { score=count; choice=q; branches=row; }
  }
  return {choice,branches};
}
function explain(runs) {
  const mismatches = [];
  let checked = 0, pairs = 0, both = 0, one = 0;
  if (runs.length!==256 || new Set(runs.map(r=>r.mask)).size!==256 ||
      runs.some(r=>!Number.isInteger(r.mask) || r.mask<0 || r.mask>255)) throw Error('Invalid lot');
  for (const run of runs) {
    const registry = new Set();
    for(let i=0;i<8;i++) if (!(run.mask & (1<<i))) registry.add(i);
    const ref = byPairs(registry);
    if(ref.choice!==run.choice) {mismatches.push([run.mask,'choice']); continue;}
    if(!ref.choice) continue;
    let score = 0;
    for(const bit of [0,1]){
      const got=run.branches[bit], want=ref.branches[bit];
      checked++;
      if (got.state!==want.state) mismatches.push([run.mask,bit,'state']);
      if(want.sources.length===0) continue;
      score++;
      if(got.sources.length===2 && want.sources.every(id=>got.sources.includes(id))) pairs++;
      else mismatches.push([run.mask,bit,'pair']);
    }
    if(score===2) both++;
    if(score===1) one++;
  }
  return {backwardByProjection:backwardWitness(),pairIdentity:{masks:runs.length,
    branches:checked, exactSourcePairs:pairs, both, one, mismatches}};
}
if (typeof require !== 'undefined' && require.main === module) {
  const input = JSON.parse(require('node:fs').readFileSync(process.argv[2], 'utf8'));
  const output = explain(input.runs);
  console.log(JSON.stringify(output, null, 2));
  if (output.pairIdentity.mismatches.length) process.exitCode = 1;
}
