'use strict';
// Post-withdrawal checker for #94. Requires the independently accepted original
// #315 input and output. Every trial starts from the same complete registry.
// node withdrawal.cjs transfer.json transfer-results.json rebuilt.json
function checkWithdrawals(input,old,current){
  const tally=(o,k)=>{o[k]=(o[k]||0)+1;};
  const expect=new Map(), transitions={}, errors={};
  const keyOf=(i,k,s)=>JSON.stringify([i,k,s]);
  const all=new Map();
  for(const d of input.cases){
    const labels=Array.from({length:2**(d.n+1)},(_,m)=>m);
    const matches=(m,l)=>Boolean(m & (1<<(d.n+1-Math.abs(l))))===(l>0);
    const violations=labels.map(m=>d.rules.filter(r=>!r.slice(1).some(l=>matches(m,l))).map(r=>r[0]));
    all.set(d.id,{labels,matches,violations,ids:d.rules.map(r=>r[0])});
  }
  for(const r of old.runs)for(const [k,c] of Object.entries(r.checks)){
    if(c.state==='unknown')continue;
    for(const i of c.sources) expect.set(keyOf(r.id,k,i),c);
  }
  if(expect.size!==337)throw Error('Original registry of trials mismatch');
  const seen=new Set();
  let checked=0,staleRejected=0,essential=0;
  function verify(r,a){
    const {labels,matches,violations,ids}=a;
    const legal=labels.filter(m=>r.key==='base'||matches(m,Number(r.key)));
    const survives=m=>violations[m].every(i=>i===r.withdrawn);
    const possible=legal.filter(survives);
    const signs=new Set(possible.map(m=>m&1));
    const s=!possible.length?'conflict':signs.size===2?'unknown':signs.has(1)?'yes':'no';
    const cite=r.sources, wit=r.models;
    if(!Array.isArray(cite)||!Array.isArray(wit))return 'schema';
    if(cite.includes(r.withdrawn))return 'withdrawn';
    if(!cite.every(i=>ids.includes(i))||new Set(cite).size!==cite.length)return 'bad-source';
    if(r.state!==s)return 'wrong-verdict';
    if(s==='unknown')return !cite.length&&wit.length===2&&wit.every(m=>possible.includes(m))&&
      (wit[0]&1)!==(wit[1]&1)?null:'invalid-models';
    if(!cite.length||wit.length)return 'bad-certificate';
    function forces(support){
      const ps=legal.filter(m=>!violations[m].some(i=>support.includes(i)));
      if(s==='conflict')return !ps.length;
      return ps.length>0&&ps.every(m=>(m&1)===Number(s==='yes'));
    }
    if(!forces(cite))return 'insufficient';
    if(cite.some(i=>forces(cite.filter(j=>i!==j))))return 'redundant';
    return null;
  }
  for(const r of current.runs){
    const key=keyOf(r.id,r.key,r.withdrawn), orig=expect.get(key);
    if(!orig||seen.has(key)){tally(errors,'extra-or-duplicate');continue;}
    seen.add(key);
    const a=all.get(r.id), bad=verify(r,a);
    if(bad){tally(errors,bad);continue;}
    checked++;
    essential+=r.sources.length;
    tally(transitions,orig.state+'->'+r.state);
    if(verify({...r,state:orig.state,sources:orig.sources,models:[]},a)==='withdrawn')staleRejected++;
    else tally(errors,'not-rejected-as-stale');
  }
  const missing=expect.size-seen.size;
  const pass=!missing&&checked===337&&staleRejected===337&&!Object.keys(errors).length;
  return {pass,records:current.runs.length,checked,missing,transitions,essential,staleRejected,errors};
}
if(typeof require!=='undefined' && require.main===module){
  const read=p=>JSON.parse(require('node:fs').readFileSync(p,'utf8'));
  const r=checkWithdrawals(read(process.argv[2]),read(process.argv[3]),read(process.argv[4]));
  console.log(JSON.stringify(r,null,2));
  if(!r.pass)process.exitCode=1;
}
