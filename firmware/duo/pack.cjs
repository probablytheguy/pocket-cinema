const fs=require('fs')
let out=[], offsets=[]
for(let p of ['hello/hello','pocket/peace']){
let all=Buffer.from(fs.readFileSync(p+'.lbm','utf8').trim().split(',').slice(2,-1).map(Number))
if(all.length!==12288)throw Error()
for(let f=0;f<12;f++){
offsets.push(out.length)
let a=all.subarray(f*1024,f*1024+1024)
for(let k=0;k<1024;k+=128){
let i=k,lit=[]
function flush(){if(lit.length)out.push(lit.length-1,...lit);lit=[]}
while(i<k+128){
let n=1;while(i+n<k+128&&a[i+n]===a[i])n++
if(n>=3){flush();out.push(n+127,a[i]);i+=n}
else lit.push(a[i++])
}flush()
}
}}
console.log(out.length)
fs.writeFileSync('pocket_duo.inc','static const uint16_t duoOffsets[] = {'+offsets.join(',')+'};\nstatic const uint8_t duoData[] = {'+out.map((v,i)=>(i%24?'':'\n')+v+',').join('')+'\n};\n')
