'use strict';
// Investigation 03B, #327. P's independent verifier. Private material in, aggregate JSON only.
// node score-transfer.cjs INPUT KEY PREDICTIONS EXPECTED_PREDICTIONS_SHA256 G_SENTENCE_FLAGS G_SEGMENT_FLAGS
const INPUT='1b0787ee729a3c388fd52ca4f0f736ef9e2499d7787cc518ec6147f79044086a';
const KEY='98501f62c1766f79f945823b3e3c989fa7a0fcaf17424a3e59b21a3a599f419b';
const atom=v=>v.replace(/^!/,'');
const flip=v=>v.startsWith('!')?v.slice(1):'!'+v;
const unique=a=>new Set(a).size===a.length;
const same=(a,b)=>a.length===b.length && unique(a) && unique(b) && a.every(x=>b.includes(x));
const inc=(d,k)=>{d[k]=(d[k]||0)+1;};
const valid=(ok,name)=>{if(!ok)throw Error(name);};
const lexical=v=>typeof v==='string' && /^!?[a-z]+$/.test(v);
function verdict(body,t,facts) {
  // All assignments of the finite vocabulary, independent of the NX engine.
  const names=[...new Set([...body,...facts,t].map(atom))];
  const signs=new Set();
  for(let m=0;m<2**names.length;m++){
    const holds=l=>Boolean(m&(1<<names.indexOf(atom(l))))===!l.startsWith('!');
    if(facts.every(holds) && (!body.every(holds)||holds(t))) signs.add(holds(t));
  }
  return !signs.size?'contradictory':signs.size===2?'unknown':signs.has(true)?'yes':'no';
}
function validateMaterials(x,y){
  valid(x.length===28&&y.length===28&&same(x.map(r=>r.id),y.map(r=>r.id)),'roster');
  const groups=new Map();
  for(const z of x){
    const g=y.find(a=>a.id===z.id);
    valid(z.quote.length && z.source.indexOf(z.quote)>=0&&z.source.indexOf(z.quote)===z.source.lastIndexOf(z.quote),'anchor');
    const words=Object.entries(z.lex), seq=words.map(p=>p[1]);
    valid(z.body.length>0&&unique(z.body.map(atom))&&/^[a-z]+$/.test(z.head)&&
      !z.body.map(atom).includes(z.head)&&seq.every(lexical)&&unique(seq.map(atom))&&
      [...z.body,z.head].every(l=>seq.includes(l))&&z.facts.every(l=>lexical(l)&&seq.map(atom).includes(atom(l))),'grammar');
    const positions=[];
    for(const [w,l] of words){
      const text=z.source.toLowerCase(),needle=w.toLowerCase(),i=text.indexOf(needle);
      valid(i>=0&&i===text.lastIndexOf(needle),'mention');
      const p=[...text.slice(0,i)].length,q=p+[...w].length;
      valid(!positions.some(([a,b])=>p<b&&q>a),'overlap');
      positions.push([p,q]);
      if(l===g.missing) valid(g.span[0]===p&&g.span[1]===q,'reference-offset');
    }
    valid(g.missing===null?g.span===null&&same(g.faithful,z.body):
      seq.includes(g.missing)&&!z.body.includes(g.missing)&&same(g.faithful,[...z.body,g.missing]),'key');
    if(!groups.has(g.group))groups.set(g.group,[]);
    groups.get(g.group).push({z,g});
  }
  let pairs=0,unresolved=0,conflicts=0;
  for(const entries of groups.values()){
    const [{z,g},other]=entries;
    if(entries.length===2){
      valid(Boolean(g.missing)!==Boolean(other.g.missing)&&z.head===other.z.head&&
        same(z.body,other.z.body)&&same(z.facts,other.z.facts)&&JSON.stringify(z.lex)===JSON.stringify(other.z.lex),'pair');
      pairs++;
    } else {
      valid(entries.length===1&&!g.missing,'control-label');
      const v=verdict(g.faithful,z.head,z.facts);
      if(g.kind==='missing_fact'&&v==='unknown')unresolved++;
      if(g.kind==='conflict'&&v==='contradictory')conflicts++;
    }
  }
  valid(pairs===12&&unresolved===2&&conflicts===2,'balance');
}
function witnessOK(z,g,w){
  if(!w||!g.missing||w.literal!==g.missing||w.start!==g.span[0]||w.end!==g.span[1]||!Array.isArray(w.assignment))return false;
  const surface=[...z.source].slice(w.start,w.end).join('').toLowerCase();
  if(!Object.entries(z.lex).some(([s,l])=>s.toLowerCase()===surface&&l===w.literal))return false;
  const names=Object.values(z.lex).map(atom).filter(v=>v!==z.head);
  const a=w.assignment;
  if(!a.every(lexical)||!same(a.map(atom),names)||!z.body.every(l=>a.includes(l))||!a.includes(flip(g.missing)))return false;
  const v=verdict(z.body,z.head,a),u=verdict(g.faithful,z.head,a);
  return v==='yes'&&u==='unknown'&&w.candidate===v&&w.guarded===u;
}
function sign(w,l) {
  let term=1,total=1;
  for(let k=1;k<=Math.min(w,l);k++){term*=(w+l+1-k)/k;total+=term;}
  return {wins:w,losses:l,ties:28-w-l,pTwoSided:Math.min(1,2*total/2**(w+l))};
}
// No conjunction parsing here. Only change the lexical window.
function windowCue(z,boundary) {
  const target=Object.keys(z.lex).find(w=>z.lex[w]===z.head);
  const fragments=z.quote.toLowerCase().split(boundary).filter(p=>p.includes(target.toLowerCase()));
  valid(fragments.length===1,'target-window');
  return Object.entries(z.lex).some(([s,v])=>v!==z.head && !z.body.includes(v) &&
      fragments[0].includes(s.toLowerCase()))?'flag':'clear';
}
function groupMap(x,y) {
  const map=new Map(), sizes={strong:0,weak:0};
  for(const g of y.filter(r=>r.kind==='context')){
    const z=x.find(a=>a.id===g.id);
    const cue=y.find(a=>a.group===g.group&&a.kind==='omission').missing;
    const pos=l=>z.quote.toLowerCase().indexOf(Object.keys(z.lex).find(s=>z.lex[s]===l).toLowerCase());
    const a=pos(cue), b=pos(z.head), text=z.quote.slice(Math.min(a,b),Math.max(a,b));
    valid(a>=0&&b>=0&&!/[.?!:]/.test(text),'delimiter');
    const label=text.includes(';')?'strong':'weak';
    map.set(g.group,label);sizes[label]++;
  }
  valid(map.size===12&&sizes.strong===6&&sizes.weak===6,'pair strata');
  return map;
}
function score(x,y,p,gSentence,gSegment) {
  validateMaterials(x,y);
  valid(p.input_sha256===INPUT&&Array.isArray(p.rows)&&same(x.map(z=>z.id),p.rows.map(r=>r.id)),'prediction-roster');
  const names=['parse','cue','sentence','segment','audit'], metrics={}, correct={}, actual={}, reference={}, pair=new Map();
  const partition=groupMap(x,y), strata={strong:{},weak:{},controls:{}};
  for(const k of names) {
    metrics[k]={detections:0,falseFlags:0,correctClears:0,missedClears:0,abstentions:0,invalidFlags:0,correct:0};
    correct[k]=[];
  }
  const errors={};
  let changed=0,confident=0;
  for(const z of x) {
    const g=y.find(k=>k.id===z.id), r=p.rows.find(k=>k.id===z.id), omitted=g.missing!==null;
    const v=verdict(z.body,z.head,z.facts), truth=verdict(g.faithful,z.head,z.facts);
    inc(actual,v);inc(reference,truth);
    if(v!==r.actual)inc(errors,'actualVerdict');
    if(v!==truth)changed++;
    if(omitted&&v==='yes')confident++;
    // validateMaterials checks the controlled singleton anchored rule grammar.
    if(r.parse!=='clear')inc(errors,'parseBaseline');
    const cue=Object.entries(z.lex).some(([s,l])=>z.quote.toLowerCase().includes(s.toLowerCase())&&
      ![...z.body,z.head].includes(l))?'flag':'clear';
    if(cue!==r.cue)inc(errors,'cueBaseline');
    if(r.audit!=='flag'&&r.witness!==null)inc(errors,'unexpectedWitness');
    for(const k of names){
      const a=k==='sentence'?windowCue(z,/[.?!]/):k==='segment'?windowCue(z,/[.?!;:]/):r[k], d=metrics[k];
      valid(['clear','flag'].includes(a)||(k==='audit'&&a==='abstain'),'output-label');
      const okProof=k!=='audit'||a!=='flag'||witnessOK(z,g,r.witness);
      if(!okProof)d.invalidFlags++;
      if(a==='flag'&&omitted&&okProof)d.detections++;
      if(a==='flag'&&!omitted)d.falseFlags++;
      if(a==='abstain')d.abstentions++;
      if(a==='clear')d[omitted?'missedClears':'correctClears']++;
      const hit=(omitted?a==='flag'&&okProof:a==='clear');
      correct[k].push(hit);
      const group=strata[partition.get(g.group)||'controls'];
      const counters=group[k]??={correct:0,detections:0,falseFlags:0,abstentions:0};
      if(hit)counters.correct++;
      if(omitted&&a==='flag'&&hit)counters.detections++;
      if(!omitted&&a==='flag')counters.falseFlags++;
      if(a==='abstain')counters.abstentions++;
      if(hit)d.correct++;
      if(k==='audit'&&['context','omission'].includes(g.kind)){
        if(!pair.has(g.group))pair.set(g.group,{});
        pair.get(g.group)[g.kind]=hit;
      }
    }
  }
  const paired={},pairOutcomes={};
  for(const b of ['parse','cue','sentence','segment']){
    let w=0,l=0;
    correct.audit.forEach((v,i)=>{if(v&&!correct[b][i])w++;if(!v&&correct[b][i])l++;});
    paired[b]=sign(w,l);
  }
  for(const o of pair.values())inc(pairOutcomes,o.omission?(o.context?'both':'omissionOnly'):(o.context?'contextOnly':'neither'));
  const a=metrics.audit, count=k=>metrics[k].detections+metrics[k].falseFlags;
  const windowCounts={sentence:count('sentence'),segment:count('segment')};
  if(windowCounts.sentence!==gSentence||windowCounts.segment!==gSegment)inc(errors,'baselineDisagreement');
  const pass=!Object.keys(errors).length&&a.detections>=9&&!a.falseFlags&&!a.invalidFlags&&
    a.correct>metrics.parse.correct&&a.correct>metrics.cue.correct&&a.correct>metrics.sentence.correct&&a.correct>metrics.segment.correct;
  return {pass,items:28,metrics,actual,reference,changed,confident,pairOutcomes,paired,windowCounts,strata,errors};
}
if(typeof require!=='undefined'&&require.main===module){
  try{
    const read=(path,hash)=>{
      const b=require('node:fs').readFileSync(path);
      valid(require('node:crypto').createHash('sha256').update(b).digest('hex')===hash,'digest');
      return JSON.parse(b.toString('utf8'));
    };
    const r=score(read(process.argv[2],INPUT),read(process.argv[3],KEY),read(process.argv[4],process.argv[5]),Number(process.argv[6]),Number(process.argv[7]));
    console.log(JSON.stringify(r,null,2));
    if(!r.pass)process.exitCode=1;
  }catch{console.error('STOP: private material, digest or schema problem');process.exitCode=2;}
}
