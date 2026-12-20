'use strict';
// Descriptive subtotal required by #330. Join existing level, class, ID and reason only.
// Added after the score. No input text file, reader, scoring function or gate is used.
// node l2.cjs PRIVATE_KEY FROZEN_PREDICTIONS
const fs=require('node:fs');
const crypto=require('node:crypto');
function load(path,sha) {
  const b=fs.readFileSync(path);
  if(crypto.createHash('sha256').update(b).digest('hex')!==sha)throw Error('digest');
  return JSON.parse(b.toString('utf8'));
}
try{
  const {key,concepts}=load(process.argv[2],'e554309731b142381d53c30efc4a1ab56faeeedab81e66977fd356b65243b22c');
  const {rows}=load(process.argv[3],'9cdbe9c22f92d6835df3d38efa18e10973da3c245d1b09de939cc08ae147fc72');
  const omitted=new Map(concepts.map(({text,kind})=>[text,kind==='omission']));
  const reasons=new Map(rows.map(({id,reason})=>[id,reason]));
  const l2=key.filter(k=>k.level===2);
  if(omitted.size!==28||reasons.size!==112||l2.length!==28||
     new Set(l2.map(k=>k.text)).size!==28||new Set(l2.map(k=>k.id)).size!==28)throw Error('shape');
  const out={omissions:{count:0,excess:0},faithful:{count:0,excess:0}};
  for(const {text,id} of l2){
    if(!omitted.has(text)||!reasons.has(id))throw Error('join');
    const g=omitted.get(text)?out.omissions:out.faithful;
    g.count++;
    if(reasons.get(id)==='excess')g.excess++;
  }
  if(out.omissions.count!==12||out.faithful.count!==16)throw Error('balance');
  console.log(JSON.stringify({level:2,descriptiveOnly:true,...out},null,2));
}catch{console.error('STOP: private digest or join issue');process.exitCode=2;}
