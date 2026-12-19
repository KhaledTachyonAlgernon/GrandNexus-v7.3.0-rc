'use strict';
// Descriptive independent recomputation after #315, no clingo import.
// Only aggregate counts. Run after transfer-audit.cjs has accepted these files.
// node crosscheck.cjs transfer.json transfer-results.json
function recount(input,output){
  const tally={initial:{},scoreFromT1ToCandidate:{},gains:0,losses:0,ties:0};
  const removed={certificates:0,deletions:0,shortenedProofBroken:0,stillCitesSomething:0,
    conclusionSurvives:0,conclusionLost:0};
  const inc=(o,k)=>{o[k]=(o[k]||0)+1;};
  for(const d of input.cases){
    const r=output.runs.find(a=>a.id===d.id);
    // Materialize each assignment as a set of true signed literals.
    let worlds=[[]];
    for(let i=1;i<=d.n+1;i++) worlds=worlds.flatMap(w=>[[...w,i],[...w,-i]]);
    const sat=worlds.map(w=>({
      signs:w, blocked:d.rules.filter(rule=>!rule.slice(1).some(l=>w.includes(l))).map(rule=>rule[0])
    }));
    const viable=sat.filter(w=>!w.blocked.length), t=d.n+1;
    const free=viable.some(w=>w.signs.includes(t))&&viable.some(w=>w.signs.includes(-t));
    const fixed=l=>viable.every(w=>w.signs.includes(l));
    inc(tally.initial,!viable.length?'conflict':free?'unknown':fixed(t)?'yes':'no');
    let t1=null;
    if(free) for(const rule of d.rules){
      const missing=rule.slice(1,-1).map(l=>-l).filter(l=>!fixed(l));
      if(missing.length!==1||fixed(-missing[0]))continue;
      const i=Math.abs(missing[0]);
      if(t1===null||i<t1)t1=i;
    }
    function score(i){
      if(!i||!free||fixed(i)||fixed(-i))return 0;
      return [i,-i].filter(l=>{
        const values=viable.filter(w=>w.signs.includes(l)).map(w=>w.signs.includes(t));
        return new Set(values).size===1;
      }).length;
    }
    const a=score(t1),b=score(r.choice);
    inc(tally.scoreFromT1ToCandidate,a+'->'+b);
    inc(tally,!!a===!!b?'ties':b?'gains':'losses');
    for(const [key,c] of Object.entries(r.checks)){
      if(!['yes','no'].includes(c.state))continue;
      removed.certificates++;
      // A potential counterexample survives one deletion iff only the deleted
      // source rules it out. Count blockers in two different registries.
      const bad=sat.filter(w=>(key==='base'||w.signs.includes(Number(key))) &&
                           w.signs.includes(c.state==='yes'?-t:t));
      if(!viable.some(w=>key==='base'||w.signs.includes(Number(key)))||
          bad.some(w=>!w.blocked.some(id=>c.sources.includes(id))))throw Error('Invalid original');
      for(const id of c.sources){
        removed.deletions++;
        if(c.sources.length>1)removed.stillCitesSomething++;
        if(bad.some(w=>w.blocked.every(i=>i===id||!c.sources.includes(i)))) removed.shortenedProofBroken++;
        if(bad.some(w=>w.blocked.length===1&&w.blocked[0]===id))removed.conclusionLost++;
        else removed.conclusionSurvives++;
      }
    }
  }
  return {tally,removed};
}
if(typeof require!=='undefined' && require.main===module){
  const read=p=>JSON.parse(require('node:fs').readFileSync(p,'utf8'));
  console.log(JSON.stringify(recount(read(process.argv[2]),read(process.argv[3])),null,2));
}
