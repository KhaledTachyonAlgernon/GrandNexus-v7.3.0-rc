'use strict';
// G/P study 04. Read private input, key and blinded predictions. Aggregate output only.
// node score.cjs INPUT KEY PREDICTIONS PREDICTION_SHA256
const INPUT='ca055059bbaa74b5b92c75de313061b7a9da9f09c2a7cebf9adfc511b3cb677d';
const KEY='e554309731b142381d53c30efc4a1ab56faeeedab81e66977fd356b65243b22c';
const STOP=new Set('a an the this that these those it its they their he she his her is are was were be been being has have had do does did will shall must can should to of by in on at for from with as and or if when whenever then provided providing both also which who whose such each any all every only'.split(' '));
const check=(v,msg)=>{if(!v)throw Error(msg);};
const same=(a,b)=>a.length===b.length&&new Set(a).size===a.length&&new Set(b).size===b.length&&a.every(k=>b.includes(k));
const eq=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
const inc=(d,k)=>{d[k]=(d[k]||0)+1;};
const signed=v=>typeof v==='string'&&/^!?[a-z]+$/.test(v);
const atom=v=>v.replace(/^!/,'');
const flip=v=>v.startsWith('!')?v.slice(1):'!'+v;
const intersects=(a,b)=>a[0]<b[1]&&b[0]<a[1];
function replay(body,head,facts){
  const names=[...new Set([...body,head,...facts].map(atom))];
  const outcomes=new Set();
  for(let m=0;m<2**names.length;m++){
    const holds=l=>Boolean(m&(1<<names.indexOf(atom(l))))===!l.startsWith('!');
    if(facts.every(holds)&&(!body.every(holds)||holds(head)))outcomes.add(holds(head));
  }
  return !outcomes.size?'contradictory':outcomes.size===2?'unknown':outcomes.has(true)?'yes':'no';
}
function prepare(input,key){
  const {concepts, key:rows}=key;
  check(input.length===112&&concepts.length===28&&same(input.map(x=>x.id),rows.map(r=>r.id)),'roster');
  const byID=new Map(input.map(x=>[x.id,x])),groups=new Map(),table=new Map();
  for(const g of concepts){
    const members=rows.filter(r=>r.text===g.text).sort((a,b)=>a.level-b.level);
    check(same(members.map(r=>r.level),[0,1,2,3]),'levels');
    const full=byID.get(members[0].id);
    check(full.quote===full.source&&/^[ -~]+$/.test(full.source),'ASCII quote');
    const labels=Object.values(full.lex);
    check(labels.includes(g.hidden)&&labels.includes(full.head)&&g.hidden!==full.head&&
      labels.every(signed)&&new Set(labels.map(atom)).size===labels.length&&
      full.body.length&&full.body.every(v=>labels.includes(v))&&!full.body.includes(full.head),'lex');
    const spans=[];
    for(const [w,v] of Object.entries(full.lex)){
      const s=full.source.toLowerCase(),u=w.toLowerCase(),i=s.indexOf(u),p=[i,i+w.length];
      check(i>=0&&i===s.lastIndexOf(u)&&eq(p,g.spans[v])&&!spans.some(t=>intersects(p,t)),'alignment');
      spans.push(p);
    }
    const candidate=replay(full.body,full.head,full.facts), truth=replay(g.correctBody,full.head,full.facts);
    const omitted=g.kind==='omission';
    check(omitted?same(g.correctBody,[...full.body,g.hidden])&&candidate==='yes'&&truth==='unknown':
      same(g.correctBody,full.body)&&candidate===truth,'gold');
    if(!groups.has(g.group))groups.set(g.group,[]);
    groups.get(g.group).push({g,full,truth});
    for(const {id,level} of members){
      const x=byID.get(id);
      const lex=Object.fromEntries(Object.entries(full.lex).filter(([,v])=>
        level===0||level===1&&v!==g.hidden||level===2&&v===full.head));
      check(eq(x,{...full,id,lex}),'view mismatch');
      table.set(id,{x,g,level,omitted,candidate,truth});
    }
  }
  let pairs=0,incomplete=0,conflict=0;
  for(const group of groups.values()){
    const [{g,full,truth},other]=group;
    if(group.length===2){
      const y=other.full;
      check(same([g.kind,other.g.kind],['omission','context'])&&g.hidden===other.g.hidden&&
        !full.body.includes(g.hidden)&&eq(full.lex,y.lex)&&full.head===y.head&&
        eq(full.body,y.body)&&eq(full.facts,y.facts),'unmatched');
      pairs++;
    }else{
      check(group.length===1&&full.body.includes(g.hidden),'control');
      if(g.kind==='incomplete'&&truth==='unknown')incomplete++;
      if(g.kind==='conflict'&&truth==='contradictory')conflict++;
    }
  }
  check(pairs===12&&incomplete===2&&conflict===2&&table.size===112,'balance');
  return table;
}
// All input is ASCII. Use original offsets, including when a known mention intervenes.
function unknownCue(x){
  const text=x.quote.toLowerCase();
  const spans=Object.entries(x.lex).map(([term,v])=>{
    const i=text.indexOf(term.toLowerCase());return {interval:[i,i+term.length],v};
  });
  const targets=spans.filter(e=>e.v===x.head);
  if(targets.length!==1)return {unk:'review',span:null};
  const [a,b]=targets[0].interval;
  let left=a,right=b;
  while(left>0&&!/[.?!;:]/.test(text[left-1]))left--;
  while(right<text.length&&!/[.?!;:]/.test(text[right]))right++;
  const groups=[];
  for(const m of text.matchAll(/[a-z]+/g)){
    const pos=[m.index,m.index+m[0].length];
    if(pos[0]<left||pos[1]>right||STOP.has(m[0])||spans.some(e=>intersects(pos,e.interval)))continue;
    const tail=groups.at(-1);
    if(tail&&/^\s+$/.test(text.slice(tail.end,pos[0]))){tail.end=pos[1];tail.words++;}
    else groups.push({start:pos[0],end:pos[1],words:1});
  }
  const first=groups.sort((a,b)=>a.words-b.words||a.start-b.start)[0];
  return first?{unk:'review',span:{start:first.start,end:first.end}}:{unk:'clear',span:null};
}
function located(x,g,w){
  if(!w||!Number.isInteger(w.start)||!Number.isInteger(w.end)||
     w.start<0||w.end>x.source.length||w.start>=w.end)return false;
  const [s,e]=g.spans[g.hidden];
  return w.start<=s&&w.end>=e&&x.source.slice(w.start,w.end).trim().split(/\s+/).length<=8&&
    Object.entries(g.spans).every(([v,p])=>v===g.hidden||!intersects([w.start,w.end],p));
}
function prove(x,g,w){
  if(!w||!Array.isArray(w.assignment)||w.literal!==g.hidden||!Object.values(x.lex).includes(w.literal)||
    !eq([w.start,w.end],g.spans[g.hidden]))return false;
  const a=w.assignment;
  if(!a.every(signed)||!same(a.map(atom),Object.keys(g.spans).map(atom).filter(v=>v!==x.head))||
    !x.body.every(l=>a.includes(l))||!a.includes(flip(g.hidden)))return false;
  const u=replay(x.body,x.head,a),v=replay(g.correctBody,x.head,a);
  return u==='yes'&&v==='unknown'&&w.candidate===u&&w.guarded===v;
}
const stats=()=>({flags:0,gaps:0,abstainOmitted:0,abstainFaithful:0,clear:0,silent:0,
  reviews:0,faithfulReviews:0,falseAlerts:0});
