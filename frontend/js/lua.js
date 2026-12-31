/* The living flame. One canvas draws the fire; the face, the bowl and the light stay in the page.
     const f = Lua(canvas, {lit:false});  f.to('happy');  f.kick(1, .5);  f.light();  f.out();  f.stop()
   Units are those of the old drawing: a 64 x 72 box, foot at (32,68). Put the canvas into a box of that shape (position:relative):
   it spreads out over the edges by itself, so tongues and sparks have room. One loop, no layout, nothing else in the page is touched. */
const LUA_BOX=[-34,-86,132,162];
function Lua(cv,o={}){
 {const[x,y,w,h]=LUA_BOX;cv.style.cssText+=`;position:absolute;left:${x/.64}%;top:${y/.72}%;width:${w/.64}%;height:${h/.72}%;pointer-events:none`}
 const g=cv.getContext('2d'),still=matchMedia('(prefers-reduced-motion:reduce)').matches,[X0,Y0,W,H]=LUA_BOX,TAU=6.2832;
 // how tall, how restless, tongues per second, sparks per second
 const MODE={sleep:[.62,.34,0,0],idle:[1,1,7,1.4],talk:[1.02,1.1,8,1.6],think:[.95,.75,5,.8],happy:[1.1,1.3,10,5],wow:[1.24,1.6,14,10],open:[1.1,1.3,10,3],chew:[1.02,1.25,9,3],sad:[.7,.55,3,0],shut:[.9,.8,5,.6],peek:[.94,.85,5,.8]};
 let mode=MODE.idle,tall=1,rest=1,rate=7,spark=1.4,lit=o.lit===false?0:1,litTo=lit,boost=0,wind=0,gust=0,t=o.t||Math.random()*50,last=0,id=0,dead=false,need=0,needS=0,T=[],S=[],K=1;
 const mix=(a,b,k)=>`rgb(${[0,1,2].map(i=>Math.round(a[i]+(b[i]-a[i])*k))})`,hex=h=>[1,3,5].map(i=>parseInt(h.slice(i,i+2),16));
 const COLD=['#4a4e68','#5b6079','#6d728b'].map(hex);let HOT=(o.colors||['#ff7d26','#ffa63a','#ffd666']).map(hex);
 const n=(t,p)=>(Math.sin(t*5.3+p)+.6*Math.sin(t*8.9+p*2.1)+.45*Math.sin(t*14.7+p*3.7))/2.05;
 // the air: a wave that runs upwards, so tips whip while the foot stays
 const air=(x,y,t)=>{const q=Math.max(0,(68-y)/64),p=q<1?q:1+(q-1)*.55,r=rest*(1+boost*.12);return[x+Math.max(-1.15,Math.min(1.15,wind))*13*Math.pow(p,1.7)+r*(4.6*Math.pow(p,1.5)*Math.sin(t*5.6-q*3.3)+1.9*Math.pow(p,1.25)*Math.sin(t*10.3-q*5.4+1.3)),y+r*1.3*p*Math.sin(t*7.9-q*3)]};
 // the three layers of the body are the approved drawing, point by point; only the points above the shoulders grow
 const BODY=[[33,4],[36,18],[54,24],[54,45],[54,59],[44,68],[32,68],[19,68],[10,59],[10,47],[10,39],[15,33],[20,29],[21,35],[24,37],[27,37],[25,25],[28,13],[33,4]],
  MIDDLE=[[33,15],[36,27],[50,32],[50,47],[50,58],[42,65],[32,65],[21,65],[14,58],[14,48],[14,43],[16,39],[19,36],[21,40],[25,42],[29,41],[28,32],[30,23],[33,15]],
  CORE=[[32,31],[35,40],[46,43],[46,53],[46,61],[39,65],[32,65],[24,65],[18,61],[18,54],[18,48],[24,45],[25,41],[28,44],[30,43],[32,31],[32,31],[32,31],[32,31]];
 function body(P,lag,grow){const u=t-lag,h=(tall+boost*.42)*(1+.1*rest*n(u,0)),l=1+.55*rest*n(u*1.15,4),br=1+.022*Math.sin(u*2.6),p=P.map(([x,y],i)=>{let Y=y,Xx=32+(x-32)*br;
   if(y<47){const left=i>=10&&i<=14;Y=47-(47-y)*(left?h*.55+l*.45:h)*(1+(grow||0))}else Y=68-(68-y)/br;return air(Xx,Y,u)});
  g.moveTo(...p[0]);for(let i=1;i<p.length;i+=3)g.bezierCurveTo(...p[i],...p[i+1],...p[i+2]);g.closePath()}
 // a tongue leaves the edge, stretches, and pinches off into a drop
 const DROP=[[0,-2.3],[.3,-1.25],[1,-.7],[.95,.1],[.9,.75],[.45,1.05],[0,1.05],[-.45,1.05],[-.9,.75],[-.95,.1],[-1,-.7],[-.3,-1.25],[0,-2.3]];
 function drop(k,s){const a=k.a/k.L;let z=k.r*s*(a<.22?.55+a/.22*.45:1-Math.pow((a-.22)/.78,1.7));const y=k.y-k.v*k.a;z*=Math.max(0,Math.min(1,(y-Y0-14)/22));if(z<.25)return;const x=k.x+k.d*k.a,st=1+.55*Math.sin(a*3.14);
  DROP.forEach(([u,v],i)=>{const p=air(x+u*z,y+v*z*st,t);if(!i)g.moveTo(...p);else DROP[i].p=p});for(let i=1;i<13;i+=3)g.bezierCurveTo(...DROP[i].p,...DROP[i+1].p,...DROP[i+2].p);g.closePath()}
 const EDGE=[[13,43,5.6,-3],[17,36,5,-2],[21,31,4.2,-1],[52,40,5.4,3],[48,31,5.2,2],[42,23,4.8,1],[34,10,4,0],[33,14,4.6,0],[30,20,4.4,-1]];
 function tongue(){const[x,y,r,d]=EDGE[Math.random()*EDGE.length|0],h=tall+boost*.42,q=.8+Math.random()*.5;T.push({x:x+Math.random()*3-1.5,y:47-(47-y)*h+3,r:r*q*(.85+boost*.25),d:d*(1+Math.random()*2),v:26+Math.random()*20+boost*22,a:0,L:.55+Math.random()*.4})}
 function ember(){S.push({x:23+Math.random()*20,y:47-(24+Math.random()*20)*(tall+boost*.42),v:34+Math.random()*34+boost*40,w:Math.random()*TAU,b:3+Math.random()*6,r:.8+Math.random()*1.1,a:0,L:.7+Math.random()*.8,c:Math.random()<.5?'#ffe9a8':'#ffb13d'})}
 function step(dt){t+=dt*(1+boost*.25);const k=1-Math.exp(-dt*7);tall+=(mode[0]-tall)*k;rest+=(mode[1]-rest)*k;rate+=(mode[2]-rate)*k;spark+=(mode[3]-spark)*k;lit+=(litTo-lit)*(1-Math.exp(-dt*14));boost*=Math.exp(-dt*2.3);
  gust+=(-wind*90-gust*9)*dt;wind+=gust*dt;
  need+=rate*(1+boost*1.6)*lit*dt;while(need>1){need--;T.length<26&&tongue()}needS+=(spark+boost*16)*lit*dt;while(needS>1){needS--;S.length<44&&ember()}
  T=T.filter(k=>(k.a+=dt)<k.L);S=S.filter(k=>(k.a+=dt)<k.L)}
 function draw(){const w=cv.width,h=cv.height;K=w/W;g.setTransform(1,0,0,1,0,0);g.clearRect(0,0,w,h);g.setTransform(K,0,0,K,-X0*K,-Y0*K);g.lineJoin='round';
  const c=[0,1,2].map(i=>mix(COLD[i],HOT[i],lit));
  g.beginPath();body(BODY,0);T.forEach(k=>drop(k,1));g.strokeStyle='#1c120a';g.lineWidth=4.4;g.stroke();g.fillStyle=c[0];g.fill('nonzero');
  g.beginPath();T.forEach(k=>drop(k,.6));body(MIDDLE,.05,.02);g.fillStyle=c[1];g.fill();
  g.beginPath();T.forEach(k=>k.a/k.L<.5&&drop(k,.3));body(CORE,.1,.06+.1*rest*n(t,7));g.fillStyle=c[2];g.fill();
  if(lit>.5){g.beginPath();g.moveTo(...air(15.5,42,t));g.quadraticCurveTo(...air(13,47,t),...air(14.5,52,t));g.strokeStyle='#ffd9a0';g.lineWidth=2;g.lineCap='round';g.stroke()}
  for(const s of S){const a=s.a/s.L,x=s.x+Math.sin(s.a*s.b+s.w)*3.5+wind*22*a,y=s.y-s.v*s.a,r=s.r*(1-a*a)*Math.max(0,Math.min(1,(y-Y0-2)/12));g.beginPath();g.ellipse(x,y,r*.8,r*1.5,0,0,TAU);g.fillStyle=s.c;g.fill()}
  o.each?.({tall:tall+boost*.42,sway:air(32,30,t)[0]-32,flick:n(t,2),boost,lit,wind})}
 function size(){const b=cv.clientWidth||W*3,d=Math.min(2,devicePixelRatio||1),w=Math.round(b*d*(o.sharp||1)),h=Math.round(w*H/W);if(w&&(w!==cv.width||h!==cv.height)){cv.width=w;cv.height=h}}
 function loop(now){if(dead)return;id=requestAnimationFrame(loop);const dt=Math.min(.05,(now-last)/1000||0);last=now;step(dt);draw()}
 const api={to(m){mode=MODE[m]||MODE.idle;still&&api.freeze()},kick(p=1,w=0){boost=Math.min(2.6,boost+p);gust+=w*9},wind(w){gust+=w*9},light(){litTo=1;still&&api.freeze()},out(){litTo=0;T=[];still&&api.freeze()},colors(c){HOT=c.map(hex);still&&api.freeze()},
  freeze(){tall=mode[0];rest=mode[1]*.6;lit=litTo;t=3.1;T=[];S=[];boost=0;draw()},size(){size();draw()},stop(){cancelAnimationFrame(id);dead=true},pause(){cancelAnimationFrame(id);id=0},play(){if(still||dead||id)return;last=performance.now();id=requestAnimationFrame(loop)},
  // for pictures: run s seconds at once
  skip(s){for(let i=0;i<s*60;i++)step(1/60);draw()}};
 size();new ResizeObserver(()=>api.size()).observe(cv);if(still)api.freeze();else{draw();api.play()}
 return api}
