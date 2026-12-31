// The flame's own voice, made by the code like every other sound. It says no words: one short sound for each written word, rising and falling with that word's tone mark.
// AM.loi(text, face)  a sentence;  AM.dap(k)  an answer to a touch: vui wow buon nghi lac ha nhai nuot phu.  Load after am.js and nhac.js.
(()=>{
 const {am,gio,go,lua}=AM.CU,S=[0,2,4,7,9],bac=i=>S[((i%5)+5)%5]+12*Math.floor(i/5);
 const GOC=67;
 // the wooden voice Fish chose: note m, sliding by s (a second bar), length d, loudness g; about 5 dB under a right answer
 const v=(c,o,t,m,{s=0,d=.09,g=1}={})=>{g*=.95;go(c,o,t,m+5,g*.3,Math.max(.1,d));if(Math.abs(s)>2)go(c,o,t+Math.min(.075,d*.6),m+5+s,g*.24,Math.max(.12,d))};
 // how a face changes the voice: higher or lower, slower, louder
 const SAC={happy:[2,.94,1.08],wow:[4,.92,1.12],sad:[-3,1.3,.8],think:[-1,1.18,.85],sleep:[-4,1.45,.55],yawn:[-4,1.4,.6]};
 const DAU=[['\u0301',1,5],['\u0300',-2,-3],['\u0309',0,-4],['\u0303',2,4],['\u0323',-3,-2]];                // tone mark: where it starts, where it slides
 const cau=(c,o,t,chu,mat)=>{const[len,cham,to]=SAC[mat]||[0,1,1],hoi=/\?\s*$/.test(chu);let W=chu.split(/\s+/).filter(w=>/[\p{L}\d]/u.test(w)),x=[...chu].reduce((n,k)=>(n*31+k.codePointAt(0))%2147483647,7),b=1;W.length>12&&(W=[...W.slice(0,11),W.at(-1)]);
  W.forEach((w,i)=>{const cuoi=i===W.length-1,k=w.normalize('NFD').toLowerCase(),d=DAU.find(q=>k.includes(q[0]));x=x*16807%2147483647;b=Math.max(-1,Math.min(3,b+[-1,1,1,-2,2][x%5]));
   const m=GOC+len+bac(cuoi?hoi?3:0:b)+(d?d[1]:0),s=cuoi&&hoi?5:d?d[2]:0;v(c,o,t,m,{s,g:to*(i&&!cuoi?.88:1),d:(cuoi?.15:d?.095:.075)*cham});t+=(.108+(/[,.!?…:]$/.test(w)?.11:0))*cham})};
 const crac=(c,o,t,g)=>{for(let i=0;i<4;i++)gio(c,o,t+i*.021,{f:1300+Math.random()*1900,q:2.5,g:g*(.7+Math.random()*.5),a:.001,d:.024})};
 // answers to a touch; each returns how long it takes, a sentence waits for it
 const DAP={
  vui:(c,o,t,n=0)=>{const k=n>3?5:3;for(let i=0;i<k;i++)v(c,o,t+i*.085,GOC+5+n*2+(i%2?3:0)+i,{s:2,d:.055,g:1.25});return k*.085+.06},
  wow:(c,o,t)=>(v(c,o,t,GOC+2,{s:10,d:.24,g:1.1}),.34),
  buon:(c,o,t)=>(v(c,o,t,GOC+2,{s:-3,d:.16,g:.8}),v(c,o,t+.2,GOC-2,{s:-5,d:.28,g:.75}),.56),
  nghi:(c,o,t)=>(v(c,o,t,GOC-3,{s:4,d:.2,g:1.05}),.3),
  lac:(c,o,t)=>(v(c,o,t,GOC,{s:-2,d:.08}),v(c,o,t+.13,GOC-3,{s:-3,d:.11}),.3),
  ha:(c,o,t)=>(v(c,o,t,GOC+3,{s:3,d:.2,g:1.1}),.28),
  nhai:(c,o,t)=>(crac(c,o,t,.8),v(c,o,t+.03,GOC-2,{s:2,d:.05,g:.5}),.16),
  nuot:(c,o,t)=>(crac(c,o,t,.5),am(c,o,t+.07,{f:760,f2:300,g:.42,a:.005,d:.09}),am(c,o,t+.18,{f:340,f2:900,g:.34,a:.005,d:.08}),.3),
  phu:(c,o,t)=>(gio(c,o,t,{f:700,f2:3000,q:.9,g:.95,a:.05,d:.16}),lua(c,o,t+.12,.2,.35),.32)};
 const HANG=['vui','ha','nghi','wow','buon','nhai','nuot','lac','phu'];      // two at the same moment: the later one in this row is heard
 let truoc,khac=-1e9,ch={},hen=0,lien=0,cham=0;
 AM.DAP=DAP;
 // one voice only: what it was still saying fades away
 const im=()=>{if(!truoc)return;const g=truoc.gain,t=AM.may().currentTime;g.cancelScheduledValues(t);g.setTargetAtTime(0,t,.018);truoc=null};
 AM.KEU.lua=(c,o,t,{dap,n,chu,mat,tre=0})=>{const e=c.createGain();e.connect(o);truoc=e;t+=tre;if(dap)t+=DAP[dap](c,e,t,n);if(chu)cau(c,e,t,chu,mat)};
 // every other sound goes first: the flame stops for it, answers no touch, and speaks after it
 const phat=AM.phat;AM.phat=(k,n)=>{if(k!=='lua'){khac=performance.now();truoc&&im()}phat(k,n)};
 const ra=()=>{hen=0;const {dap,n,chu,mat}=ch,ban=performance.now()-khac<420;ch={};if(AM.tat||ban&&!chu)return;if(navigator.userActivation&&!navigator.userActivation.hasBeenActive&&AM.may().state!=='running')return;truoc&&im();phat('lua',{dap:ban?null:dap,n,chu,mat,tre:ban?.42:0})};
 const xep=x=>{Object.assign(ch,x);hen||=setTimeout(ra,30)};         // a face and a sentence asked for at once become one: "hi hi", then the words
 AM.loi=(chu,mat='idle')=>xep({chu,mat});
 AM.dap=k=>{if(!DAP[k]||HANG.indexOf(k)<HANG.indexOf(ch.dap))return;const t=performance.now();lien=k==='vui'&&t-cham<900?Math.min(5,lien+1):0;cham=t;xep({dap:k,n:lien})};
 AM.imLua=im;
})();