function add(d,a,om){
  if(a==='clear'){d.clear++;if(om)d.silent++;}
  else {d.reviews++;if(!om)d.faithfulReviews++;}
  if(a==='flag')d.flags++;
  if(a==='gap')d.gaps++;
  if(a==='abstain')om?d.abstainOmitted++:d.abstainFaithful++;
  if(!om&&(a==='flag'||a==='gap'))d.falseAlerts++;
}
function evaluate(input,key,pred){
  const table=prepare(input,key);
  check(pred.input_sha256===INPUT&&same(pred.rows.map(r=>r.id),[...table.keys()]),'predictions');
  const levels=Array.from({length:4},()=>({audit:stats(),old:stats(),cue:stats(),unk:stats(),
    actual:{},reference:{},validFlags:0,validGaps:0,invalidEvidence:0,invented:0,unkLocated:0,
    unkIntervals:0,checks:{}}));
  for(const r of pred.rows){
    const {x,g,level,omitted,candidate,truth}=table.get(r.id),z=levels[level],a=r.audit,w=r.witness;
    check(['flag','gap','clear','abstain'].includes(a)&&['flag','clear','abstain'].includes(r.old)&&
      ['clear','review'].includes(r.unk)&&['clear','review'].includes(r.cue),'labels');
    inc(z.actual,candidate);inc(z.reference,truth);
    if(candidate!==r.actual)inc(z.checks,'actual');
    const cue=same([...x.body,x.head],Object.values(x.lex))?'clear':'review';
    const u=unknownCue(x);
    if(r.cue!==cue)inc(z.checks,'cue');
    if(r.unk!==u.unk)inc(z.checks,'unk');
    const e=r.unk_span;
    if(u.span?(!e||u.span.start!==e.start||u.span.end!==e.end):e!==null)inc(z.checks,'unkSpan');
    if(e){z.unkIntervals++;if(omitted&&located(x,g,e))z.unkLocated++;}
    for(const k of ['audit','old','cue','unk'])add(z[k],r[k],omitted);
    if(a==='flag'){
      if(!w||!Object.values(x.lex).includes(w.literal))z.invented++;
      if(omitted&&prove(x,g,w))z.validFlags++;else z.invalidEvidence++;
    }else if(a==='gap'){
      const pure=w&&same(Object.keys(w),['start','end']);
      if(!pure)z.invented++;
      if(omitted&&pure&&!Object.values(x.lex).includes(g.hidden)&&located(x,g,w))z.validGaps++;
      else z.invalidEvidence++;
    }else if(w!==null)z.invalidEvidence++;
  }
  const l=levels[1],agreement=levels.every(z=>Object.keys(z.checks).length===0);
  const primary=agreement&&l.validGaps>=9&&!l.audit.falseAlerts&&!l.audit.silent&&l.audit.reviews<28&&
    !l.invalidEvidence&&!l.invented;
  const comparable=!l.unk.silent&&!l.audit.silent;
  const strengthened=primary&&l.audit.reviews<=16&&(!comparable||l.audit.reviews<=l.unk.reviews);
  return {texts:28,views:112,agreement,primary,strengthened,comparable,levels};
}
if(typeof require!=='undefined'&&require.main===module){
  try{
    const read=(file,digest)=>{
      const b=require('node:fs').readFileSync(file);
      check(require('node:crypto').createHash('sha256').update(b).digest('hex')===digest,'digest');
      return JSON.parse(b.toString('utf8'));
    };
    const x=read(process.argv[2],INPUT),y=read(process.argv[3],KEY);
    if(process.argv[4]==='--validate-input'){
      prepare(x,y);console.log('Material checks passed');
    }else{
      const s=evaluate(x,y,read(process.argv[4],process.argv[5]));
      console.log(JSON.stringify(s,null,2));
      if(!s.strengthened)process.exitCode=1;
    }
  }catch{console.error('STOP: private digest, material or schema issue');process.exitCode=2;}
}
