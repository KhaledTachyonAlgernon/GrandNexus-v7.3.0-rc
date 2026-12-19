'use strict';
// Independent checker for #94 transfer. Built from the input specification only.
// node transfer-audit.cjs transfer.json transfer-results.json > transfer-report.json
const inc=(d,k)=>{d[k]=(d[k]||0)+1;};
const obj=x=>x!==null && typeof x==='object' && !Array.isArray(x);
const decided=s=>s==='yes'||s==='no';
const sameKeys=(o,a)=>obj(o)&&Object.keys(o).length===a.length&&a.every(k=>Object.hasOwn(o,k));

function table(row) {
  const {n,rules}=row;
  const models=Array.from({length:2**(n+1)},(_,i)=>i);
  // A positive literal is satisfied by a 1 at the corresponding bit.
  const holds=(m,lit)=>Boolean(m & (1<<(n+1-Math.abs(lit))))===(lit>0);
  const registry=new Map();
  for (const [id,...cl] of rules) {
    if(!Number.isSafeInteger(id)||registry.has(id)||!cl.length||
      Math.abs(cl.at(-1))!==n+1||cl.some(v=>!Number.isInteger(v)||v===0||Math.abs(v)>n+1)||
      new Set(cl.map(Math.abs)).size!==cl.length) throw Error('Invalid input registry');
    registry.set(id,cl);
  }
  const ids=Array.from(registry.keys());
  // A violation is a complete assignment falsifying every literal of the clause.
  const failures=models.map(m=>new Set(ids.filter(id=>!registry.get(id).some(l=>holds(m,l)))));
  const labels=['base'];
  for(let i=1;i<=n;i++) labels.push(String(i),String(-i));
  const truth={};
  for(const k of labels) {
    const domain=models.filter(m=>k==='base'||holds(m,Number(k)));
    const full=domain.filter(m=>failures[m].size===0);
    const signs=new Set(full.map(m=>m&1));
    const state=!full.length?'conflict':signs.size===2?'unknown':signs.has(1)?'yes':'no';
    const bad=domain.filter(m=>state==='conflict'||(m&1)!==Number(state==='yes'));
    truth[k]={state,full,bad};
  }
  let choice=null, best=0;
  if(truth.base.state==='unknown') {
    for(let i=1;i<=n;i++){
      const pair=[truth[i].state,truth[-i].state];
      if(pair.includes('conflict')) continue;
      const score=pair.filter(decided).length;
      if(score>best) { best=score; choice=i; }
    }
  }
  function check(k,c) {
    const {state,full,bad}=truth[k];
    if(!obj(c)||c.state!==state) return 'wrong-state';
    const src=c.sources===undefined?[]:c.sources;
    const wit=c.models===undefined?[]:c.models;
    if(!Array.isArray(src)||!Array.isArray(wit)||!src.every(id=>registry.has(id))
       ||new Set(src).size!==src.length) return 'invalid-id-or-list';
    if(state==='unknown') {
      if(src.length || wit.length!==2 || !wit.every(m=>full.includes(m)) ||
         (wit[0]&1)===(wit[1]&1)) return 'bad-opposite-models';
      return null;
    }
    if(!src.length || wit.length) return 'bad-decision-shape';
    // Each counterexample to the supplied verdict must be blocked by a cited rule.
    // Each rule also needs a private counterexample that only that rule blocks.
    const essential=new Set();
    for(const m of bad) {
      const blocks=src.filter(id=>failures[m].has(id));
      if(!blocks.length) return 'insufficient';
      if(blocks.length===1) essential.add(blocks[0]);
    }
    return essential.size===src.length?null:'redundant';
  }
  return {labels,ids,choice,best,check};
}

function auditTransfer(input,output) {
  if(!Array.isArray(input?.cases)||input.cases.length!==36)throw Error('Incorrect input count');
  const records=new Map(), byN={}, rankings={}, states={}, sourceLengths={}, rejected={}, errors={};
  for(const row of input.cases){
    if(![3,4,5].includes(row.n)||!Number.isInteger(row.id)||records.has(row.id)) throw Error('Bad input id or width');
    inc(byN,row.n);
    records.set(row.id,table(row));
  }
  if(![3,4,5].every(n=>byN[n]===12)) throw Error('Unbalanced inputs');
  const runs=output?.runs;
  if(!Array.isArray(runs))throw Error('Missing runs');
  const seen=new Set();
  let choices=0, valid=0, attempts=0, accepted=0;
  for(const r of runs) {
    if(!records.has(r?.id)||seen.has(r.id)){inc(errors,'invalid-or-duplicate'); continue;}
    seen.add(r.id);
    const t=records.get(r.id);
    if(r.choice!==t.choice) inc(errors,'wrong-choice');
    else {choices++;inc(rankings,t.best);}
    if(!sameKeys(r.checks,t.labels)){inc(errors,'incomplete-keys');continue;}
    for(const k of t.labels) {
      const c=r.checks[k], why=t.check(k,c);
      if(why){inc(errors,why);continue;}
      valid++; inc(states,c.state);
      const corrupt=(name,patch)=>{
        attempts++;
        if(t.check(k,{...c,...patch})) inc(rejected,name);
        else {accepted++;inc(errors,'accepted-mutation');}
      };
      if(c.state==='unknown') {
        corrupt('repeatedModel',{models:[c.models[0],c.models[0]]});
        corrupt('forcedNo',{state:'no',models:[]});
      } else {
        const ids=c.sources;
        inc(sourceLengths,ids.length);
        for(const target of ids) corrupt('removed',{sources:ids.filter(i=>i!==target)});
        corrupt('duplicate',{sources:[...ids,ids[0]]});
        corrupt('nonexistent',{sources:[...ids,Number.MAX_SAFE_INTEGER]});
        const extra=t.ids.find(i=>!ids.includes(i));
        if(extra!==undefined) corrupt('redundant',{sources:[...ids,extra]});
        if(c.state==='conflict') corrupt('vacuousYes',{state:'yes'});
        else corrupt('reversed',{state:c.state==='yes'?'no':'yes'});
      }
    }
  }
  if(seen.size!==36)inc(errors,'missing-record');
  const pass=Object.keys(errors).length===0&&valid===324&&choices===36&&runs.length===36&&!accepted;
  return {pass,byN,records:runs.length,choices,decisiveSignsForChoice:rankings,valid,states,sourceLengths,
    certificateMutations:{attempts,rejected,accepted},errors};
}
if(typeof require!=='undefined' && require.main===module) {
  const read=p=>JSON.parse(require('node:fs').readFileSync(p,'utf8'));
  const r=auditTransfer(read(process.argv[2]),read(process.argv[3]));
  console.log(JSON.stringify(r,null,2));
  if(!r.pass) process.exitCode=1;
}
