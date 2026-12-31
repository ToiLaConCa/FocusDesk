// Every sound of FocusDesk, made by the code: no sound files, no licence to carry, works offline.
// AM.phat(name, n)  plays one;  AM.muc = 0..1 volume;  AM.tat = true silences everything.
const AM=(()=>{
 const N=(m)=>440*2**((m-69)/12);                      // midi note to Hz
 let nhieu;                                            // one second of noise, made once per context
 const on=c=>{if(nhieu?.c===c)return nhieu.b;const b=c.createBuffer(1,c.sampleRate,c.sampleRate),d=b.getChannelData(0);for(let i=0;i<d.length;i++)d[i]=Math.random()*2-1;nhieu={c,b};return b};
 const bao=(c,o,t,g,a,d)=>{const e=c.createGain();e.gain.setValueAtTime(0,t);e.gain.linearRampToValueAtTime(g,t+a);e.gain.exponentialRampToValueAtTime(.0004,t+a+d);e.gain.linearRampToValueAtTime(0,t+a+d+.01);e.connect(o);return e};
 // a tone that may slide, and a breath of filtered noise
 const am=(c,o,t,{k='sine',f,f2=f,g=.3,a=.004,d=.2,loc})=>{const s=c.createOscillator();s.type=k;s.frequency.setValueAtTime(f,t);f2!==f&&s.frequency.exponentialRampToValueAtTime(f2,t+a+d);let e=bao(c,o,t,g,a,d);if(loc){const l=c.createBiquadFilter();l.type='lowpass';l.frequency.value=loc;l.connect(e);e=l}s.connect(e);s.start(t);s.stop(t+a+d+.02)};
 const gio=(c,o,t,{k='bandpass',f,f2=f,q=1,g=.3,a=.004,d=.1})=>{const s=c.createBufferSource(),l=c.createBiquadFilter();s.buffer=on(c);s.loop=true;l.type=k;l.Q.value=q;l.frequency.setValueAtTime(f,t);l.frequency.exponentialRampToValueAtTime(f2,t+a+d);s.connect(l);l.connect(bao(c,o,t,g,a,d));s.start(t,Math.random()*.9);s.stop(t+a+d+.02)};
 // the app's own instrument: a wooden bar, warm and short
 const go=(c,o,t,m,g=.3,d=.34)=>{const f=N(m);am(c,o,t,{f,g,d});am(c,o,t,{f:f*4,g:g*.22,d:d*.28});am(c,o,t,{f:f*9.2,g:g*.06,d:.03});gio(c,o,t,{f:2600,g:g*.16,d:.012})};
 const dam=(c,o,t,g=.7,f=150,d=.24)=>{am(c,o,t,{f,f2:42,g,a:.002,d});gio(c,o,t,{k:'lowpass',f:2200,f2:300,g:g*.55,a:.001,d:d*.4})};
 const lua=(c,o,t,d,g=.1)=>{for(let x=0;x<d;x+=.03+Math.random()*.09)gio(c,o,t+x,{f:1400+Math.random()*3200,q:4,g:g*(.4+Math.random()),a:.001,d:.012+Math.random()*.02})};
 const THANG=[0,2,4,7,9,12,14,16,19];                  // five-note scale: any run of right answers sounds good
 const KEU={
  lat:(c,o,t)=>{gio(c,o,t,{f:1500,f2:5200,q:.9,g:.32,a:.018,d:.07});gio(c,o,t+.085,{f:2400,q:2,g:.3,a:.001,d:.02})},
  dung:(c,o,t,n=0)=>{const b=72+THANG[Math.min(n,8)];go(c,o,t,b,.34);go(c,o,t+.085,b+7,.38,.42)},
  sai:(c,o,t)=>{am(c,o,t,{k:'triangle',f:N(55),f2:N(53),g:.42,a:.008,d:.2,loc:700});am(c,o,t+.15,{k:'triangle',f:N(51),f2:N(48),g:.42,a:.008,d:.3,loc:600});gio(c,o,t,{k:'lowpass',f:500,g:.12,d:.05})},
  xong:(c,o,t)=>{[67,72,76].forEach((m,i)=>go(c,o,t+i*.1,m,.32));[72,76,79,84].forEach(m=>go(c,o,t+.34,m,.2,.9))},
  cap:(c,o,t)=>{[60,64,67,72,76,79,84].forEach((m,i)=>go(c,o,t+i*.055,m,.24+i*.012,.3));[84,88,91].forEach((m,i)=>go(c,o,t+.46+i*.02,m,.2,1));for(let i=0;i<9;i++)am(c,o,t+.5+i*.06,{f:N(96+THANG[i%5]),g:.05,d:.2})},
  dem:(c,o,t)=>{am(c,o,t,{f:1050,f2:820,g:.36,a:.001,d:.045});gio(c,o,t,{f:3000,g:.1,a:.001,d:.012})},
  danh:(c,o,t)=>{gio(c,o,t,{f:700,f2:3800,q:1.2,g:.34,a:.09,d:.05});dam(c,o,t+.13,.75);gio(c,o,t+.13,{f:3200,f2:900,q:.7,g:.35,a:.001,d:.09})},
  boss:(c,o,t)=>{am(c,o,t,{k:'sawtooth',f:92,f2:58,g:.34,a:.07,d:.34,loc:480});am(c,o,t,{k:'sawtooth',f:97,f2:55,g:.26,a:.07,d:.34,loc:420});gio(c,o,t+.16,{f:1600,f2:500,g:.3,a:.08,d:.08});dam(c,o,t+.3,.8,120,.32)},
  ketlieu:(c,o,t)=>{gio(c,o,t,{f:300,f2:5200,q:1.1,g:.36,a:.5,d:.06});am(c,o,t,{k:'triangle',f:110,f2:520,g:.12,a:.46,d:.08,loc:1600});const h=t+.68;dam(c,o,h,1,190,.6);gio(c,o,h,{f:4200,f2:500,q:.5,g:.55,a:.001,d:.34});[79,84,91].forEach((m,i)=>am(c,o,h+.02,{f:N(m)*1.003,g:.075,d:1.1-i*.2}));lua(c,o,h+.15,.7,.12)},
  thang:(c,o,t)=>{[[0,67],[.13,67],[.26,67],[.39,72],[.66,70],[.79,74]].forEach(([x,m])=>{go(c,o,t+x,m,.32,.3);am(c,o,t+x,{k:'triangle',f:N(m-12),g:.16,a:.01,d:.2,loc:1800})});const h=t+1;[60,67,72,76,79,84].forEach(m=>{go(c,o,h,m,.18,1.3);am(c,o,h,{k:'triangle',f:N(m-12),g:.06,a:.02,d:1.1,loc:1500})});dam(c,o,h,.45,110,.3)},
  thua:(c,o,t)=>{[[0,67],[.24,64],[.48,60]].forEach(([x,m])=>go(c,o,t+x,m,.3,.45));[55,62,67].forEach(m=>am(c,o,t+.8,{k:'triangle',f:N(m),g:.12,a:.05,d:1.1,loc:900}))},
  // a match is struck, the flame catches, the wood crackles: all above 400 Hz, so a laptop speaker plays it
  luaben:(c,o,t)=>{gio(c,o,t,{f:3200,f2:5200,q:.8,g:.55,a:.02,d:.13});gio(c,o,t+.16,{f:520,f2:2100,q:.6,g:1.5,a:.09,d:.62});gio(c,o,t+.2,{f:1100,f2:500,q:.8,g:.7,a:.05,d:.9});am(c,o,t+.16,{f:92,f2:170,g:.3,a:.1,d:.4});lua(c,o,t+.4,1.5,1.1)},
 };
 const VUA={luaben:.72,lat:3.4,dem:3,danh:.8,boss:.75,ketlieu:.5,thang:.5,xong:.8};      // evens out the loudness, checked by do.py
 let ctx,ra;const P={muc:.6,tat:false,KEU,CU:{N,on,am,gio,go,lua},
  keu(c,vao,t,k,n){const v=c.createGain();v.gain.value=VUA[k]||1;v.connect(vao);KEU[k](c,v,t,n)},
  // the same chain is used on the screen and in the measurement
  day(c,muc){const g=c.createGain(),l=c.createDynamicsCompressor();g.gain.value=muc;l.threshold.value=-10;l.ratio.value=8;l.attack.value=.002;l.release.value=.12;l.connect(g);g.connect(c.destination);return{vao:l,g}},
  phat(k,n){if(P.tat||!P.muc||!KEU[k])return;ctx??=new AudioContext();ra??=P.day(ctx,P.muc);ra.g.gain.value=P.muc;P.nhuong?.();const f=()=>P.keu(ctx,ra.vao,ctx.currentTime+.01,k,n);ctx.state==='running'?f():ctx.resume().then(f)},
  may(){ctx??=new AudioContext();ra??=P.day(ctx,P.muc);return ctx},
  dung(){ctx?.close();ctx=ra=null}};
 return P})();
