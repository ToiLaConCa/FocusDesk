// Music of FocusDesk. The tune was written for this app and is played by the code: no recording, no sample, no song of anybody else.
// AM.nhac('dem') starts the background tune softly and loops it, AM.nhac(null) lets it fade; AM.mucNhac = 0..1; AM.vao() is the opening tune.
// Approved by ear on 26/12/2026: notes, tempo and loudness stay as they are (sounds.js too). Names as in the approved source.
(()=>{
 const {N,am,gio,go,lua}=AM.CU,HZ=32000;
 // the tune, [beat, length, note] per bar: a step into the chord, a jump up, a small fall; then the same shape a fourth higher
 const HAT=[[[0,.5,71],[.5,1,72],[1.5,.5,79],[2,2,76]],[[0,.5,74],[.5,1,76],[1.5,.5,72],[2,2,69]],[[0,.5,76],[.5,1,77],[1.5,.5,84],[2,2,81]],[[0,1,79],[1,.5,74],[1.5,.5,76],[2,2,74]],
  [[0,.5,71],[.5,1,72],[1.5,.5,79],[2,2,76]],[[0,.5,74],[.5,1,76],[1.5,.5,81],[2,2,79]],[[0,.5,76],[.5,1,77],[1.5,.5,74],[2,1,69],[3,1,72]],[[0,3,71]],
  [[0,1,81],[1,.5,84],[1.5,.5,81],[2,1,77],[3,1,79]],[[0,1.5,79],[1.5,.5,76],[2,2,71]],[[0,1,77],[1,.5,81],[1.5,.5,77],[2,1,74],[3,1,76]],[[0,1.5,76],[1.5,.5,72],[2,2,69]],
  [[0,.5,69],[.5,.5,72],[1,1,77],[2,.5,76],[2.5,1.5,72]],[[0,1,74],[1,.5,79],[1.5,.5,77],[2,2,74]],[[0,.5,71],[.5,1,72],[1.5,.5,79],[2,2,76]],[[0,1.5,74]]];
 const C=[48,[60,64,67,71]],Am=[45,[60,64,67,69]],F=[41,[60,64,65,69]],G=[43,[59,62,65,67]],Dm=[50,[60,62,65,69]],Em=[52,[59,62,64,67]];
 const HOA=[C,Am,F,G,C,Am,Dm,G,F,Em,Dm,Am,F,G,C,G];
 // instruments that hold a note
 const giu=(c,o,t,g,a,s,r)=>{const e=c.createGain();e.gain.setValueAtTime(0,t);e.gain.linearRampToValueAtTime(g,t+a);e.gain.setValueAtTime(g,t+Math.max(a,s));e.gain.linearRampToValueAtTime(0,t+Math.max(a,s)+r);e.connect(o);return e};
 const nen=(c,o,t,m,s,g)=>{const l=c.createBiquadFilter();l.type='lowpass';l.frequency.value=950;l.connect(giu(c,o,t,g,.5,s,.7));for(const x of[-4,4]){const v=c.createOscillator();v.type='triangle';v.frequency.value=N(m);v.detune.value=x;v.connect(l);v.start(t);v.stop(t+s+.75)}};
 const tram=(c,o,t,m,s,g)=>{am(c,o,t,{k:'triangle',f:N(m),g,a:.012,d:s,loc:900});am(c,o,t,{f:N(m+12),g:g*.5,a:.012,d:s*.7})};
 const dien=(c,o,t,m,s,g)=>{const f=N(m),v=c.createOscillator(),w=c.createOscillator(),k=c.createGain(),e=c.createGain();v.frequency.value=f;w.frequency.value=f;k.gain.setValueAtTime(f*1.3,t);k.gain.exponentialRampToValueAtTime(f*.12,t+.5);w.connect(k);k.connect(v.frequency);e.gain.setValueAtTime(0,t);e.gain.linearRampToValueAtTime(g,t+.006);e.gain.exponentialRampToValueAtTime(.0005,t+s+.5);v.connect(e);e.connect(o);am(c,o,t,{f:f*4,g:g*.12,d:.07});for(const x of[v,w]){x.start(t);x.stop(t+s+.55)}};
 const gay=(c,o,t,m,g)=>{am(c,o,t,{k:'triangle',f:N(m),g,a:.003,d:.2,loc:2600});am(c,o,t,{f:N(m+12),g:g*.35,d:.09})};
 // four bars at a time: short pieces are written side by side, many times faster than the whole tune at once
 const doan=(p,f)=>{for(let k=0;k<4;k++)f(...HOA[p*4+k],p*4+k,k)};
 const BAN={
  dem:{nhip:66,choi(c,o,T,B,p){const lac=x=>x+(x%1?.11:0);doan(p,(b,H,i,k)=>{const t=T+k*4*B;H.forEach((m,j)=>dien(c,o,t+j*.014,m,2.2*B,.06));H.slice(1).forEach(m=>dien(c,o,t+lac(2.5)*B,m,1.1*B,.035));tram(c,o,t,b,1.8*B,.2);tram(c,o,t+lac(2.5)*B,b,1*B,.13);[0,2.5].forEach(x=>am(c,o,t+lac(x)*B,{f:105,f2:48,g:.24,a:.002,d:.17}));[1,3].forEach(x=>gio(c,o,t+x*B,{f:1900,q:.6,g:.09,a:.004,d:.1}));for(let x=.5;x<4;x++)gio(c,o,t+lac(x)*B,{k:'highpass',f:7000,g:.022,a:.003,d:.03});HAT[i].forEach(([x,d,m])=>dien(c,o,t+lac(x)*B,m,.4+d*B*.8,.12))});lua(c,o,T,16*B-.2,.05)}},
 /* the waiting loop of the opening: the flame sleeps, the beat keeps going */
  cho:{nhip:92,choi(c,o,T,B,p){doan(p,(b,H,i,k)=>{const t=T+k*4*B;[[0,b],[1.5,b+7],[2.5,b]].forEach(([x,m])=>tram(c,o,t+x*B,m,.6*B,.2));[0,2,2.5].forEach(x=>am(c,o,t+x*B,{f:112,f2:50,g:.22,a:.002,d:.15}));[1,3].forEach(x=>gio(c,o,t+x*B,{f:2400,q:1.5,g:.13,a:.002,d:.07}));for(let x=.5;x<4;x++)gio(c,o,t+x*B,{k:'highpass',f:7000,g:.03,a:.003,d:.03});[0,2,1,3,2,1,3,2].forEach((n,j)=>gay(c,o,t+j*.5*B,H[n]+12,j%2?.045:.075));i%4>1&&HAT[i].forEach(([x,d,m])=>dien(c,o,t+x*B,m,.4+d*B*.7,.09))})}},
 };
 // the opening: the flame catches, the same tune climbs twice and lands on a wide chord
 const vao=(c,ra,t)=>{const o=c.createGain();o.gain.value=.46;o.connect(ra);AM.keu(c,ra,t,'luaben');const B=.46,T=t+.75;[[0,C],[1,F]].forEach(([i,[b,H]])=>{const u=T+i*4*B;H.forEach(m=>nen(c,o,u,m,4*B-.2,.06));tram(c,o,u,b,1.6*B,.26);HAT[i?2:0].forEach(([x,d,m])=>{go(c,o,u+x*B,m,.3,.5+d*.3);go(c,o,u+x*B,m-12,.1,.4)})});
  const u=T+8*B;[[0,79],[.5,74],[1,76],[1.5,79]].forEach(([x,m])=>go(c,o,u+x*B,m,.3,.4));[59,62,67].forEach(m=>nen(c,o,u,m,1.8*B,.06));tram(c,o,u,43,1.7*B,.26);
  const z=u+2*B;[60,64,67,72,76,79,84].forEach((m,i)=>go(c,o,z+i*.022,m,.2,1.6));[60,67,71,76].forEach(m=>nen(c,o,z,m,1.6,.06));tram(c,o,z,48,1.8,.28);[84,88,91,96].forEach((m,i)=>am(c,o,z+.25+i*.09,{f:N(m),g:.06,d:.7}))};
 // a small room around the music, made of fading noise
 const phong=(c,o)=>{const n=c.sampleRate*1.7|0,b=c.createBuffer(2,n,c.sampleRate);for(let k=0;k<2;k++){const x=b.getChannelData(k);let y=0;for(let i=0;i<n;i++){y+=.35*((Math.random()*2-1)-y);x[i]=y*Math.exp(-4.2*i/n)}}const v=c.createConvolver(),w=c.createGain(),i=c.createGain();v.buffer=b;w.gain.value=.22;i.connect(o);i.connect(v);v.connect(w);w.connect(o);return i};
 // written once into memory, then looped by the sound card: no timers, next to no work while studying. The tail is folded into the start, so the seam is silent
 const DUOI=3,kho={};
 // each piece is one short job and the page gets its turn in between, so no frame waits for the music
 const nghi=()=>new Promise(r=>setTimeout(r));
 const ghi=k=>kho[k]??=(async()=>{const B=60/BAN[k].nhip,D=Math.round(16*B*HZ),L=D*4,b=new AudioBuffer({numberOfChannels:2,length:L,sampleRate:HZ}),W=1<<18,R=[],X=[];let s=0;
  for(let p=0;p<4;p++){const c=new OfflineAudioContext(2,D+DUOI*HZ,HZ);await nghi();const o=phong(c,c.destination);await nghi();BAN[k].choi(c,o,0,B,p);R.push(c.startRendering());await nghi()}
  const T=await Promise.all(R);
  for(let n=0;n<2;n++){const y=new Float32Array(L);for(let p=0;p<4;p++){const x=T[p].getChannelData(n);for(let i=0;i<x.length;){for(const e=Math.min(x.length,i+W);i<e;i++)y[(p*D+i)%L]+=x[i];await nghi()}}for(let i=0;i<L;){for(const e=Math.min(L,i+W);i<e;i++)s+=y[i]*y[i];await nghi()}X.push(y)}
  const he=.05/Math.sqrt(s/2/L);
  for(let n=0;n<2;n++){const y=X[n];for(let i=0;i<L;){for(const e=Math.min(L,i+W);i<e;i++)y[i]*=he;await nghi()}b.copyToChannel(y,n);await nghi()}return b})();
 let g,nho,dang,hien=null,lan=0;AM.mucNhac=.5;AM.tatNhac=false;
 const muc=()=>AM.tatNhac||AM.tat?0:AM.mucNhac*1.2;
 const dat=(v,s)=>{const c=AM.may();if(!g){g=c.createGain();nho=c.createGain();g.gain.value=0;g.connect(nho);nho.connect(c.destination)}g.gain.cancelScheduledValues(c.currentTime);g.gain.setTargetAtTime(v,c.currentTime,s/3)};
 Object.assign(AM,{BAN,ghi,vaoGhi:vao,
  async nhac(k,s=1.6){const m=++lan;if(!k){hien=null;if(dang){dat(0,.6);dang.stop(AM.may().currentTime+1.2);dang=null}return}if(hien===k&&dang)return dat(muc(),.4);const c=AM.may();c.state!=='running'&&await c.resume();const b=await ghi(k);if(m!==lan)return;dang?.stop();dat(muc(),s);dang=c.createBufferSource();dang.buffer=b;dang.loop=true;dang.connect(g);dang.start();hien=k},
  // the sound of the opening film: one note for each letter the flame lands on. T = when, in ms; dive = when it drops into the bowl
  phim(T,dive){const c=AM.may(),v=AM.day(c,AM.muc),o=v.vao,t=c.currentTime+.02,s=x=>t+x/1000;AM.dayPhim=v.g;gio(c,o,s(480),{f:500,f2:1900,q:.8,g:.35,a:.3,d:.25});
   T.forEach((x,i)=>{const m=[72,74,76,79,81,84,83,86,88][i];go(c,o,s(x),m,.3,.4);go(c,o,s(x),m-12,.1,.3);lua(c,o,s(x),.09,.5)});[76,79].forEach(m=>go(c,o,s(T[8]),m,.12,.6));
   am(c,o,s(T[8]+100),{f:N(76),f2:N(91),g:.07,a:.22,d:.2});am(c,o,s(T[8]+470),{f:N(91),f2:N(64),g:.09,a:.08,d:.4});
   AM.keu(c,o,s(dive-160),'luaben');[60,64,67,71,76,79].forEach((m,i)=>go(c,o,s(dive+i*14),m,.18,1.1));tram(c,o,s(dive),48,1.1,.26);go(c,o,s(dive+430),79,.2,.3);go(c,o,s(dive+800),83,.2,.4);
   for(const x of[0,.06]){am(c,o,s(dive+1180)+x,{k:'triangle',f:N(64),f2:N(71),g:.1,a:.26,d:.1,loc:1300});am(c,o,s(dive+1500)+x,{k:'triangle',f:N(71),f2:N(55),g:.11,a:.04,d:.42,loc:1300})}
   gio(c,o,s(dive+1900),{f:2600,f2:600,q:.7,g:.4,a:.01,d:.3});[76,72,67].forEach((m,i)=>go(c,o,s(dive+1950+i*210),m,.15,.7));nen(c,o,s(dive+1950),60,.9,.05);nen(c,o,s(dive+1950),67,.9,.05)},
  phimTat(){const g=AM.dayPhim;g&&g.gain.setTargetAtTime(0,AM.may().currentTime,.06);AM.dayPhim=null},
  chinhNhac(){hien&&dat(muc(),.15)},
  // the music steps back while another sound plays
  nhuong(){if(!nho||!dang)return;const p=nho.gain,t=AM.may().currentTime;p.cancelScheduledValues(t);p.setTargetAtTime(.4,t,.03);p.setTargetAtTime(1,t+.55,.35)},
  vao(){if(AM.tat)return;const c=AM.may(),f=()=>{const v=AM.day(c,AM.muc);vao(c,v.vao,c.currentTime+.05)};c.state==='running'?f():c.resume().then(f)},
  dungNhac(){dang?.stop();dang=g=nho=null;hien=null;lan++}});
})();
