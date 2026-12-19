'use strict';
// #94, Investigation 02. Independent finite oracle. No engine or selector imports.
// node audit.cjs checked.json > audit.json
const CASES = {base:255, X0:15, X1:240, Y0:51, Y1:204};
const POS = 170, NEG = 85; // T=1 and T=0 respectively in i=4X+2Y+T
const keys = Object.keys(CASES);
const rows = bits => [0,1,2,3,4,5,6,7].filter(i => bits & (1<<i));
const isRow = i => Number.isInteger(i) && i>=0 && i<8;
const decided = s => s==='yes' || s==='no';
const object = x => x!==null && typeof x==='object' && !Array.isArray(x);
const inc = (o,k) => {o[k]=(o[k]||0)+1;};

function oracle(mask,k) {
  const domain = CASES[k], legal = domain & mask;
  const state = !legal ? 'conflict' : !(legal & NEG) ? 'yes' : !(legal & POS) ? 'no' : 'unknown';
  // A rule rules out exactly one valuation. Every possible counterexample
  // to a decision, or every row for a conflict, needs its own exclusion.
  const need = state==='unknown' ? 0 : domain & (state==='yes' ? NEG : state==='no' ? POS : 255);
  return {state,legal,need};
}
function question(m) {
  if(oracle(m,'base').state!=='unknown') return null;
  let best=0, choice=null;
  for(const q of ['X','Y']) {
    const pair = [0,1].map(b=>oracle(m,q+b).state);
    if(pair.includes('conflict')) continue;
    const score = pair.filter(decided).length;
    if(score>best) {best=score; choice=q;}
  }
  return choice;
}
function validate(m,k,c) {
  const {state,legal,need} = oracle(m,k);
  if(!object(c) || c.state!==state) return 'state';
  const src = c.sources===undefined ? [] : c.sources;
  const wit = c.models===undefined ? [] : c.models;
  if(!Array.isArray(src) || !Array.isArray(wit)) return 'type';
  if(!src.every(isRow) || new Set(src).size!==src.length) return 'source-id';
  let cited=0;
  for(const i of src) cited |= 1<<i;
  if(cited & m) return 'source-not-in-base';
  if(state==='unknown') {
    if(cited) return 'unexpected-proof';
    if(wit.length!==2 || !wit.every(i=>isRow(i) && (legal & (1<<i))) ||
       (wit[0]&1)===(wit[1]&1)) return 'witness';
  } else {
    if(wit.length) return 'unexpected-model';
    if(cited!==need) return (need & ~cited) ? 'missing' : 'redundant';
  }
  return null;
}
function audit(input) {
  const runs=input?.runs;
  if(!Array.isArray(runs)) throw Error('Expected runs array');
  const seen=new Set(), errors=[], states={}, chosen={}, rejected={};
  let valid=0, correctChoices=0, attempts=0, accepted=0, essential=0;
  function fail(...detail){if(errors.length<12) errors.push(detail);}
  for(const r of runs) {
    const m=r?.mask;
    if(!Number.isInteger(m)||m<0||m>255||seen.has(m)){fail('mask',m);continue;}
    seen.add(m);
    const q=question(m);
    if(r.choice===q){correctChoices++;inc(chosen,q||'none');} else fail(m,'choice',q);
    if(!object(r.checks) || Object.keys(r.checks).length!==5 ||
       !keys.every(k=>Object.hasOwn(r.checks,k))){fail(m,'schema');continue;}
    for(const k of keys) {
      const c=r.checks[k], why=validate(m,k,c);
      if(why){fail(m,k,why);continue;}
      valid++; inc(states,c.state);
      const change=(name,patch)=>{
        attempts++;
        if(validate(m,k,{...c,...patch})) inc(rejected,name);
        else {accepted++;fail(m,k,'accepted-corruption',name);}
      };
      if(c.state==='unknown') {
        change('sameWitness',{models:[c.models[0],c.models[0]]});
        const disallowed = rows(255 ^ (m & CASES[k])).find(i=>(i&1)===(c.models[0]&1));
        if(disallowed!==undefined) change('invalidWitness',{models:[disallowed,c.models[1]]});
        change('unsupportedDecision',{state:'yes',models:[],sources:[]});
      } else {
        const ids=c.sources;
        for(const i of ids) {
          essential++;
          change('removeOne',{sources:ids.filter(j=>j!==i)});
        }
        change('duplicate',{sources:[...ids,ids[0]]});
        change('empty',{sources:[]});
        change('fabricated',{sources:[...ids,8]});
        const extra=rows(255 ^ m).find(i=>!ids.includes(i));
        if(extra!==undefined) change('redundantValidID',{sources:[...ids,extra]});
        if(m) change('absentID',{sources:[...ids,rows(m)[0]]});
        if(c.state==='conflict') change('vacuousNo',{state:'no'});
        else change('flipDecision',{state:c.state==='yes'?'no':'yes'});
      }
    }
  }
  for(let m=0;m<256;m++) if(!seen.has(m)) fail('missing-mask',m);
  const pass=errors.length===0 && runs.length===256 && valid===1280 && correctChoices===256 && !accepted;
  return {pass,records:runs.length,masks:seen.size,correctChoices,chosen,valid,states,essential,
    certificateMutations:{attempts,rejected,accepted},firstErrors:errors};
}
if(typeof require!=='undefined' && require.main===module) {
  const r=audit(JSON.parse(require('node:fs').readFileSync(process.argv[2],'utf8')));
  console.log(JSON.stringify(r,null,2));
  if(!r.pass) process.exitCode=1;
}
