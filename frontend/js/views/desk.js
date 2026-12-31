/**
 * FocusDeskDesk - The desk with the flame: the opening film, the name, the PIN, the first subject and the greeting of the day.
 * Approved by Fish on 26/12/2026; drawing, words and movement stay as approved, and so do the short names (what was agreed: docs/design/ui8/mo-dau).
 * It lives in a shadow root: its styles (css/desk.css) and ids touch nothing of the app. It knows no server and no state of
 * the app: everything it asks for comes in `how` (views/opening.js). What moves is measured inside the desk itself, which is
 * the whole window at the opening and the page under the top bar while there is nothing to study.
 */
(function (root) {
  "use strict";

  const ROOM = `<link rel="stylesheet" href="/css/desk.css">
<div class="body" data-step="0" data-light="0">
<div id="cam" aria-hidden="true">
<div id="stage">
<svg id="wall"><defs><pattern id="br" width="300" height="210" patternUnits="userSpaceOnUse"><path d="M20 30h64M36 48h64M190 112h70M172 130h64M80 178h50" stroke="#2b2547" stroke-width="5" stroke-linecap="round"/></pattern></defs><rect width="100%" height="100%" fill="#211c3a"/><rect width="100%" height="100%" fill="url(#br)"/></svg>
<div id="den"></div><div id="desk"></div><div id="track"></div>
<div id="scene">
 <div style="left:4%;top:3%;width:21%"><svg viewBox="0 0 230 280" stroke="#0b0910" stroke-width="7" stroke-linejoin="round" stroke-linecap="round"><rect x="8" y="8" width="214" height="244" rx="16" fill="#6b4a32"/><rect id="troi" x="28" y="28" width="174" height="204" rx="8" fill="#26345f"/><g id="canh"><path d="M28 176q40-34 82-12t92-16v76q0 8-8 8H36q-8 0-8-8Z" fill="#1b2546" stroke="none"/><circle cx="150" cy="78" r="25" fill="#fff1c4" stroke-width="5"/><path d="M62 62v10M57 67h10M88 118v8M84 122h8M176 134v8M172 138h8" stroke="#fff1c4" stroke-width="4"/></g><rect x="28" y="28" width="174" height="204" rx="8" fill="none"/><path d="M115 28v204M28 130h174" stroke="#0b0910" stroke-width="17"/><path d="M115 28v204M28 130h174" stroke="#6b4a32" stroke-width="7"/><rect x="0" y="246" width="230" height="22" rx="8" fill="#8a5a3a"/></svg></div>
 <div style="left:73%;top:12%;width:24%"><svg viewBox="0 0 260 150" stroke="#0b0910" stroke-width="6" stroke-linejoin="round" stroke-linecap="round"><rect x="26" y="30" width="26" height="86" rx="4" fill="#6f4a86"/><rect x="52" y="18" width="30" height="98" rx="4" fill="#3f6b78"/><rect x="82" y="40" width="22" height="76" rx="4" fill="#a8643c"/><rect x="108" y="26" width="26" height="92" rx="4" fill="#8d3b4c" transform="rotate(12 121 116)"/><path d="M33 48h12M60 38h14M60 48h14" stroke="#e9c46a" stroke-width="5"/><path d="M196 76q-26-10-24-36q22 2 25 26q-2-34 20-44q12 26-10 48q14-16 30-10q-6 20-30 22Z" fill="#4f8a5e"/><path d="M174 78h50l-7 38h-36Z" fill="#c9754a"/><rect x="4" y="116" width="252" height="17" rx="6" fill="#8a5a3a"/><path d="M36 133v14M224 133v14"/></svg></div>
 <div id="lich"><i style="z-index:9"></i></div>
 <div id="so"></div>
 <div id="glow"><i></i></div>
 <div id="bowlb"><svg viewBox="0 0 230 110" stroke="#0b0910" stroke-width="6" stroke-linejoin="round"><ellipse cx="115" cy="62" rx="100" ry="26" fill="#1a1524"/><rect x="26" y="34" width="120" height="22" rx="11" fill="#8a5a3a" transform="rotate(16 86 45)"/><rect x="86" y="34" width="120" height="22" rx="11" fill="#6b4a32" transform="rotate(-16 146 45)"/><circle cx="33" cy="30" r="7" fill="#d9a877"/><circle cx="198" cy="30" r="7" fill="#d9a877"/></svg></div>
 <div class="it" id="it1"><svg viewBox="0 0 220 92"><g class="g"><rect x="10" y="12" width="200" height="60" rx="12"/></g><g class="s" stroke="#0b0910" stroke-width="6" stroke-linejoin="round"><path d="M32 70h156l12 16H20Z" fill="#4a3222"/><rect x="10" y="12" width="200" height="60" rx="12" fill="#6b4a32"/><rect x="24" y="24" width="172" height="36" rx="7" fill="#e9c46a" stroke-width="4"/><text id="t1" x="110" y="50" text-anchor="middle" font-weight="700" fill="#1c120a" stroke="none"></text></g></svg></div>
 <div class="it" id="it3"><svg viewBox="0 0 200 176"><g transform="rotate(5 100 88)"><g class="g"><rect x="28" y="10" width="154" height="152" rx="14"/></g><g class="s" stroke="#0b0910" stroke-width="6" stroke-linejoin="round" stroke-linecap="round"><rect x="34" y="16" width="154" height="152" rx="12" fill="#e9dfc8"/><rect x="28" y="10" width="154" height="152" rx="14" style="fill:var(--c1)"/><path d="M28 118h154v30q0 14-14 14H42q-14 0-14-14Z" style="fill:var(--c2)" stroke="none"/><rect x="28" y="10" width="154" height="152" rx="14" fill="none"/><path d="M148 160v14l-9-7-9 7v-14" fill="#e5233a" stroke-width="5"/><rect x="54" y="38" width="112" height="56" rx="9" fill="#fff6e0" stroke-width="5"/><text id="t3" x="110" y="74" text-anchor="middle" font-weight="700" fill="#1c120a" stroke="none"></text><path d="M16 34h22M16 62h22M16 90h22M16 118h22M16 146h22" stroke-width="13"/><path d="M17 34h20M17 62h20M17 90h20M17 118h20M17 146h20" stroke="#b9bdd4" stroke-width="5"/></g></g></svg></div>
 <div id="flame"><div class="grow"><div class="lean"><canvas class="fire"></canvas><svg class="mat" viewBox="0 0 64 72" stroke="#1c120a" stroke-width="2.3" stroke-linejoin="round" stroke-linecap="round"><g class="face"><g class="cheek" stroke="none"><ellipse cx="21" cy="54.500" rx="3" ry="2"/><ellipse cx="43" cy="54.500" rx="3" ry="2"/></g><path class="mouth" fill="none"/><path class="eyes" fill="none" stroke-width="2.700"/></g></svg></div></div></div>
 <div id="bowl"><svg viewBox="0 0 230 130" stroke="#0b0910" stroke-width="6" stroke-linejoin="round" stroke-linecap="round"><path d="M58 104l-10 20h22l6-16M172 104l10 20h-22l-6-16" fill="#2a2438"/><path d="M18 26Q26 102 78 112H152Q204 102 212 26Z" fill="#3f3856"/><path d="M34 42Q42 86 74 98" fill="none" stroke="#6a6188" stroke-width="7"/><rect x="5" y="5" width="220" height="25" rx="12" fill="#e9c46a"/><path d="M22 14h56" stroke="#fff1c4" stroke-width="5"/><circle cx="115" cy="70" r="25" fill="#2a2438" stroke-width="5"/><circle id="dash2" cx="115" cy="70" r="18"/><path id="hole" d="M115 59a7 7 0 0 1 4 12.500l3 10h-14l3-10a7 7 0 0 1 4-12.500Z" fill="#0b0910" stroke="none"/><g id="k2" stroke-width="4.500"><circle cx="115" cy="58" r="14" fill="#ffd666"/><circle cx="115" cy="58" r="5" fill="#2a2438" stroke-width="4"/><path d="M110 72h10v26h12v9h-22Z" fill="#ffd666"/></g></svg></div>
 <div class="it" id="it4"><svg viewBox="0 0 180 130"><g class="g"><rect x="52" y="14" width="74" height="104" rx="11"/><rect x="52" y="14" width="74" height="104" rx="11" transform="rotate(-16 89 118)"/><rect x="52" y="14" width="74" height="104" rx="11" transform="rotate(16 89 118)"/></g><g class="s" stroke="#0b0910" stroke-width="5.500" stroke-linejoin="round" stroke-linecap="round"><rect x="52" y="14" width="74" height="104" rx="11" fill="#b3a4ff" transform="rotate(-18 89 118)"/><rect x="52" y="14" width="74" height="104" rx="11" fill="#8fd3ff" transform="rotate(18 89 118)"/><rect x="52" y="14" width="74" height="104" rx="11" fill="#ffc04d"/><text x="89" y="84" text-anchor="middle" font-size="52" font-weight="700" fill="#1c120a" stroke="none">?</text></g></svg></div>
 <div id="cart"><svg viewBox="0 0 120 84" stroke="#0b0910" stroke-width="5" stroke-linejoin="round" stroke-linecap="round"><path fill="#8a5a3a" d="M6 14h108l-14 46H20Z"/><path fill="none" d="M12 30h96"/><path d="M4 14h112" stroke="#0b0910" stroke-width="12"/><path d="M6 14h108" stroke="#e9c46a" stroke-width="4"/><g class="w" style="transform-origin:36px 66px"><circle cx="36" cy="66" r="13" fill="#b9bdd4"/><path d="M36 56v20M26 66h20" stroke-width="3.500"/></g><g class="w" style="transform-origin:84px 66px"><circle cx="84" cy="66" r="13" fill="#b9bdd4"/><path d="M84 56v20M74 66h20" stroke-width="3.500"/></g></svg></div>
</div></div>
<div class="n nd"></div><div class="n n1"></div><div class="n n2"></div><div class="n n3"></div><div class="n n4"></div>
<canvas id="dem"></canvas>
<div id="ten" hidden></div>
<div id="than" hidden></div>
</div>
<div id="loe"></div>
<div id="logo" role="img" aria-label="FocusDesk"><i></i><i></i></div>
<button id="skip" hidden>Vào app luôn</button>
<div id="intro" class="cho"><h1 class="vh">FocusDesk</h1><button id="light"></button></div>
<div id="nghe" class="vh" aria-live="polite"></div>
<div id="bub" hidden><div id="say" role="status"></div></div>
<main id="panel" hidden></main>
<div id="fire" hidden></div>
</div>`;

  function open(how) {
    const host = document.createElement("div");
    host.className = "desk-host";
    const shadow = host.attachShadow({ mode: "open" });
    shadow.innerHTML = ROOM;
    const [sheet, B] = shadow.children;
    const others = how.inside ? [] : [...document.body.children].filter((el) => !el.inert && el.id !== "toast");
    others.forEach((el) => { el.inert = true; });
    (how.inside || document.body).append(host);
    const ending = new AbortController();
    const listen = (type, f, more) => root.addEventListener(type, f, { ...more, signal: ending.signal });
    const keys = (f) => listen("keydown", f);
    const lock = how.lock || {};
    let gone = false;
    let play = null;
    B.hidden = true; // Without its styles nothing of it may be seen, and nothing may fade from there.
    const ready = new Promise((resolve) => { sheet.onload = sheet.onerror = resolve; });

    function close() {
      if (gone) return;
      gone = true;
      ending.abort();
      play?.stop();
      host.remove();
      others.forEach((el) => { el.inert = false; });
      how.closed?.();
    }

    ready.then(() => {
      if (gone) return;
      B.hidden = false;
      how.shown?.();
      play = perform(shadow, B, { how, lock, listen, keys, close, isGone: () => gone });
    });
    return { host, close };
  }

  /** The whole play, from the approved mock. */
  function perform(root, B, { how, lock, listen, keys, close, isGone }) {
    const $=s=>B.querySelector(s),$$=s=>[...B.querySelectorAll(s)];
    const calm=matchMedia('(prefers-reduced-motion:reduce)').matches,phone=()=>B.clientWidth<=760;
    const EASE='cubic-bezier(.16,1,.3,1)',POP='cubic-bezier(.175,.885,.32,1.275)',IN='cubic-bezier(.5,0,.8,.4)';
    const wait=ms=>new Promise(r=>setTimeout(()=>isGone()||r(),calm?0:ms)); // once the desk is gone, whatever was going on ends here
    const run=(el,frames,o)=>calm||!el?Promise.resolve():el.animate(frames,{easing:EASE,...o}).finished.catch(()=>{});
    const box=el=>{
      const r=el.getBoundingClientRect(),o=B.getBoundingClientRect();
      return new DOMRect(r.left-o.left,r.top-o.top,r.width,r.height)
    };
    const at=e=>{
      const o=B.getBoundingClientRect();
      return{x:e.clientX-o.left,y:e.clientY-o.top}
    };
    const mid=el=>{
      const r=box(el);
      return{x:r.left+r.width/2,y:r.top+r.height/2,w:r.width,h:r.height}
    };
    const COLORS=[["#ffb454","#ff7a45","Cam nắng"],["#5ee7d0","#2bb3a3","Ngọc lam"],["#ff9ac1","#f2618f","Hồng đào"],["#b3a4ff","#8069f0","Tím oải hương"],["#8fd3ff","#4a9df0","Xanh trời"],["#c9e86b","#8fbf3a","Xanh chanh"],["#ffe07a","#e9b62f","Vàng mật"],["#ff9d8a","#ec6552","San hô"]];
    const me={name:how.name||'',subject:how.subject||'',subjectId:how.subjectId,color:0,key:false,doc:'',count:0};
    // ---- the flame ----
    const eyes=$('#flame .eyes'),mouth=$('#flame .mouth'),face=$('#flame .face'),lean=$('#flame .lean'),GL=$('#glow i');
    // the face rides on the fire, the light in the room flickers with it
    const ride=svg=>q=>svg.style.transform=`translate(${q.sway*.5}%,${(1-q.tall)*3}%) rotate(${q.sway*.45}deg) scale(${1+(1-q.tall)*.05},${1-(1-q.tall)*.09})`;
    const onFace=ride($('#flame .mat')),fire=Lua($('#flame .fire'),{lit:false,each:q=>{
      onFace(q);
      GL.style.opacity=q.lit*(.86+q.flick*.09+q.boost*.12);
      GL.style.transform=`scale(${1+q.flick*.025+q.boost*.16})`
    }});
    const MOOD={sleep:['M22 49h6M36 49h6','M29 58q3 3 6 0'],idle:['M25 46v4M39 46v4','M24 56q8 7 16 0'],talk:['M25 46v4M39 46v4','M27 55q5 8 10 0Z'],think:['M24 44v4M38 44v4','M28 59h9'],
    happy:['M22 49q3-6 6 0M36 49q3-6 6 0','M23 55q9 13 18 0Z'],wow:['M22.500 46.500a2.700 3.300 0 1 0 5.400 0a2.700 3.300 0 1 0-5.400 0M36.500 46.500a2.700 3.300 0 1 0 5.400 0a2.700 3.300 0 1 0-5.400 0','M23 54q9 15 18 0Z'],
    yawn:['M22 46q3 3 6 0M36 46q3 3 6 0','M25 58q0 8 7 8t7-8q0-5-7-5t-7 5Z'],sad:['M25 48v3M39 48v3M20 44l6-3M44 44l-6-3','M26 60q6-6 12 0'],shut:['M22 45l6 3-6 3M42 45l-6 3 6 3','M29 58h6'],peek:['M22 45l6 3-6 3M39 45v5','M28 58q4 2 8-1'],
    open:['M22.500 45a2.700 3.300 0 1 0 5.400 0a2.700 3.300 0 1 0-5.400 0M36.500 45a2.700 3.300 0 1 0 5.400 0a2.700 3.300 0 1 0-5.400 0','M22 53q0 12 10 12t10-12Z'],chew:['M22 49q3-6 6 0M36 49q3-6 6 0','M25 57q3.500 4 7 0t7 0']};
    let now='sleep',rest='idle',calmer,talker;
    function mood(m){
      now=m;
      fire.to(m);
      eyes.setAttribute('d',MOOD[m][0]);
      mouth.setAttribute('d',MOOD[m][1]);
      eyes.setAttribute('fill',m==='wow'||m==='open'?'#1c120a':'none');
      mouth.setAttribute('fill',/Z$/.test(MOOD[m][1])?'#6b1d14':'none')
    }
    const MOVE={think:[['none','rotate(-7deg)','rotate(6deg)','rotate(-4deg)','none'],900],happy:[['none','translateY(-9%) scale(.93,1.1)','scale(1.12,.88)','translateY(-4%)','none'],620],wow:[['none','scale(1.1,.86)','translateY(-13%) scale(.92,1.15)','scale(1.1,.9)','none'],640],
    sad:[['none','scale(1.1,.82)','scale(1.07,.86)','scale(1.07,.86)','none'],1000],no:[['none','translateX(-5%) rotate(-5deg)','translateX(5%) rotate(5deg)','translateX(-4%) rotate(-3deg)','none'],420],gulp:[['none','scale(.9,1.16)','scale(1.2,.78)','scale(.96,1.05)','none'],520],bite:[['none','scale(1.05,.93)','none'],210]};
    const KICK={happy:[.7,0],wow:[1.5,0],gulp:[1.3,0],bite:[.25,0],no:[0,1.6],sad:[0,0],think:[0,.5]};
    // the flame is heard when somebody is there: inside a page of the app only from the first touch on
    let touched=!how.inside;
    ['pointerdown','keydown','drop'].forEach(type=>B.addEventListener(type,()=>{touched=true},true));
    const answer=k=>touched&&AM.dap(k);
    const move=m=>{
      answer({no:'lac',gulp:'nuot',bite:'nhai'}[m]);
      fire.kick(KICK[m][0],KICK[m][1]*(Math.random()<.5?-1:1));
      return run(lean,MOVE[m][0].map(transform=>({transform})),{duration:MOVE[m][1]})
    };
    function act(m,ms=1500,unheard=false){
      unheard||answer({happy:'vui',wow:'wow',sad:'buon',think:'nghi'}[m]);
      clearInterval(talker);
      clearTimeout(calmer);
      mood(m);
      if(MOVE[m])move(m);
      if(ms)calmer=setTimeout(()=>mood(rest),ms)
    }
    function look(x,y){
      const c=mid($('#flame')),dx=x-c.x,dy=y-c.y,d=Math.hypot(dx,dy)||1,k=Math.min(1,d/260);
      face.style.transform=`translate(${dx/d*k*3.2}px,${dy/d*k*2.4}px)`
    }
    let ask=0;
    B.addEventListener('pointermove',e=>{
      if(!B.dataset.awake||ask||e.pointerType==='touch'||root.activeElement?.matches?.('input:not([type=radio])'))return;
      const near=Math.abs(e.movementX)>3&&(e.target.closest?.('#flame')||0);
      near&&fire.wind(Math.max(-1.4,Math.min(1.4,e.movementX*.05)));
      const p=at(e);
      ask=requestAnimationFrame(()=>{ask=0;look(p.x,p.y)})
    });
    (function blink(){
      if(isGone())return;
      setTimeout(()=>{
        if(['idle','wow','think'].includes(now)&&!document.hidden)run(eyes,[{transform:'none'},{transform:'scaleY(.1)'},{transform:'none'}],{duration:150});
        blink()
      },2400+Math.random()*2800)
    })();
    $('#flame').onclick=()=>{
      if(B.dataset.awake&&!busy){
        act('happy',900);
        const c=mid($('#flame'));
        burst(c.x,c.y,6)
      }
    };
    function burst(x,y,n,colors=['#ffd666','#ff8a2a','#fff1c4'],into=B){
      if(calm)return;
      for(let i=0;i<n;i++){
        const s=document.createElement('i'),a=i/n*6.283+Math.random()*.5,d=70+Math.random()*90;
        s.className='sp';
        s.style.cssText=`left:${x}px;top:${y}px;background:${colors[i%colors.length]}`;
        into.append(s);
        s.animate([{transform:`rotate(${a+1.57}rad) scale(.4)`},{transform:`translate(${Math.cos(a)*d}px,${Math.sin(a)*d}px) rotate(${a+1.57}rad) scale(1)`,offset:.6},{transform:`translate(${Math.cos(a)*d*1.2}px,${Math.sin(a)*d*1.2+26}px) rotate(${a+1.57}rad) scale(0)`}],{duration:620,easing:EASE}).onfinish=()=>s.remove()
      }
    }
    function say(text){
      if(touched)AM.loi(text.replaceAll('|',' '),B.dataset.awake||now==='sad'?now:'sleep');
      const b=$('#bub'),words=text.split(' ');
      b.hidden=false;
      $('#say').replaceChildren(...words.flatMap((w,i)=>{
        if(w==='|')return[document.createElement('br')];
        const s=document.createElement('span');
        s.textContent=w;
        run(s,[{opacity:0,transform:'translateY(8px)'},{opacity:1,transform:'none'}],{duration:180,delay:100+i*45,fill:'backwards'});
        return[s,' ']
      }));
      run(b,[{transform:'scale(.7)',opacity:0},{transform:'none',opacity:1}],{duration:260,easing:POP});
      clearInterval(talker);
      if(calm||!B.dataset.awake)return;
      let n=Math.min(14,words.length+3);
      talker=setInterval(()=>{
        if(now!=='idle'&&now!=='talk'){clearInterval(talker);return}mood(n%2?'talk':'idle');
        if(!--n){clearInterval(talker);mood('idle')}
      },110)
    }
    // ---- the name, letter by letter: width, strokes, shine ----
    const GLYPH={F:[70,'M18 96Q14 52 18 12Q42 8 63 12M18 55Q36 52 53 54','M12 44Q11 28 12.500 16'],o:[84,'M42 32Q70 32 70 64Q70 96 42 96Q14 96 14 64Q14 32 42 32Z','M9.500 60Q10.500 42 24 33'],c:[77,'M65 45Q56 31 41 32Q14 33 14 64Q14 96 42 96Q58 96 67 84','M9.500 60Q10.500 42 24 33'],u:[83,'M14 33Q12 60 16 76Q21 97 41 96Q62 95 67 74M68 33Q66 64 70 96','M9 38Q8 50 9.500 60'],s:[68,'M57 42Q48 31 33 32Q14 33 15 47Q16 60 34 63Q56 66 56 80Q55 96 33 96Q18 96 10 87','M10 47Q10 35 22 29'],D:[93,'M18 96Q14 52 18 12Q80 8 80 53Q80 98 18 96Z','M12 44Q11 28 12.500 16'],e:[80,'M15 65Q44 66 67 61Q66 32 42 32Q14 32 14 64Q14 96 44 96Q58 96 67 86','M9.500 56Q11.500 41 24 33'],k:[78,'M16 10Q13 54 17 96M61 34Q42 50 19 67M36 58Q50 74 65 96','M10.500 42Q9.500 26 11 14']};
    const TEN=$('#ten');
    function name(){
      const wide=w=>[...w].reduce((n,c)=>n+GLYPH[c][0],0),tilt=[-3,2,-2,1.500,-2,-2,2.500,-1.500,3];
      let i=0;
      TEN.innerHTML='<svg width="0" height="0" style="position:absolute"><linearGradient id="gLua" gradientUnits="userSpaceOnUse" x1="0" y1="6" x2="0" y2="100"><stop stop-color="#ffe27a"/><stop offset=".45" stop-color="#ffab3d"/><stop offset="1" stop-color="#ff6f2c"/></linearGradient><linearGradient id="gKem" gradientUnits="userSpaceOnUse" x1="0" y1="6" x2="0" y2="100"><stop stop-color="#fffbe9"/><stop offset=".5" stop-color="#ffe6a6"/><stop offset="1" stop-color="#ffbd55"/></linearGradient></svg>';
      for(const[w,s]of[['Focus',-1],['Desk',1]]){
        const W=wide(w),gap=s>0?11:2;
        let x=s>0?0:-W-gap*4,p=-(W+gap*(w.length-1))/2;
        for(const c of w){
          const[g,d,b]=GLYPH[c],e=document.createElement('span');
          e.className=s>0?'d':'f';
          e.style.cssText=`--w:${g};--x:${x};--p:${p};--s:${s};--h:${s>0?0:1};--r:${tilt[i++]}deg`;
          const face=`<path class="c" d="${d}" transform="translate(0 6)"/><path class="m" d="${d}"/><path class="b" d="${b}"/>`;
          e.innerHTML=`<svg viewBox="0 0 ${g} 112">${[10,5,0].map(y=>`<path class="v" d="${d}" transform="translate(0 ${y})"/>`).join('')}${face}<g class="s">${face}</g></svg>`;
          e.onpointerenter=()=>busy||hop(e,9);
          TEN.append(e);
          x+=g+gap;
          p+=g+gap
        }
      }
      TEN.hidden=false;
      film()
    }
    const letters=()=>[...TEN.querySelectorAll('span')],SQUASH=[{transform:'scale(1.1,.87)',offset:.72},{transform:'scale(.98,1.03)',offset:.87},{transform:'none'}];
    const hop=(e,h,turn=0,o={})=>run(e,[{transform:'none'},{transform:`translateY(${-h}%) scale(${1+h/130}) rotate(${turn}deg)`,offset:.38},...SQUASH],{duration:460,...o});
    // ---- the opening film, about five seconds: a small flame hops from letter to letter and the camera runs along; from the last
    // letter it jumps high, the camera steps back, it dives into the bowl, yawns and falls asleep. A press anywhere cuts to the light. ----
    const CAM=$('#cam'),DEM=$('#dem'),dg=DEM.getContext('2d'),lim=(v,a,b)=>Math.max(a,Math.min(b,v)),soft=u=>{u=lim(u,0,1);return u*u*(3-2*u)},mix=(a,b,k)=>a+(b-a)*k;
    // the night as a small picture (a quarter of the size, it is soft anyway): dark everywhere, less dark where a light is
    function night(dark,L){
      const W=B.clientWidth,H=B.clientHeight,k=.25,w=Math.round(W*2.2*k),h=Math.round(H*2.2*k);
      if(DEM.width!==w||DEM.height!==h){DEM.width=w;DEM.height=h}
      dg.globalCompositeOperation='source-over';
      dg.clearRect(0,0,w,h);
      dg.fillStyle=`rgba(5,5,12,${dark})`;
      dg.fillRect(0,0,w,h);
      dg.globalCompositeOperation='destination-out';
      for(const l of L){
        if(l.a<.02)continue;
        const x=(l.x+W*.6)*k,y=(l.y+H*.6)*k,r=l.r*Math.min(W,H)/100*k,G=dg.createRadialGradient(x,y,0,x,y,r);
        [[0,1],[.35,.72],[.7,.24],[1,0]].forEach(([o,f])=>G.addColorStop(o,`rgba(0,0,0,${l.a*f})`));
        dg.fillStyle=G;
        dg.fillRect(x-r,y-r,r*2,r*2)
      }
    }
    const moon=()=>{
      const m=mid($('#scene').firstElementChild);
      return{x:m.x,y:m.y,r:34,a:.42}
    },still0=()=>{
      const f=mid($('#flame'));
      night(.9,[moon(),{x:f.x,y:f.y+f.h*.2,r:46,a:.55}])
    };
    let FILM=null;
    const DAU='FocusDesk',CAO=c=>'FDk'.includes(c);
    const POPUP=()=>phone()?[{transform:'scale(0)'},{transform:'scale(1.2) translateY(-10%)',offset:.27},{transform:'scale(1.08,.84)',offset:.5},{transform:'scale(.98,1.04)',offset:.74},{transform:'none'}]:[{transform:'translateY(118%)'},{transform:'translateY(-15%) scale(.94,1.1)',offset:.27},{transform:'scale(1.1,.84)',offset:.5},{transform:'scale(.98,1.04)',offset:.74},{transform:'none'}];
    function film(){
      const L=letters(),hero=$('#flame');
      mood('sleep');
      const done=()=>{
        if(!FILM)return;
        cancelAnimationFrame(FILM.id);
        FILM.small?.remove();
        FILM.fire?.stop();
        FILM=null;
        CAM.style.transform='';
        L.forEach(e=>e.classList.remove('cho'));
        hero.classList.remove('cho');
        still0()
      };
      const wait4=()=>{
        $('#intro').classList.remove('cho');
        run($('#intro'),[{opacity:0,transform:'translateY(14px)'},{opacity:1,transform:'none'}],{duration:420});
        snore();
        how.sound&&AM.nhac('cho',.8).catch(()=>{})
      };
      if(calm){still0();return wait4()}
      const W=B.clientWidth,H=B.clientHeight,ph=phone(),R=L.map(e=>box(e)),one=R[0].height,bowl=box($('#bowl')),size=one*(ph?.72:.62);
      const P=R.map((r,i)=>({x:r.left+r.width/2,y:r.top+r.height*(CAO(DAU[i])?.05:.24)})),home={x:bowl.left+bowl.width/2,y:bowl.top+bowl.height*.12};
      L.forEach(e=>e.classList.add('cho'));
      hero.classList.add('cho');
      const small=document.createElement('div');
      small.id='con';
      small.style.setProperty('--c',size+'px');
      small.innerHTML='<div class="lean"><canvas class="fire"></canvas></div>';
      small.firstChild.append($('#flame .mat').cloneNode(true));
      CAM.append(small);
      const sf=Lua(small.querySelector('.fire'),{each:ride(small.querySelector('.mat'))}),look2=m=>{
        sf.to(m);
        const e=small.querySelector('.eyes'),o=small.querySelector('.mouth');
        e.setAttribute('d',MOOD[m][0]);
        o.setAttribute('d',MOOD[m][1]);
        e.setAttribute('fill',m==='wow'?'#1c120a':'none');
        o.setAttribute('fill',/Z$/.test(MOOD[m][1])?'#6b1d14':'none')
      };
      look2('happy');
      // when it lands on which letter, and the arcs in between
      const T=[1020];
      for(let i=1;i<9;i++)T[i]=T[i-1]+172+(i===5?(ph?170:150):0);
      const dive=T[8]+930;
      how.sound&&!AM.tat&&AM.phim(T,dive);
      const A=[{a:{x:P[0].x-one*1.1,y:-size},b:P[0],t0:480,t1:T[0],h:0}];
      for(let i=1;i<9;i++)A.push({a:P[i-1],b:P[i],t0:T[i-1],t1:T[i],h:one*(i===5?(ph?.35:.95):.4)});
      A.push({a:P[8],b:home,t0:T[8],t1:dive,h:Math.min(one*1.7,P[8].y-size*.9-(ph?20:44)),turn:1});
      const EV=[];
      T.forEach((at,i)=>{
        EV.push([at-112,()=>{
          L[i].classList.remove('cho');
          run(L[i],POPUP(),{duration:415,easing:'ease-out'})
        }]);
        EV.push([at,()=>{
          L[i].classList.add('on');
          sf.kick(.9,i<8?-.5:0);
          burst(P[i].x,P[i].y+6,3,undefined,CAM);
          if(i===8)look2('wow')
        }])
      });
      EV.push([dive,()=>{
        small.hidden=true;
        hero.classList.remove('cho');
        fire.light();
        fire.kick(1.8);
        act('wow',0,true);
        burst(home.x,home.y,12,undefined,CAM);
        run($('#flame .grow'),[{transform:'scale(.1)'},{transform:'scale(.82,.9)',offset:.5},{transform:'scale(.6)'}],{duration:420,easing:POP});
        ['#bowl','#bowlb'].forEach(s=>run($(s),[{transform:'none'},{transform:'translateY(7%) scale(1.07,.88)'},{transform:'translateY(-3%) scale(.97,1.04)'},{transform:'none'}],{duration:420,easing:'ease-out'}))
      }],
      [dive+430,()=>{mood('happy');look(R[1].left,R[1].top)}],[dive+800,()=>look(R[7].right,R[7].top)],[dive+1180,()=>{
        look(home.x,home.y+400);
        mood('yawn');
        fire.to('sad');
        run(lean,[{transform:'none'},{transform:'scale(.93,1.16)',offset:.45},{transform:'scale(1.06,.9)',offset:.8},{transform:'none'}],{duration:760,easing:'ease-in-out'})
      }],
      [dive+1900,()=>{
        mood('sleep');
        fire.out();
        face.style.transform='';
        TEN.classList.add('ngu');
        L.forEach((e,i)=>setTimeout(()=>e.classList.remove('on'),[4,3,2,1,0,0,1,2,3][8-i]*60))
      }],[dive+2350,wait4]);
      EV.sort((a,b)=>a[0]-b[0]);
      const z0=ph?1.45:1.85,start=performance.now()-(FILM?.at||0);
      let fx=A[0].a.x+one*.6,fy=P[0].y,ev=0,last=start;
      FILM={small,fire:sf,done};
      const mx=moon();
      (function frame(now0){
        if(!FILM)return;
        FILM.id=requestAnimationFrame(frame);
        const nowT=performance.now(),t=nowT-start,dt=Math.min(50,nowT-last);
        last=nowT;
        while(ev<EV.length&&t>=EV[ev][0])EV[ev++][1]();
        const c=A.find(q=>t<q.t1)||A[A.length-1],u=lim((t-c.t0)/(c.t1-c.t0),0,1),x=mix(c.a.x,c.b.x,c.h?u:u*u*.35+u*.65),y=c.h?mix(c.a.y,c.b.y,u)-4*c.h*u*(1-u):mix(c.a.y,c.b.y,u*u);
        if(t<dive){
          const vy=(c.b.y-c.a.y-(c.h?4*c.h*(1-2*u):0))/(c.t1-c.t0),st=lim(Math.abs(vy)*.16,0,.26),sq=c.h&&u<.16?1-u/.16:0,turn=c.turn?-360*soft(u*1.05):lim((c.b.x-c.a.x)/(c.t1-c.t0)*9,-14,14)*(1-2*u);
          small.style.transform=`translate(${x}px,${y}px) rotate(${turn}deg) scale(${1-st*.6+sq*.3},${1+st-sq*.34})`
        }
        // the camera follows with a little delay, then steps back
        const w=soft((t-T[8]-40)/820),g=1-Math.exp(-dt/150);
        fx+=(x+one*.35-fx)*g;
        fy+=(P[Math.min(8,T.filter(q=>q<=t).length)].y+one*.1-fy)*g;
        const z=mix(z0,1,w),X=mix(fx,W/2,w),Y=mix(fy,H*.55,w);
        CAM.style.transform=t>=T[8]+880?'':`translate(${W/2-X*z}px,${H*.55-Y*z}px) scale(${z})`;
        const off=soft((t-dive-1900)/800),lamps=L.map((e,i)=>({x:P[i].x,y:P[i].y+one*.4,r:26,a:.62*soft((t-T[i])/120)*(1-off)}));
        night(mix(.985,.9,Math.max(w*.4,off)),[t<dive?{x,y:y-size*.4,r:mix(40,58,w),a:.97*soft((t-500)/200)}:{x:home.x,y:home.y-size*.3,r:mix(64,46,off),a:mix(.97,.55,off)},...lamps,{...mx,a:mx.a*Math.max(w*.7,off)}]);
        if(t>dive+2750)done()
      })()
    }
    // ---- asleep: one z after another drifts up, bigger and bigger, and every breath moves the fire ----
    let snorer,zk=0;
    const ZZ='<svg viewBox="0 0 46 52"><path d="M9 12H36L10 41H38" stroke="#07060c" stroke-width="17"/><path d="M9 12H36L10 41H38" stroke="#aeb4dc" stroke-width="8.500"/><path d="M11 10H30" stroke="#eef0ff" stroke-width="3"/></svg>';
    function snore(){
      if(isGone())return;
      clearTimeout(snorer);
      const f=mid($('#flame')),x=f.x+f.w*.1,y=f.y+f.h*.12,up=Math.min(B.clientHeight*.36,y-40),big=lim(up/170,.85,1.75);
      if(calm){
        if(!$('.zz'))[.5,.8,1.1].forEach((k,i)=>{
          const z=document.createElement('div');
          z.className='zz';
          z.innerHTML=ZZ;
          z.style.transform=`translate(${x+f.w*(.12+i*.2)}px,${y-up*(.12+i*.24)}px) scale(${k*big})`;
          CAM.append(z)
        });
        return
      }
      if(now!=='sleep')return;
      const k=[.7,.95,1.2][zk++%3]*big,d=zk%2?1:-1,z=document.createElement('div');
      z.className='zz';
      z.innerHTML=ZZ;
      CAM.append(z);
      const at=(dx,dy,sc,r)=>`translate(${x+dx*f.w}px,${y-dy*up}px) scale(${sc*k}) rotate(${r}deg)`;
      z.animate([{transform:at(0,0,.15,-20),opacity:0},{transform:at(.2,.16,.55,12),opacity:1,offset:.17},{transform:at(.06+d*.05,.4,.8,-13),opacity:1,offset:.42},{transform:at(.36+d*.05,.68,.95,11),opacity:1,offset:.7},{transform:at(.2+d*.1,1,1.1,-8),opacity:0}],{duration:3300,easing:'linear'}).onfinish=()=>z.remove();
      run(lean,[{transform:'none'},{transform:'scale(.95,1.1)',offset:.4},{transform:'scale(1.06,.9)',offset:.75},{transform:'none'}],{duration:1050,easing:'ease-in-out'});
      if(!TEN.hidden){
        const L=letters();
        run(L[4],[{transform:'none'},{transform:'rotate(-3.500deg)'},{transform:'none'}],{duration:1050,easing:'ease-in-out'});
        run(L[5],[{transform:'none'},{transform:'rotate(3.500deg)'},{transform:'none'}],{duration:1050,easing:'ease-in-out'})
      }
      snorer=setTimeout(snore,1100)
    }
    const hush=()=>{
      clearTimeout(snorer);
      $$('.zz').forEach(z=>{
        const r=box(z);
        calm||burst(r.left+r.width/2,r.top+r.height/2,3,['#aeb4dc','#eef0ff']);
        z.remove()
      })
    };
    listen('resize',()=>{
      if(B.dataset.step==='0'&&!B.dataset.mode&&!FILM&&!B.dataset.awake)still0()
    });
    // firelight walks outwards from the flame, a letter jumps when it is lit
    function shine(){
      letters().forEach((e,i)=>setTimeout(()=>{
        e.classList.add('on');
        const c=mid(e);
        burst(c.x,c.y-c.h*.3,4);
        hop(e,16,i<5?-6:6)
      },calm?0:60+[4,3,2,1,0,0,1,2,3][i]*100));
      if(!calm){
        const L=letters(),a=mid(L[1]),b=mid(L[7]);
        setTimeout(()=>look(a.x,a.y),560);
        setTimeout(()=>look(b.x,b.y),930)
      }
    }
    // and the whole name shrinks into the corner, every letter onto its own place in the small one
    async function gather(){
      // where each letter stands in logo-ngang.svg (967 wide): drawn there with the same strokes as here
      const logo=$('#logo'),L=letters(),X0=[190,264,352,433,520,610,707,791,863];
      logo.style.transition='none';
      B.dataset.bay=1;
      const o=box(logo),K=o.width/967,from=L.map(e=>box(e)),to=L.map((e,i)=>({x:o.left+(X0[i]+GLYPH[DAU[i]][0]/2)*K,bottom:o.top+164*K,w:GLYPH[DAU[i]][0]*K}));
      await Promise.all(L.map((e,i)=>{
        const a=from[i],b=to[i],X=b.x-a.left-a.width/2,Y=b.bottom-a.bottom,k=b.w/a.width;
        return run(e,[{transform:'none'},{transform:'scale(1.09,.86)',offset:.17},{transform:`translate(${X*.42}px,${Y*.66}px) scale(${.45+k/2}) rotate(${-10+i}deg)`,offset:.6},{transform:`translate(${X}px,${Y}px) scale(${k})`}],{duration:600,delay:i*30,easing:'cubic-bezier(.4,0,.3,1)',fill:'forwards'})
      }));
      TEN.hidden=true;
      delete B.dataset.bay;
      run($('#logo i'),[{transform:'scale(0)'},{transform:'none'}],{duration:320,easing:POP})
    }
    const touch=()=>new Promise(r=>['pointerdown','keydown'].forEach(e=>listen(e,r,{once:true})));
    // ---- first screen: a press anywhere throws a spark into the bowl ----
    let busy=false;
    const DROP='<svg viewBox="0 0 40 56" stroke="#1c120a" stroke-width="4" stroke-linejoin="round"><path fill="#ff7d26" d="M21 3C24 16 37 24 37 38C37 47 30 53 20 53C10 53 3 47 3 38C3 27 15 20 21 3Z"/><path fill="#ffd666" stroke="none" d="M21 24C23 31 30 33 30 41C30 46 26 49 20 49C14 49 11 46 11 41C11 35 18 33 21 24Z"/></svg>';
    const TAIL='<svg viewBox="0 0 40 56"><path fill="#ffb13d" d="M21 8C24 19 34 26 34 38C34 45 28 50 20 50C12 50 6 45 6 38C6 28 16 22 21 8Z"/></svg>';
    async function spark(x,y,X,Y,ms=400){
      if(calm)return;
      const h=Math.max(70,Math.min(190,Math.hypot(X-x,Y-y)*.34)),F=[0,.14,.28,.42,.56,.7,.85,1].map(u=>{
        const vx=X-x,vy=Y-y-4*h*(1-2*u);
        return[x+vx*u,y+(Y-y)*u-4*h*u*(1-u),Math.atan2(vx,-vy)*57.3]
      });
      await Promise.all([1,.78,.6,.46,.34,.24].map((k,i)=>{
        const d=fly(i?TAIL:DROP,0,0,34);
        d.style.opacity=i?0:1;
        return d.animate(F.map(([a,b,r])=>({transform:`translate(-50%,-50%) translate(${a}px,${b}px) rotate(${r}deg) scale(${k})`,opacity:1})),{duration:ms,delay:i*24,easing:'cubic-bezier(.35,.1,.75,.7)',fill:'backwards'}).finished.then(()=>d.remove())
      }))
    }
    async function light(ev){
      if(busy||B.dataset.awake)return;
      busy=true;
      FILM?.done();
      $('#intro').classList.remove('cho');
      B.dataset.lighting=1;
      hush();
      if(how.sound){
        AM.phimTat();
        AM.nhac(null);
        AM.phat('lat')
      }
      const f=mid($('#flame')),p=ev?.clientX===undefined||!ev.isTrusted?{x:B.clientWidth/2,y:B.clientHeight*.86}:at(ev),{x,y}=p;
      if(!calm){
        const r=document.createElement('i');
        r.className='ring';
        r.style.cssText=`left:${x}px;top:${y}px`;
        B.append(r);
        r.animate([{transform:'scale(.2)',opacity:1},{transform:'scale(1.25)',opacity:0}],{duration:460,easing:EASE}).onfinish=()=>r.remove();
        burst(x,y,6)
      }
      if(me.name){
        mood('peek');
        await wait(420);
        gather();
        await wait(360);
        delete B.dataset.lighting;
        busy=false;
        return door()
      }
      // the flame only catches once the PIN is right
      mood('peek');
      await spark(x,y,f.x,f.y+f.h*.22);
      wake();
      await wait(260);
      await Promise.race([wait(1500),touch()]);
      gather();
      await wait(360);
      busy=false;
      $('#intro').hidden=true;
      go(1)
    }
    // the fire catches: a flash, the bowl jumps, the room shakes, and the light runs out over the desk
    function wake(){
      hush();
      B.dataset.awake=1;
      how.sound&&FocusDeskSound.opening();
      const c=mid($('#flame')),y=c.y+c.h*.2;
      fire.light();
      fire.kick(2.6);
      act('wow',1300,true);
      burst(c.x,y,20);
      run($('#loe'),[{opacity:0,transform:`translate(${c.x}px,${y}px) scale(.08)`},{opacity:1,transform:`translate(${c.x}px,${y}px) scale(.6)`,offset:.22},{opacity:0,transform:`translate(${c.x}px,${y}px) scale(1.9)`}],{duration:760,easing:'ease-out'});
      run(CAM,[[0,0],[-7,5],[6,-4],[-4,2],[2,-1],[0,0]].map(([x,y])=>({transform:`translate(${x}px,${y}px)`})),{duration:340,easing:'linear'});
      ['#bowl','#bowlb'].forEach(s=>run($(s),[{transform:'none'},{transform:'translateY(6%) scale(1.09,.85)'},{transform:'translateY(-7%) scale(.95,1.07)'},{transform:'none'}],{duration:460,easing:'ease-out'}));
      [...$('#scene').children].slice(0,2).forEach((e,i)=>run(e,[{transform:'none'},{transform:'translateY(-14px) rotate('+(i?1.5:-1.5)+'deg)'},{transform:'none'}],{duration:420,delay:120,easing:'ease-out'}));
      lamp();
      if(!DEM.hidden){
        const t0=performance.now(),m=moon(),go2=()=>{
          const u=calm?1:Math.min(1,(performance.now()-t0)/480),k=1-Math.pow(1-u,3);
          night(.92*(1-k*.5),[m,{x:c.x,y,r:46+k*130,a:.6+k*.4}]);
          u<1?requestAnimationFrame(go2):(DEM.style.opacity=0,setTimeout(()=>DEM.hidden=true,calm?0:720))
        };
        go2()
      }
      TEN.hidden||(TEN.classList.remove('ngu'),shine())
    }
    const lamp=()=>B.dataset.light=Math.min(5,1+['1','2','3','4'].filter(k=>k==='2'?me.key:$('#it'+k)?.classList.contains('on')).length);
    // ---- paper with the form of the step ----
    const PAGE={
    1:`<header><b>Bảng tên trên bàn</b><small>1/3</small></header><form><label class="f" for="name">Tên của bạn<input id="name" maxlength="40" autocomplete="off" spellcheck="false" placeholder="VD: An"></label><p class="h" id="hint">Chỉ lưu trên máy này, không cần email hay mật khẩu.</p><button class="go">Khắc tên</button></form>`,
    3:`<header><b>Môn đầu tiên</b><small>2/3</small></header><form><label class="f" for="subj">Tên môn<input id="subj" maxlength="60" autocomplete="off" spellcheck="false" placeholder="VD: Giải tích"></label><fieldset class="f" style="border:0"><legend style="margin-bottom:9px">Màu sổ</legend><div class="books">${COLORS.map(([a,b,n],k)=>`<label title="${n}"><input type="radio" name="color" value="${k}" aria-label="${n}"${k?'':' checked'}><i style="--a:${a};--b:${b};--h:${[66,74,60,78,68,72,62,70][k]}px"></i></label>`).join('')}</div></fieldset><p class="h" id="hint">Đổi tên và màu lúc nào cũng được.</p><button class="go">Tạo môn</button></form>`,
    4:`<header><span class="head-title"><b>Tài liệu</b><button type="button" class="info-btn" id="deskGuideBtn" aria-label="Cách app đọc tài liệu và viết note" title="Cách app đọc tài liệu và viết note"><svg aria-hidden="true" viewBox="0 0 64 64" fill="none" stroke="currentColor" stroke-width="5.8" stroke-linecap="round" stroke-linejoin="round"><path d="M32 6Q55 7 58 31Q58 55 33 58Q8 57 6 33Q7 8 32 6Z"/><path d="M32 21v.1" stroke-width="7.5"/><path d="M32 30v15"/></svg></button></span><small>3/3</small></header><form><div id="drop"><svg viewBox="0 0 120 92" aria-hidden="true" stroke="#0b0910" stroke-width="5" stroke-linejoin="round" stroke-linecap="round"><rect x="12" y="18" width="50" height="64" rx="7" fill="#8fd3ff" transform="rotate(-10 37 50)"/><path d="M50 8h34l18 18v56q0 6-6 6H50q-6 0-6-6V14q0-6 6-6Z" fill="#fff"/><path d="M84 8v18h18M58 44h30M58 57h30M58 70h18" fill="none"/></svg><span>${matchMedia('(pointer:coarse)').matches?'Chọn bài giảng hoặc ghi chú trong máy':'Thả tệp vào đây, hoặc thả thẳng vào ngọn lửa'}</span><button type="button" class="go" id="pickf">Chọn tệp</button></div><p class="h scan-note">Ưu tiên tệp có chữ thật. Chưa đọc được PDF ảnh scan hay chữ nằm trong ảnh.</p><input type="file" id="file" accept=".pdf,.md,.markdown,.txt,.docx,.pptx" hidden><p class="h" id="hint">PDF, Word, PowerPoint, Markdown, TXT. Mỗi tệp tối đa 20 MB.</p><button type="button" class="later" style="padding:12px">Để sau</button></form>`,
    makp:`<header><b>Mã khôi phục</b><small></small></header><form><div class="ve"><svg viewBox="0 0 64 92" aria-hidden="true" stroke="#0b0910" stroke-width="5" stroke-linejoin="round"><path d="M26 40h12v38h11v10H38v-1H26Z" fill="#ffd666"/><path d="M38 60h10v9H38" fill="#ffd666"/><circle cx="32" cy="24" r="20" fill="#ffd666"/><circle cx="32" cy="22" r="7.500" fill="#6b4a32"/></svg><div><span class="so" id="mave" aria-label="Mã khôi phục"></span></div></div><p class="h" id="hint">Quên PIN thì dùng mã này để đặt PIN mới. Mã chỉ hiện một lần, app không lưu lại bản đọc được.</p><label class="nho"><input type="checkbox" id="cat"><i></i><span>Mình đã cất mã này</span></label><div class="row"><button type="button" class="go nhat" id="chep">Chép mã</button><button class="go">Xong</button></div></form>`,
    quen:`<header><b>Quên mã PIN</b></header><form><label class="f" for="kp">Mã khôi phục<input id="kp" maxlength="24" autocomplete="off" autocapitalize="characters" spellcheck="false" placeholder="XXXX-XXXX-XXXX-XXXX"></label><p class="h" id="hint">16 chữ và số bạn cất lúc tạo PIN. Bài học vẫn còn nguyên.</p><button class="go">Đặt PIN mới</button><details class="mat"><summary>Mất cả mã khôi phục?</summary><p class="h">Vẫn mở lại được, không mất bài. Đóng app, mở cửa sổ lệnh trên máy này rồi chạy:<code></code></p></details><button type="button" class="link">Nhớ ra rồi, quay lại nhập PIN</button></form>`,
    molai:`<header><b>Mở lại app là xong</b></header><form><p class="h" id="hint">Bản sao lưu đã sẵn sàng. Đóng app rồi mở lại là vào bản này. Dữ liệu cũ đã cất riêng, PIN giữ nguyên.</p><button class="go">Đóng app</button></form>`,
    hong:`<header><b>Không đọc được tệp khoá</b></header><form><p class="h" id="hint">Bài học vẫn còn nguyên, chỉ phần PIN bị hỏng. Đóng app, mở cửa sổ lệnh trên máy này rồi chạy:</p><div class="mat" style="margin-top:-8px"><code></code></div><p class="h">Mở lại app, bạn sẽ được đặt PIN mới.</p><button class="go">Đóng app</button></form>`,
    pin:`<header><b></b><small></small></header><form><p class="h" id="hint" role="status"></p><div class="ngoi" aria-hidden="true" hidden><div><i></i><svg viewBox="0 0 40 50"><path fill="#ff7d26" stroke="#0b0910" stroke-width="4" stroke-linejoin="round" d="M21 3C24 14 36 21 36 33Q36 47 20 47Q4 47 4 33C4 23 15 17 21 3Z"/><path fill="#ffd666" d="M21 21C23 27 28 29 28 35Q28 42 20 42Q12 42 12 35C12 30 18 28 21 21Z"/></svg></div><span></span></div><div class="keys">${[1,2,3,4,5,6,7,8,9].map(n=>`<button type="button" data-n="${n}">${n}</button>`).join('')}<button type="button" class="xoa" data-n="x" aria-label="Xoá một số"><svg viewBox="0 0 64 52" fill="none" stroke="currentColor" stroke-width="5.5" stroke-linejoin="round" stroke-linecap="round"><path d="M22 6H54q5 0 5 5V41q0 5-5 5H22L5 26Z"/><path d="M31 18L46 34M46 18L31 34"/></svg></button><button type="button" data-n="0">0</button><button type="button" class="ok" data-n="ok" disabled>Xong</button></div><button type="button" class="link" hidden></button></form>`};
    const SAY={1:()=>'Ấm quá, cảm ơn! Mình gọi bạn là gì?',3:()=>'Bạn muốn học môn gì trước?',4:()=>`Đưa mình tài liệu môn ${me.subject}. Mình đọc rồi ra câu hỏi.`};
    function fit(id,text,room,size){
      const t=$(id);
      t.textContent=text;
      t.setAttribute('font-size',Math.min(size,room/Math.max(1,text.length)/.6))
    }
    function paper(k){
      const p=$('#panel');
      p.innerHTML=PAGE[k];
      p.hidden=false;
      p.style.transform='';
      p.querySelectorAll('code').forEach(c=>c.textContent=lock.reset_command);
      run(p,phone()?[{transform:'translateY(100%)'},{transform:'none'}]:[{transform:'translate(70px,-30px) rotate(5deg)',opacity:0},{transform:'none',opacity:1}],{duration:380,easing:phone()?EASE:POP});
      p.querySelector('form').onsubmit=e=>{e.preventDefault();busy||SUBMIT[k]()};
      p.querySelectorAll('input:not([type=radio]):not([type=file])').forEach(i=>{
        const see=()=>{const c=mid(i);look(c.x-c.w*.3,c.y)};
        i.onfocus=()=>{
          see();
          rest='idle';
          if(B.dataset.awake){
            clearInterval(talker);
            clearTimeout(calmer);
            mood(rest)
          }
        };
        i.onblur=()=>{rest='idle';mood(B.dataset.awake?'idle':'sleep')};
        i.oninput=()=>{fine(i);LIVE[i.id]?.(i.value)}
      });
      if(!phone())p.querySelector(k==='makp'?'#chep':'input:not([type=file])')?.focus({preventScroll:true})
    }
    const LIVE={name:v=>{
      if(B.dataset.mode)return;
      fit('#t1',v.trim(),160,27);
      $('#it1').classList.toggle('live',!!v.trim())
    },kp:v=>{
      const i=$('#kp');
      if(i.selectionStart===v.length)i.value=v.replace(/[^0-9a-z]/gi,'').toUpperCase().slice(0,16).replace(/(.{4})(?=.)/g,'$1-')
    },subj:v=>{
      fit('#t3',v.trim(),106,30);
      $('#it3').classList.toggle('live',!!v.trim())
    }};
    const OK={};
    function fine(i){
      if(i.getAttribute('aria-invalid')){
        i.removeAttribute('aria-invalid');
        const h=$('#hint');
        h.className='h';
        h.innerHTML=OK.html||''
      }
    }
    function wrong(i,text){
      const h=$('#hint');
      if(!h.classList.contains('bad'))OK.html=h.innerHTML;
      h.className='h bad';
      h.textContent=text;
      h.setAttribute('role','alert');
      if(i){i.setAttribute('aria-invalid','true');i.focus()}
      if(B.dataset.awake){act('sad',1300);move('no')}run($('#panel'),[0,-9,7,-4,0].map(x=>({transform:`translateX(${x}px)`})),{duration:300})
    }
    // the paper flies onto the desk and becomes the thing
    async function keep(k){
      const p=$('#panel'),it=$('#it'+k),a=mid(p),b=mid(it);
      B.focus();
      root.activeElement?.blur?.();
      await run(p,[{transform:'none'},{transform:'scale(.94) rotate(-2deg)',offset:.25},{transform:`translate(${b.x-a.x}px,${b.y-a.y}px) scale(${b.w/a.w*.8}) rotate(-14deg)`}],{duration:470,easing:IN});
      p.hidden=true;
      it.classList.remove('live');
      it.classList.add('on');
      run(it,[{transform:'scale(1.35)'},{transform:'scale(.92)',offset:.55},{transform:'none'}],{duration:320,easing:'ease-out'});
      burst(b.x,b.y,10,['#fff1c4','#e9c46a','#ffa552']);
      lamp();
      act('happy',1000);
      await wait(620)
    }
    async function away(){
      const p=$('#panel');
      root.activeElement?.blur?.();
      await run(p,phone()?[{transform:'none'},{transform:'translateY(100%)'}]:[{transform:'none',opacity:1},{transform:'translateY(60px) rotate(4deg)',opacity:0}],{duration:240,easing:IN});
      p.hidden=true
    }
    function go(k){
      B.dataset.step=k;
      $('#skip').hidden=k!==4||B.dataset.mode==='cho';
      busy=false;
      if(k===5)return leave();
      say(SAY[k]());
      paper(k);
      if(k===4){$('.later').onclick=later;bindDrop()}
      if(k===3)bindBooks()
    }
    const SUBMIT={
      async 1(){
        const n=$('#name'),name=n.value.trim();
        if(!name)return wrong(n,'Nhập tên để mình khắc lên bảng tên.');
        busy=true;
        const r=await how.setName(name);
        if(!r.ok){busy=false;return wrong(n,r.text)}
        me.name=r.name;
        await keep(1);
        busy=false;
        say('Đặt mã PIN ngắn nhé. | Mỗi lần mở app, bạn gõ mã này.');
        const code=await setPin('1/3',true);
        if(code){await khoiPhuc('1/3',code);say('Xong! Quên PIN cũng không lo nữa.')}
        else say('Được, mở app là vào thẳng. | Muốn có PIN thì bật ở mục Cá nhân.');
        busy=true;
        await Promise.all([wait(1300),how.entered()]);
        me.key=true;
        go(3)
      },
      async 3(){
        const i=$('#subj'),name=i.value.trim();
        if(!name)return wrong(i,'Đặt tên môn đã, ví dụ Giải tích.');
        busy=true;
        const r=await how.addSubject(name,COLORS[me.color][0]);
        if(!r.ok){busy=false;return wrong(i,r.text)}
        me.subject=name;
        me.subjectId=r.id;
        await keep(3);
        go(4)
      },
      4(){},
      async quen(){
        const i=$('#kp'),code=i.value.replace(/[^0-9a-z]/gi,'');
        if(code.length!==16)return wrong(i,code?`Mã có 16 chữ và số, bạn mới gõ ${code.length}.`:'Gõ mã khôi phục bạn đã cất.');
        busy=true;
        const r=await how.recover(code);
        if(!r.ok){
          busy=false;
          return wrong(i,r.wait?`Sai nhiều lần. Đợi ${phut(r.wait*1000)} rồi thử lại.`:r.left?`Mã này không đúng, còn ${r.left} lần. Xem lại từng nhóm nhé.`:r.text)
        }
        await away();
        busy=false;
        say('Đúng mã rồi! | Đặt PIN mới nhé.');
        await khoiPhuc('',await setPin('',false,pin=>how.recover(code,pin)),true);
        vao()
      },
      hong(){how.quit()},
      molai(){how.quit()},
      makp(){
        if(!$('#cat').checked)return wrong(null,'Cất mã ở chỗ khác trước, rồi đánh dấu vào ô.');
        MKP()
      }
    };
    async function later(){
      if(busy)return;
      busy=true;
      act('idle',0);
      say('Được, lúc nào có tài liệu thì thả vào môn nhé.');
      await away();
      await wait(1500);
      go(5)
    }
    function bindBooks(){
      $$('.books input').forEach(r=>r.onchange=()=>{
        me.color=+r.value;
        const[a,b]=COLORS[me.color];
        B.style.setProperty('--c1',a);
        B.style.setProperty('--c2',b);
        act('happy',700)
      })
    }
    // ---- the PIN: 4 or 5 digits. Every digit lights a coal; when all are there they jump into the bowl, a wrong code comes flying back out ----
    const COAL='<svg viewBox="0 0 64 54" stroke="#0b0910" stroke-width="5" stroke-linejoin="round" stroke-linecap="round"><path class="g" d="M7 33L14 14L33 6L52 15L58 34L44 47H18Z" fill="none" stroke="#f4ead6" stroke-opacity=".65" stroke-width="4" stroke-dasharray="8 8"/><g class="v"><path d="M7 33L14 14L33 6L52 15L58 34L44 47H18Z" fill="#383048"/><path d="M15 15L28 25L33 8M28 25L22 45M28 25L56 33" fill="none" stroke="#5d5378" stroke-width="3.500"/></g><g class="s"><path d="M7 33L14 14L33 6L52 15L58 34L44 47H18Z" fill="#ff7d26"/><path d="M15 17L28 25L33 9L50 17L55 32L28 25L24 44L18 44L10 32Z" fill="#ffb13d" stroke="none"/><path d="M15 15L28 25L33 8M28 25L22 45M28 25L56 33" fill="none" stroke="#fff1c4" stroke-width="4"/></g></svg>';
    const PIN={v:'',max:4,mode:'',done:null,bo:null,save:null,den:0,dai:0},WAITS=[30,60,300,900,3600],GOI='Chọn 4 hoặc 5 số. PIN khoá app, chưa mã hoá tệp dữ liệu.';
    const phut=ms=>{
      const t=Math.max(0,Math.ceil(ms/1000));
      return`${t/60|0}:${String(t%60).padStart(2,'0')}`
    };
    const coals=()=>[...$('#than').children];
    function layCoals(n,extra){
      const t=$('#than');
      t.hidden=false;
      t.innerHTML='';
      for(let i=0;i<n+extra;i++){
        const d=document.createElement('div');
        d.innerHTML=COAL;
        d.className=i>=n?'mo':'';
        t.append(d);
        run(d,[{transform:'translateY(-160%) rotate(40deg)',opacity:0},{transform:'translateY(12%) scale(1.1,.85)',opacity:1,offset:.6},{transform:'none',opacity:1}],{duration:360,delay:i*50,easing:'ease-out',fill:'backwards'})
      }
    }
    function pinPaper(mode,title,note,step=''){
      paper('pin');
      const p=$('#panel');
      PIN.mode=mode;
      PIN.v='';
      p.querySelector('header b').textContent=title;
      p.querySelector('header small').textContent=step;
      $('#hint').textContent=note;
      PIN.step=step;
      PIN.max=mode==='new'?5:mode==='again'?PIN.first.length:lock.digits||4;
      mode==='new'?layCoals(4,1):layCoals(PIN.max,0);
      p.querySelector('.ok').hidden=mode!=='new';
      const l=p.querySelector('.link');
      l.hidden=!(mode==='open'||mode==='new'&&PIN.bo);
      l.textContent=mode==='open'?'Quên PIN?':'Bỏ qua, không dùng PIN';
      l.onclick=async()=>{
        if(busy)return;
        $('#than').hidden=true;
        if(mode==='open')return moQuen();
        busy=true;
        const r=await PIN.bo();
        if(!r.ok){busy=false;$('#than').hidden=false;return badPin(r.text)}
        await away();
        busy=false;
        PIN.done(null)
      };
      if(mode==='open'&&PIN.den>Date.now())chay();
      p.querySelectorAll('.keys button').forEach(b=>b.onclick=()=>press(b.dataset.n))
    }
    // ends with the recovery code, or null for whoever wants no PIN
    const setPin=(step,bo,save=how.setPin)=>new Promise(r=>{
      clearTimeout(PIN.ngu);
      PIN.done=r;
      PIN.save=save;
      PIN.bo=bo?how.skipPin:null;
      pinPaper('new','Đặt mã PIN',GOI,step)
    });
    // five wrong codes: the keys rest while the fuse burns, longer every time; the server keeps the clock, so opening the app again changes nothing
    function doi(seconds){
      PIN.dai=seconds*1000;
      PIN.den=Date.now()+PIN.dai;
      chay();
      run($('#panel'),[0,-9,7,-4,0].map(x=>({transform:`translateX(${x}px)`})),{duration:300})
    }
    function chay(){
      const n=$('.ngoi'),k=$('.keys'),h=$('#hint'),left=PIN.den-Date.now(),u=left/PIN.dai,w=n.firstChild,t=n.lastChild;
      n.hidden=false;
      k.inert=PIN.khoa=true;
      k.classList.add('khoa');
      h.className='h bad';
      h.textContent=PIN.dai>WAITS[0]*1000?'Vẫn chưa đúng. Đợi ngòi cháy hết rồi thử lại.':'Sai 5 lần. Đợi ngòi cháy hết rồi thử lại.';
      $('#nghe').textContent=`Đợi ${phut(left)} rồi thử lại`;
      t.textContent=phut(left);
      const W=w.offsetWidth;
      run(w.firstChild,[{transform:`scaleX(${u})`},{transform:'scaleX(0)'}],{duration:left,easing:'linear',fill:'forwards'});
      run(w.lastChild,[{transform:`translateX(${(u-1)*W}px)`},{transform:`translateX(${-W}px)`}],{duration:left,easing:'linear',fill:'forwards'});
      const id=setInterval(()=>{
        if(!n.isConnected){PIN.khoa=false;return clearInterval(id)}const l=PIN.den-Date.now();
        t.textContent=phut(l);
        if(l>0)return;
        clearInterval(id);
        PIN.khoa=k.inert=false;
        k.classList.remove('khoa');
        n.hidden=true;
        h.className='h';
        h.textContent='Thử lại được rồi. Sai nữa thì phải đợi lâu hơn.'
      },200)
    }
    function moQuen(){
      PIN.khoa=false;
      clearTimeout(PIN.ngu);
      $('#than').hidden=true;
      $('#bub').hidden=true;
      paper('quen');
      $('#panel .link').onclick=()=>busy||pinPaper('open',`Mã PIN của ${me.name}`,'')
    }
    // the recovery code is printed once; the app keeps only a salted hash of it
    let MKP;
    function khoiPhuc(step,code,cu){
      return new Promise(async r=>{
        const ma=code.split('-');
        say('Cất mã này ở chỗ khác nhé. | Đừng đưa mình, cháy mất đấy!');
        paper('makp');
        $('#panel small').textContent=step;
        if(cu)$('#hint').textContent='Mã cũ hết hiệu lực. Lần sau quên PIN thì dùng mã này. Mã chỉ hiện một lần.';
        const so=$('#mave');
        ma.forEach(m=>{
          const e=document.createElement('span');
          e.textContent=m;
          so.append(e)
        });
        run($('.ve'),[{transform:'translateY(-26px) rotate(-3deg)',opacity:0},{transform:'translateY(4px) rotate(1deg)',opacity:1,offset:.7},{transform:'none',opacity:1}],{duration:420,delay:240,fill:'backwards',easing:'ease-out'});
        [...so.children].forEach((e,i)=>run(e,[{transform:'scale(.3)',opacity:0},{transform:'scale(1.16)',opacity:1,offset:.6},{transform:'none',opacity:1}],{duration:260,delay:520+i*90,fill:'backwards',easing:'ease-out'}));
        $('#chep').onclick=async()=>{
          const t=ma.join('-');
          try{await navigator.clipboard.writeText(t)}catch{getSelection().selectAllChildren(so);document.execCommand('copy');getSelection().removeAllRanges()}$('#chep').textContent='Đã chép';
          run($('.ve'),[0,-5,5,-3,0].map(x=>({transform:`rotate(${x/3}deg)`})),{duration:280});
          B.dataset.awake&&act('happy',800)
        };
        $('#cat').onchange=()=>{
          const h=$('#hint');
          if($('#cat').checked&&h.classList.contains('bad')){
            h.className='h';
            h.removeAttribute('role');
            h.innerHTML=OK.html
          }
        };
        MKP=async()=>{
          busy=true;
          await away();
          $('#panel').replaceChildren(); // the code stays nowhere
          busy=false;
          r()
        }
      })
    }
    keys(e=>{
      if($('#panel').hidden||!$('#panel .keys')||e.ctrlKey||e.metaKey||e.altKey)return;
      const n=/^[0-9]$/.test(e.key)?e.key:e.key==='Backspace'?'x':e.key==='Enter'&&PIN.mode==='new'&&!e.composedPath()[0].closest?.('button')?'ok':'';
      if(!n||PIN.khoa)return;
      e.preventDefault();
      const b=$(`.keys [data-n="${n}"]`);
      b.classList.add('an');
      setTimeout(()=>b.classList.remove('an'),110);
      press(n)
    });
    async function press(n){
      if(busy||PIN.khoa)return;
      const c=coals(),h=$('#hint'),ok=$('.keys .ok');
      if(h.classList.contains('bad')&&n!=='x'){
        h.className='h';
        h.textContent=PIN.mode==='new'?GOI:PIN.mode==='again'?'Gõ lại đúng mã vừa đặt.':''
      }
      if(n==='x'){
        if(PIN.v){PIN.v=PIN.v.slice(0,-1);c[PIN.v.length].classList.remove('on')}ok.disabled=PIN.v.length<4;
        return
      }
      if(n==='ok'){PIN.v.length>=4&&full();return}if(PIN.v.length>=PIN.max)return;
      PIN.v+=n;
      const e=c[PIN.v.length-1],m=mid(e);
      e.classList.add('on');
      run(e,[{transform:'none'},{transform:'translateY(-42%) scale(1.12,1.05) rotate(-9deg)',offset:.4},{transform:'scale(1.12,.86)',offset:.75},{transform:'none'}],{duration:280,easing:'ease-out'});
      burst(m.x,m.y,3);
      look(m.x,m.y);
      B.dataset.awake?fire.kick(.35):(hush(),run(lean,[{transform:'none'},{transform:'translateY(-4%) scale(.96,1.05)'},{transform:'none'}],{duration:220}));
      ok.disabled=PIN.v.length<4;
      $('#nghe').textContent=`Đã nhập ${PIN.v.length} số`;
      if(PIN.v.length===PIN.max){
        busy=true;
        await wait(230);
        busy=false;
        full()
      }
    }
    async function throwIn(){
      const to=lips();
      await Promise.all(coals().filter(e=>e.classList.contains('on')).map(async(e,i)=>{
        await wait(i*75);
        const m=mid(e),f=fly(COAL.replace('class="g"','opacity="0"'),m.x,m.y,m.w);
        e.style.visibility='hidden';
        const X=to.x-m.x,Y=to.y-m.y;
        await run(f,[{transform:'translate(-50%,-50%)'},{transform:`translate(-50%,-50%) translate(${X*.55}px,${Y-m.w*2.4}px) rotate(200deg) scale(1.1)`,offset:.55,easing:'ease-in'},{transform:`translate(-50%,-50%) translate(${X}px,${Y}px) rotate(330deg) scale(.5)`}],{duration:360,easing:'ease-out'});
        f.remove();
        run($('#bowl'),[{transform:'none'},{transform:'translateY(4%) scale(1.05,.93)'},{transform:'none'}],{duration:150});
        B.dataset.awake&&fire.kick(.5)
      }))
    }
    async function spitOut(){
      answer('phu');
      const from=lips();
      run($('#bowl'),[0,-4,4,-3,2,0].map(x=>({transform:`translateX(${x}%)`})),{duration:300,easing:'linear'});
      burst(from.x,from.y,8,['#8b8fa8','#5b6079','#c9ccde']);
      await Promise.all(coals().map(async(e,i)=>{
        e.classList.remove('on');
        const m=mid(e);
        await wait(i*45);
        e.style.visibility='';
        await run(e,[{transform:`translate(${from.x-m.x}px,${from.y-m.y}px) scale(.4) rotate(-200deg)`},{transform:`translate(${(from.x-m.x)*.4}px,${from.y-m.y-m.w*1.6}px) scale(1) rotate(-90deg)`,offset:.45,easing:'ease-in'},{transform:'translateY(10%) scale(1.1,.85)',offset:.85},{transform:'none'}],{duration:420,easing:'ease-out'})
      }))
    }
    function badPin(text){
      const h=$('#hint');
      h.className='h bad';
      h.textContent=text;
      run($('#panel'),[0,-9,7,-4,0].map(x=>({transform:`translateX(${x}px)`})),{duration:300})
    }
    async function full(){
      if(busy)return;
      busy=true;
      const v=PIN.v;
      if(PIN.mode==='new'){
        PIN.first=v;
        coals().forEach((e,i)=>setTimeout(()=>e.classList.remove('on'),i*45));
        await wait(280);
        busy=false;
        pinPaper('again','Gõ lại mã PIN','Gõ lại đúng mã vừa đặt.',PIN.step);
        return
      }
      if(PIN.mode==='again'&&v!==PIN.first){
        await throwIn();
        await spitOut();
        busy=false;
        const st=PIN.step;
        pinPaper('new','Đặt mã PIN',GOI,st);
        badPin('Hai lần chưa giống nhau. Đặt lại nhé.');
        B.dataset.awake&&act('sad',1100);
        return
      }
      const asked=PIN.mode==='open'?how.unlock(v):PIN.save(v);
      await throwIn();
      answer('nuot');
      const r=await asked;
      if(!r.ok){
        await spitOut();
        PIN.v='';
        busy=false;
        if(PIN.mode==='again'){
          pinPaper('new','Đặt mã PIN',GOI,PIN.step);
          return badPin(r.text)
        }
        if(r.wait)return doi(r.wait);
        if(r.left===undefined)return badPin(r.text);
        say('Hừm… không phải mã này.');
        clearTimeout(PIN.ngu);
        PIN.ngu=setTimeout(()=>{
          if(B.dataset.awake)return;
          $('#bub').hidden=true;
          snore()
        },2300);
        return badPin(`Chưa đúng, còn ${r.left} lần.`)
      }
      PIN.v=PIN.first='';
      if(B.dataset.awake){act('happy',900);fire.kick(1.4)}
      $('#than').hidden=true;
      const going=away();
      if(PIN.mode!=='open')await going;
      busy=false;
      PIN.done(r.recovery)
    }
    // ---- feed the flame ----
    const DOC=t=>`<svg viewBox="0 0 80 100" stroke="#0b0910" stroke-width="5" stroke-linejoin="round" stroke-linecap="round"><path d="M10 4h42l24 24v62q0 6-6 6H10q-6 0-6-6V10q0-6 6-6Z" fill="#fff"/><path d="M52 4v24h24" fill="#d8ddf0"/><path d="M18 44h42M18 56h30" fill="none"/><rect x="4" y="66" width="56" height="22" rx="5" fill="#e5233a"/><text x="32" y="82" text-anchor="middle" font-size="15" font-weight="700" fill="#fff" stroke="none">${t}</text></svg>`;
    const CARD=c=>`<svg viewBox="0 0 60 84" stroke="#0b0910" stroke-width="5" stroke-linejoin="round"><rect x="3" y="3" width="54" height="78" rx="9" fill="${c}"/><text x="30" y="56" text-anchor="middle" font-size="40" font-weight="700" fill="#1c120a" stroke="none">?</text></svg>`;
    function fly(svg,x,y,w){
      const f=document.createElement('div');
      f.className='fly';
      f.style.cssText=`left:${x}px;top:${y}px;width:${w}px;transform:translate(-50%,-50%)`;
      f.innerHTML=svg;
      B.append(f);
      return f
    }
    const lips=()=>{
      const r=box($('#flame svg'));
      return{x:r.left+r.width/2,y:r.top+r.height*.8,w:r.width}
    };
    function bindDrop(){
      $('#pickf').onclick=()=>$('#file').click();
      $('#file').onchange=e=>e.target.files[0]&&eat(e.target.files[0]);
      $('#deskGuideBtn').onclick=()=>how.guide?.()
    }
    const feeding=()=>B.dataset.step==='4'&&!busy;
    B.addEventListener('dragover',e=>{
      e.preventDefault();
      if(!feeding())return;
      const p=at(e);
      look(p.x,p.y);
      if(!B.dataset.drag){
        B.dataset.drag=1;
        clearInterval(talker);
        clearTimeout(calmer);
        mood('open');
        answer('ha')
      }
    });
    B.addEventListener('dragleave',e=>{
      if(e.relatedTarget||!B.dataset.drag)return;
      delete B.dataset.drag;
      mood('idle')
    });
    B.addEventListener('drop',e=>{
      e.preventDefault();
      delete B.dataset.drag;
      const p=at(e);
      if(feeding()&&e.dataTransfer.files[0])eat(e.dataTransfer.files[0],p.x,p.y)
    });
    async function eat(file,x,y){
      const problem=how.check(file);
      if(problem)return wrong(null,problem);
      busy=true;
      const ext=file.name.split('.').pop(),job=how.feed(file,me.subjectId);
      let end=null;
      job.done.then(r=>end=r);
      $('#skip').hidden=true;
      const s=mid($('#drop'));
      x??=s.x;
      y??=s.y;
      const p=$('#panel');
      p.innerHTML=`<header><b>Tài liệu</b><small>3/3</small></header><form><p class="fn"></p><ul class="list"><li class="w"><i></i>Nhận tệp</li><li class="no"><i></i>Đọc nội dung</li><li class="no"><i></i>Viết câu hỏi</li></ul><p class="h">Tài liệu dài có thể mất vài phút. App vẫn làm tiếp nếu bạn vào trước.</p></form>`;
      p.querySelector('.fn').textContent=file.name;
      const li=$$('.list li'),tick=k=>{
        li[k].className='y';
        run(li[k].firstChild,[{transform:'scale(1.5)'},{transform:'none'}],{duration:240,easing:POP});
        if(li[k+1])li[k+1].className='w'
      };
      clearInterval(talker);
      clearTimeout(calmer);
      mood('open');
      const l=lips(),f=fly(DOC(ext.slice(0,4).toUpperCase()),x,y,74);
      await run(f,[{transform:'translate(-50%,-50%) scale(1)'},{transform:`translate(-50%,-50%) translate(${(l.x-x)*.5}px,${(l.y-y)*.5-150}px) rotate(-200deg) scale(1.25)`,offset:.5},{transform:`translate(-50%,-50%) translate(${l.x-x}px,${l.y-y}px) rotate(-360deg) scale(.12)`}],{duration:760,easing:'ease-in-out'});
      f.remove();
      mood('chew');
      move('gulp');
      burst(l.x,l.y,8,['#fff','#d8ddf0','#ffd666']);
      const taken=await job.taken;
      if(!taken.ok)return spit(taken.text);
      tick(0);
      // reading takes its time: whoever goes in now finds the questions there later
      const skip=$('#skip');
      let left=false;
      skip.hidden=false;
      skip.onclick=async()=>{
        left=true;
        skip.hidden=true;
        me.doc=file.name;
        rest='idle';
        act('happy',900);
        await away();
        go(5)
      };
      await wait(560);
      if(left)return;
      say('Nhồm nhoàm… đang đọc.');
      for(let k=0;k<6||!end&&job.step()!=='generating';k++){
        mood(k%2?'talk':'chew');
        eyes.setAttribute('d',MOOD.happy[0]);
        move('bite');
        await wait(230);
        if(calm)await new Promise(r=>setTimeout(r,230));
        if(left)return
      }
      tick(1);
      say('Để mình nghĩ câu hỏi…');
      rest='think';
      act('think',0);
      for(let k=0;k<3||!end;k++){
        const h=mid($('#flame')),q=fly('<svg viewBox="0 0 40 50"><text x="20" y="40" text-anchor="middle" font-size="44" font-weight="700" fill="#ffd666" stroke="#0b0910" stroke-width="7" paint-order="stroke">?</text></svg>',h.x+(k%3-1)*h.w*.42,h.y-h.h*.16,34);
        run(q,[{transform:'translate(-50%,-50%) scale(0)',opacity:0},{transform:'translate(-50%,-90%) scale(1.15)',opacity:1,offset:.4},{transform:'translate(-50%,-190%) scale(.8)',opacity:0}],{duration:900}).then(()=>q.remove());
        await wait(k<3?330:700);
        if(calm)await new Promise(r=>setTimeout(r,330));
        if(left)return
      }
      skip.hidden=true;
      rest='idle';
      if(!end.count)return spit(end.text);
      me.doc=file.name;
      me.count=end.count;
      await wait(420);
      tick(2);
      rest='idle';
      act('wow',1000);
      const t=mid($('#it4')),o=lips();
      await Promise.all(['#b3a4ff','#8fd3ff','#ffc04d','#ff9ac1','#7df5bd'].map(async(c,k)=>{
        await wait(k*85);
        const e=fly(CARD(c),o.x,o.y,Math.max(30,t.w*.36));
        await run(e,[{transform:'translate(-50%,-50%) scale(.2)'},{transform:`translate(-50%,-50%) translate(${(k-2)*o.w*.42}px,${-o.w*(1.05-Math.abs(k-2)*.16)}px) rotate(${(k-2)*22}deg) scale(1.15)`,offset:.45},{transform:`translate(-50%,-50%) translate(${t.x-o.x}px,${t.y-o.y}px) rotate(${(k-2)*9}deg) scale(1)`}],{duration:820,easing:'ease-in-out'});
        e.remove()
      }));
      $('#it4').classList.add('on');
      run($('#it4'),[{transform:'scale(1.3)'},{transform:'none'}],{duration:260,easing:POP});
      burst(t.x,t.y,10);
      lamp();
      say(`Xong! ${me.count} câu đầu tiên đây.`);
      act('happy',900);
      await wait(900);
      await away();
      go(5)
    }
    // it cannot eat this one: the paper comes back and says why
    function spit(text){
      rest='idle';
      go(4);
      wrong(null,text)
    }
    // ---- off to day 1 ----
    async function leave(){
      const has=me.doc;
      lamp();
      if(has||me.key)B.dataset.light=5;
      $('#bub').hidden=true;
      const p=$('#panel');
      p.innerHTML=`<header><b></b></header><form><ul class="list"></ul><button class="go">${me.count?'Vào ngày 1':'Vào Trang chủ'}</button></form>`;
      p.querySelector('header b').textContent=`Bàn học của ${me.name}`;
      [[1,'Tài khoản trên máy này'],[me.subject,me.subject?`Môn ${me.subject}`:'Môn học','Thêm sau ở Trang chủ'],[has,has?me.count?`${me.count} câu hỏi từ ${me.doc}`:`Đang viết câu hỏi từ ${me.doc}`:'Tài liệu','Thả vào môn bất cứ lúc nào']].forEach(([ok,t,miss])=>{
        const li=document.createElement('li');
        li.className=ok?'y':'no';
        li.append(document.createElement('i'));
        const s=document.createElement('span');
        s.textContent=t;
        s.style.overflowWrap='anywhere';
        if(!ok){
          const m=document.createElement('small');
          m.textContent=miss;
          s.append(m)
        }
        li.append(s);
        p.querySelector('ul').append(li)
      });
      let toi=false,voi=false;
      p.querySelector('form').onsubmit=e=>{e.preventDefault();toi?ride():voi=true};   // pressed before the cart is there: it leaves as soon as it can
      p.hidden=false;
      run(p,phone()?[{transform:'translateY(100%)'},{transform:'none'}]:[{transform:'translate(70px,-30px) rotate(5deg)',opacity:0},{transform:'none',opacity:1}],{duration:380,easing:phone()?EASE:POP});
      const c=$('#cart'),W=$('#scene').offsetWidth,wheels=(d,t)=>$$('.w').forEach(w=>run(w,[{transform:'none'},{transform:`rotate(${d}deg)`}],{duration:t}));
      c.style.opacity=1;
      wheels(720,800);
      await run(c,[{transform:`translateX(${-W*.8}px)`},{transform:'none'}],{duration:800});
      // hop from the bowl into the cart
      const fl=$('#flame'),a=mid(fl),t=mid(c),dx=t.x-a.x,dy=t.y-t.h*.33-a.h*.235-a.y,end=`translate(${dx}px,${dy}px) scale(.6)`;
      fl.style.zIndex=6;
      act('wow',800);
      await run(fl,[{transform:'none'},{transform:'scale(1.06,.9)',offset:.16},{transform:`translate(${dx*.5}px,${-a.h*.42}px) scale(.82) rotate(-10deg)`,offset:.55},{transform:end}],{duration:640,easing:'ease-in-out'});
      fl.style.transform=end;
      run(c,[{transform:'none'},{transform:'translateY(5%) scale(1.06,.9)'},{transform:'none'}],{duration:260});
      B.dataset.ride=1;
      say(`Đi thôi, ${me.name}!`);
      act('happy',0);
      const ride=async()=>{
        if(busy)return;
        busy=true;
        $('#bub').hidden=true;
        p.hidden=true;
        wheels(1440,900);
        const far=B.clientWidth*1.1;
        run(lean,[{transform:'none'},{transform:'rotate(-14deg)'}],{duration:260,fill:'forwards'});
        run(fl,[{transform:end},{transform:`translateX(${far}px) ${end}`}],{duration:900,easing:IN,fill:'forwards'});
        run(c,[{transform:'none'},{transform:`translateX(${far}px)`}],{duration:900,easing:IN,fill:'forwards'});
        await wait(420);
        curtain(me.count?'path':'home')
      };
      toi=true;
      voi&&ride()
    }
    // a wall of fire wipes the screen, and behind it stands the app
    let leaving=false;
    async function curtain(to){
      if(leaving)return;
      leaving=true;
      if(calm){await how.leave(to,me.subjectId);return close()}
      const F=$('#fire');
      F.hidden=false;
      const N=B.clientWidth<760?4:8,edge=s=>{
        let d='M-20 1000V120',w=1040/N;
        for(let k=0;k<N;k++){
          const x=-20+k*w,h=70+((k*37+s*53)%50);
          d+=`C${x+w*.08} ${120-h*.7} ${x+w*.5} ${120-h*.5} ${x+w*(.5+(s%2)*.12)} ${120-h}C${x+w*.6} ${120-h*.3} ${x+w*.95} ${120-h*.5} ${x+w} 120`
        }
        return d+'V1000Z'
      };
      F.innerHTML=['#e8421c','#ff8a2a','#ffd666','#12131c'].map((c,k)=>`<svg viewBox="0 0 1000 1000" preserveAspectRatio="none"><path d="${edge(k)}" fill="${c}" stroke="#0b0910" stroke-width="6" vector-effect="non-scaling-stroke"/></svg>`).join('');
      await Promise.all([...F.children].map((s,k)=>s.animate([{transform:'none'},{transform:'translateY(-100%)'}],{duration:620,delay:k*120,easing:'cubic-bezier(.4,0,.3,1)',fill:'forwards'}).finished));
      B.dataset.over=1; // only the wall is left
      await how.leave(to,me.subjectId);
      await F.animate([{opacity:1},{opacity:0}],{duration:240,fill:'forwards'}).finished;
      close()
    }
    // ---- opening again: same desk, the flame sleeps until the PIN is right; without a PIN it wakes by itself ----
    function ngu(){
      DEM.hidden=true;
      B.dataset.mode='login';
      B.dataset.step='login';
      B.dataset.light='d';
      $('#intro').hidden=true;
      fit('#t1',me.name,160,27);
      ['1','3','4'].forEach(k=>$('#it'+k).classList.add('on'));
      setTimeout(snore,700)
    }
    async function vao(){
      $('#bub').hidden=true;
      const day=await how.entered();
      if(day)return greet(day,1);
      say(`Mở rồi! | Vào học thôi, ${me.name}.`);
      act('happy',1100);
      await wait(900);
      curtain('home')
    }
    function pin(){
      ngu();
      if(lock.wait){PIN.den=Date.now()+lock.wait*1000;PIN.dai=(WAITS.find(w=>w>=lock.wait)||lock.wait)*1000}
      pinPaper('open',`Mã PIN của ${me.name}`,'');
      PIN.done=vao
    }
    function khongpin(){ngu();vao()}
    // the account is there but nobody chose about a PIN yet: an older installation, or the PIN was reset on this machine
    async function datlai(){
      ngu();
      say(`Chào lại, ${me.name}! | Đặt mã PIN nhé, bỏ qua cũng được.`);
      const code=await setPin('',true);
      if(code)await khoiPhuc('',code);
      vao()
    }
    function hong(){ngu();paper('hong')}
    // a backup was taken in: the server answers nothing else until the next start
    function molai(){ngu();paper('molai')}
    function door(){
      if(lock.restart)return molai();
      return({damaged:hong,new:datlai,on:pin}[lock.pin]||khongpin)()
    }
    // ---- nothing to study yet: the same desk inside the home tab, waiting for the course or the document the first visit skipped ----
    async function cho(){
      DEM.hidden=true;
      B.dataset.mode='cho';
      $('#intro').hidden=true;
      me.key=true;
      B.dataset.key=1;
      fit('#t1',me.name,160,27);
      $('#it1').classList.add('on');
      if(me.subject){
        fit('#t3',me.subject,106,30);
        $('#it3').classList.add('on')
      }
      SAY[3]=()=>'Chưa có gì để học cả. | Bạn muốn học môn gì trước?';
      wake();
      lamp();
      await wait(calm?0:420);
      go(me.subject?4:3)
    }
    // ---- a new day. After the PIN, once a day; opening again the same day goes straight in ----
    const SKY=h=>h>=5&&h<7?['#f7a072','<path d="M28 190q45-26 90-10t84-12v56q0 8-8 8H36q-8 0-8-8Z" fill="#5a4a7a" stroke="none"/><circle cx="76" cy="160" r="24" fill="#ffe29a" stroke-width="5"/>']:h>=7&&h<17?['#8fd3ff','<circle cx="158" cy="72" r="25" fill="#ffe07a" stroke-width="5"/><path d="M50 92q4-16 22-14q10-12 24-2q14-2 14 12q0 10-12 10H58q-12 0-8-6Z" fill="#fff" stroke="none"/><path d="M28 176q40-34 82-12t92-16v76q0 8-8 8H36q-8 0-8-8Z" fill="#6cc08b" stroke="none"/>']:h>=17&&h<19?['#e8743b','<circle cx="150" cy="150" r="27" fill="#ffd666" stroke-width="5"/><path d="M28 176q40-34 82-12t92-16v76q0 8-8 8H36q-8 0-8-8Z" fill="#4a2f55" stroke="none"/>']:null;
    const STAMP='<svg class="dau" viewBox="0 0 120 120" fill="none" stroke="currentColor" stroke-width="7"><circle cx="60" cy="60" r="54" fill="#f7ebd6"/><circle cx="60" cy="60" r="44" stroke-width="3.500"/><text x="60" y="57" text-anchor="middle" font-size="25" font-weight="700" fill="currentColor" stroke="none">ĐÃ</text><text x="60" y="82" text-anchor="middle" font-size="25" font-weight="700" fill="currentColor" stroke="none">HỌC</text></svg>';
    const day=k=>{
      const d=new Date();
      d.setDate(d.getDate()-k);
      return d
    },PAGE1=(d,line,done)=>{
      const e=document.createElement('div');
      e.className='to';
      e.innerHTML=`<b>${d.getDate()}</b><span>${['Chủ nhật','Thứ hai','Thứ ba','Thứ tư','Thứ năm','Thứ sáu','Thứ bảy'][d.getDay()]}</span><small>${line}</small>${done?STAMP:''}`;
      return e
    };
    // the one question of the day: the flame asks it here, so no dialog has to open later
    // ---- the mood of the day: the flame is fed (chosen by Fish, 26/12) ----
    const TAM=[['Mệt mỏi','','sleep','Ừ, nhẹ nhàng thôi nhé.',['#cf7a4c','#eaa86c','#f8d898']],['Bình thường','','idle','Ổn, vào học thôi!',['#ff7d26','#ffa63a','#ffd666']],['Hăng hái','','wow','Cháy hết mình!',['#ff4a26','#ff8a2a','#ffdc4d']]];
    async function xongTam(k,then){
      rest='idle';
      how.mood(['tired','normal','hyped'][k]);
      clearTimeout(idler);
      act(k===2?'wow':'happy',1600);
      const c=lips();
      burst(c.x,c.y,6+k*9);
      if(k===0){$('#den').classList.add('diu');B.dataset.light=3}if(k===2){
        fire.kick(2.4);
        wave();
        run(CAM,[[0,0],[-6,4],[5,-4],[-3,2],[0,0]].map(([x,y])=>({translate:`${x}px ${y}px`})),{duration:300,easing:'linear'})
      }
      const e=bulbs()[today],q=e&&mid(e);
      if(q){
        await wait(260);
        await spark(c.x,c.y-c.w*.4,q.x,q.y+q.h*.2,420);
        pop1(e);
        burst(q.x,q.y,12)
      }
      await wait(1000);
      then()
    }
    const lon=k=>{
      $('#flame').style.transformOrigin='50% 86%';
      run($('#flame'),[{transform:'none'},{transform:`scale(${[.74,1.06,1.34][k]})`,offset:.6},{transform:`scale(${[.8,1,1.22][k]})`}],{duration:520,easing:'ease-out',fill:'forwards'})
    };
    const nhan=k=>`<span class="nhan"><b>${TAM[k][0]}</b><small>${today1.sizes[k]} câu</small></span>`;
    // three kinds of fuel lie in front of the bowl; the flame eats what it is given and burns that high
    const CUI=[['<svg viewBox="0 0 120 100"><g stroke="#0b0910" stroke-width="6" stroke-linejoin="round" stroke-linecap="round"><path d="M22 84L84 34L91 42L29 93Z" fill="#e6c08a"/><path d="M80 30Q86 18 98 23Q106 32 98 42Q90 50 82 45Q74 38 80 30Z" fill="#d8402f"/></g><path d="M88 29Q92 26 96 29" stroke="#ffb3a6" stroke-width="4" fill="none" stroke-linecap="round"/><path d="M36 78L70 51" stroke="#fff0cf" stroke-width="4" stroke-linecap="round" opacity=".8"/></svg>',.2],
    ['<svg viewBox="0 0 150 100"><g stroke="#0b0910" stroke-width="6" stroke-linejoin="round" stroke-linecap="round"><path d="M26 36H120Q134 36 134 62Q134 88 120 88H26Z" fill="#8a5a35"/><ellipse cx="27" cy="62" rx="17" ry="26" fill="#f0cf98"/><path d="M84 36L92 16L108 20L104 36" fill="#8a5a35"/></g><g fill="none" stroke-linecap="round" stroke-width="4"><path d="M27 48Q36 52 34 63Q31 75 25 74Q18 70 20 60" stroke="#b98549"/><path d="M58 52H92M70 66H118M54 77H84" stroke="#5f3b20"/></g></svg>',.19],
    ['<svg viewBox="0 0 180 130"><g stroke="#0b0910" stroke-width="6" stroke-linejoin="round" stroke-linecap="round"><path d="M56 12H138Q150 12 150 32Q150 54 138 54H56Z" fill="#9c683e"/><ellipse cx="57" cy="33" rx="14" ry="21" fill="#f0cf98"/><path d="M30 52H116Q128 52 128 74Q128 98 116 98H30Z" fill="#8a5a35"/><path d="M78 74H156Q168 74 168 96Q168 120 156 120H78Z" fill="#7a4c2b"/><ellipse cx="79" cy="97" rx="15" ry="23" fill="#f0cf98"/><ellipse cx="31" cy="75" rx="15" ry="23" fill="#f7dcab"/><path d="M118 8Q108 60 126 124" fill="none" stroke-width="17"/><path d="M118 8Q108 60 126 124" fill="none" stroke="#e2483d" stroke-width="7"/></g><g fill="none" stroke-linecap="round" stroke-width="4" stroke="#b98549"><path d="M31 64Q38 68 36 77Q33 86 28 84"/><path d="M79 86Q86 90 84 99Q81 108 76 106"/><path d="M57 24Q63 28 61 35"/></g></svg>',.26]];
    async function askMood(text,then){
      busy=true;
      B.dataset.tam=1;
      if(!phone()){
        run(CAM,[{transform:'none'},{transform:'translateY(calc(-1*max(9cqh,76px)))'}],{duration:520});
        CAM.style.transform='translateY(calc(-1*max(9cqh,76px)))'
      }
      await wait(360);
      say(text.split(' | ')[0]+' | '+'Hôm nay bạn thế nào? Cho mình ăn gì đây?');
      const r=document.createElement('div');
      r.id='cui';
      r.setAttribute('role','group');
      r.setAttribute('aria-label','Hôm nay bạn thế nào?');
      r.innerHTML=CUI.map(([v,w],k)=>`<button type="button" class="nl" style="--k:${w}"><span class="nv">${v}</span>${nhan(k)}</button>`).join('');
      B.append(r);
      const N=[...r.children];
      N.forEach((b,k)=>{
        run(b.firstChild,[{transform:`translateY(-60cqh) rotate(${[-40,24,-18][k]}deg)`},{transform:'none',offset:.62,easing:'ease-out'},{transform:'translateY(-14%) rotate(4deg)',offset:.8,easing:'ease-in'},{transform:'none'}],{duration:640,delay:k*120,easing:'ease-in',fill:'backwards'});
        run(b.lastChild,[{opacity:0,transform:'scale(.6)'},{opacity:1,transform:'none'}],{duration:240,delay:520+k*120,easing:POP,fill:'backwards'})
      });
      busy=false;
      N.forEach((b,k)=>{
        const on=()=>{
          if(busy)return;
          const m=mid(b.firstChild);
          rest=['yawn','open','wow'][k];
          clearInterval(talker);
          clearTimeout(calmer);
          mood(rest);
          look(m.x,m.y);
          fire.kick([0,.5,1.4][k]);
          run(b.firstChild,[{transform:'none'},{transform:'translateY(-12%) rotate(-5deg)',offset:.4},{transform:'rotate(4deg)',offset:.7},{transform:'none'}],{duration:420})
        };
        b.onpointerenter=b.onfocus=on;
        b.onpointerleave=b.onblur=()=>{
          if(busy)return;
          rest='idle';
          mood('idle')
        };
        b.onclick=async()=>{
          if(busy)return;
          busy=true;
          clearTimeout(idler);
          clearInterval(talker);
          clearTimeout(calmer);
          const m=mid(b.firstChild),l=lips();
          mood('open');
          $('#bub').hidden=true;
          b.style.visibility='hidden';
          r.classList.add('xong');
          const f=fly(CUI[k][0],m.x,m.y,m.w);
          f.style.zIndex=15;
          await run(f,[{transform:'translate(-50%,-50%)'},{transform:`translate(-50%,-50%) translate(${(l.x-m.x)*.5}px,${l.y-m.y-170}px) rotate(-190deg) scale(1.1)`,offset:.5},{transform:`translate(-50%,-50%) translate(${l.x-m.x}px,${l.y-m.y}px) rotate(-360deg) scale(.14)`}],{duration:720,easing:'ease-in-out'});
          f.remove();
          mood('chew');
          move('gulp');
          burst(l.x,l.y,8,['#e6c08a','#8a5a35','#ffd666']);
          for(let i=0;i<1+k;i++){await wait(230);move('bite')}await wait(200);
          k===1||fire.colors(TAM[k][4]);
          lon(k);
          say(TAM[k][3]);
          await xongTam(k,then)
        }
      })
    }
    const SO={0:[76,'M38 12Q64 12 64 54Q64 96 38 96Q12 96 12 54Q12 12 38 12Z','M7.500 48Q8.500 27 20 14'],1:[54,'M12 30L33 12V96','M28.500 24V60'],2:[74,'M14 32Q18 12 38 12Q60 13 60 34Q60 54 14 95H63','M14 22Q22 8 36 8'],3:[72,'M13 21Q22 12 35 12Q56 13 56 31Q56 50 33 52Q60 54 60 74Q60 96 35 96Q18 96 10 85','M16 14Q26 7 38 8'],4:[80,'M52 96V12L12 70H70','M44 17L20 52'],5:[72,'M58 13H21L17 50Q26 44 36 44Q60 45 60 70Q60 96 34 96Q18 96 10 86','M17 20L14 42'],6:[76,'M56 17Q44 8 30 20Q12 38 12 66Q12 96 38 96Q63 96 63 71Q63 47 39 47Q20 47 13 66','M7.500 62Q8 36 24 20'],7:[70,'M11 13H60Q36 50 30 96','M12 8.500H44'],8:[76,'M38 51Q14 48 15 31Q17 12 38 12Q59 12 61 31Q62 48 38 51Q11 54 11 75Q12 96 38 96Q64 96 65 75Q65 54 38 51Z','M10.500 30Q13 14 26 9'],9:[76,'M63 42Q56 61 37 61Q13 61 13 36Q13 12 38 12Q64 12 64 42Q64 70 46 88Q34 99 20 91','M8.500 40Q8 20 22 11']};
    // the days in a row jump up from behind the desk, like the name did
    function days(n,first){
      const e=$('#so'),d=String(n);
      e.innerHTML='<svg width="0" height="0" style="position:absolute"><linearGradient id="gLua2" gradientUnits="userSpaceOnUse" x1="0" y1="6" x2="0" y2="100"><stop stop-color="#ffe27a"/><stop offset=".45" stop-color="#ffab3d"/><stop offset="1" stop-color="#ff6f2c"/></linearGradient></svg>'+[...d].map((c,i)=>{
        const[w,p,b]=SO[c];
        return`<span style="--w:${w};--r:${[-4,3,-3][i%3]}deg"><svg viewBox="0 0 ${w} 112">${[10,5,0].map(y=>`<path class="v" d="${p}" transform="translate(0 ${y})"/>`).join('')}<path class="c" d="${p}" transform="translate(0 6)"/><path class="m" d="${p}"/><path class="b" d="${b}"/></svg></span>`
      }).join('')+`<b>${first?'ngày đầu':'ngày liền'}</b>`;
      if(d.length>2)e.style.setProperty('--u','calc(var(--H)*.0016)');
      [...e.querySelectorAll('span')].forEach((s,i)=>{
        run(s,[{transform:'translateY(118%)'},{transform:'translateY(-16%) scale(.94,1.1)',offset:.3},{transform:'scale(1.1,.84)',offset:.52},{transform:'scale(.98,1.04)',offset:.76},{transform:'none'}],{duration:460,delay:i*90,easing:'ease-out',fill:'backwards'})
      });
      run(e.lastChild,[{transform:'scale(0) rotate(20deg)'},{transform:'none'}],{duration:260,delay:330,easing:POP,fill:'backwards'})
    }
    // ten lamps on a wire: the last days of the streak, and today's, dark until the mood is chosen
    const DEN=[['#ffd666','#ffb52e'],['#ff9ac1','#f2618f'],['#8fd3ff','#4a9df0'],['#7df5bd','#2fbf8a'],['#b3a4ff','#8069f0']],bulbs=()=>[...$('#den').querySelectorAll('div')];
    let today=0;
    function wire(n){
      const Y=x=>{
        const l=x<50,u=l?x/50:(x-50)/50;
        return(l?mix(8.5,5.5,u):mix(5.5,8.5,u))+(phone()?5:7.5)*4*u*(1-u)*.95
      },L=[4,13.5,23,32.5,42,58,67.5,77,86.5,96];
      today=Math.min(n,8);
      let d='';
      for(let x=0;x<=100;x+=2)d+=`${x?'L':'M'}${x} ${x===50?5.5:Y(x)}`;
      $('#den').innerHTML=`<svg viewBox="0 0 100 22" preserveAspectRatio="none"><path d="${d}" fill="none" stroke="#0b0910" stroke-width="5" vector-effect="non-scaling-stroke"/></svg>`+L.map((x,i)=>{
        const[a,b]=DEN[i%5];
        return`<div style="left:${x}%;top:${Y(x)}vh;--g:${a}"><svg viewBox="0 0 44 62" stroke="#0b0910" stroke-width="4.5" stroke-linejoin="round" stroke-linecap="round"><path d="M22 20C36 20 40 32 38 41C36 51 29 58 22 58C15 58 8 51 6 41C4 32 8 20 22 20Z" fill="#3a3452"/><g class="s"><path d="M22 20C36 20 40 32 38 41C36 51 29 58 22 58C15 58 8 51 6 41C4 32 8 20 22 20Z" fill="${a}"/><path d="M33 26Q39 34 35 44Q31 53 22 55Q32 44 33 26Z" fill="${b}" stroke="none"/><path d="M13 32Q11 38 14 44" fill="none" stroke="#fff" stroke-width="4"/></g><rect x="13" y="4" width="18" height="17" rx="4" fill="#6b4a32"/></svg></div>`
      }).join('')
    }
    const pop1=(e,ms=0)=>setTimeout(()=>{
      e.classList.add('on');
      run(e,[{transform:'rotate(-16deg) scale(1.3)'},{transform:'rotate(11deg)',offset:.4},{transform:'rotate(-6deg)',offset:.7},{transform:'none'}],{duration:620,easing:'ease-out'})
    },calm?0:ms);
    const wave=()=>bulbs().forEach((e,i)=>setTimeout(()=>run(e,[{transform:'none'},{transform:'translateY(-22%) scale(1.25)'},{transform:'rotate(8deg)'},{transform:'none'}],{duration:420,easing:'ease-out'}),i*45));
    function desk(){
      DEM.hidden=true;
      hush();
      B.dataset.mode='back';
      B.dataset.step='back';
      B.dataset.light='d';
      $('#intro').hidden=true;
      fit('#t1',me.name,160,27);
      fit('#t3',today1.subject,106,30);
      today1.colors.forEach((c,i)=>B.style.setProperty('--c'+(i+1),c));
      ['1','3','4'].forEach(k=>$('#it'+k).classList.add('on'));
      me.key=true;
      B.dataset.key=1;
      const s=SKY(new Date().getHours());
      if(s){$('#troi').setAttribute('fill',s[0]);$('#canh').innerHTML=s[1]}
    }
    const thang=d=>`Tháng ${d.getMonth()+1}`,thud=()=>['#bowl','#bowlb'].forEach(s=>run($(s),[{transform:'none'},{transform:'translateY(8%) scale(1.1,.83)'},{transform:'translateY(-5%) scale(.96,1.06)'},{transform:'none'}],{duration:420,easing:'ease-out'}));
    // three ways to deal with yesterday's page, another one every day
    const ACTS=[
    // jumps up, bites the page off the calendar and somersaults back into the bowl
    async top=>{
      const f=$('#flame'),a=mid(top),c=mid(f),dx=a.x-c.x,dy=a.y+a.h*.18-c.y,up=`translate(${dx}px,${dy}px) scale(.86,1.08)`;
      f.style.zIndex=13;
      mood('open');
      look(a.x,a.y);
      fire.kick(1.2);
      await run(f,[{transform:'none',easing:'ease-out'},{transform:'translateY(7%) scale(1.2,.76)',offset:.38,easing:'cubic-bezier(.2,.7,.3,1)'},{transform:up}],{duration:620,fill:'forwards'});
      mood('chew');
      answer('nhai');
      burst(a.x,a.y,14,['#fffaf0','#e6d6b2','#c2371f']);
      run(top,[{transform:'none'},{transform:'translateY(8%) rotate(10deg) scale(.72)',offset:.5},{transform:'translateY(34%) rotate(-24deg) scale(.04)'}],{duration:230,easing:'ease-in',fill:'forwards'}).then(()=>top.remove());
      run($('#lich'),[0,-4,3,-2,0].map(r=>({transform:`rotate(${r}deg)`})),{duration:420});
      await wait(150);
      await run(f,[{transform:up},{transform:`translate(${dx-40}px,${dy*.92}px) rotate(-130deg) scale(.86)`,offset:.35},{transform:`translate(-14px,${dy*.4}px) rotate(-290deg) scale(.95,1.05)`,offset:.72},{transform:'rotate(-360deg)'}],{duration:620,easing:'cubic-bezier(.45,.05,.8,.6)',fill:'forwards'});
      f.getAnimations().forEach(x=>x.cancel());
      f.style.zIndex=''
    },
    // the page glides off, the flame jumps on and rides it round the room
    async top=>{
      const f=$('#flame'),a=mid(top),c=mid(f),S=box($('#scene')),w=S.width,ph=phone(),P=[[a.x,a.y],[c.x-w*.16,c.y-w*.1],[c.x-w*(ph?.34:.4),c.y+w*.04],[c.x-w*.2,c.y+w*.14],[c.x+w*.1,c.y+w*.1],[c.x+w*(ph?.32:.42),c.y-w*.06],[c.x+w*.36,c.y-w*.26],[c.x+w*.08,c.y-w*.3],[c.x-w*.03,c.y-w*.12],[c.x,c.y+w*.06]],N=36,Q=[];
      for(let i=0;i<=N;i++){
        const u=i/N*(P.length-1),k=Math.min(P.length-2,u|0),v=u-k,g=j=>P[lim(j,0,P.length-1)],h=d=>{
          const[p0,p1,p2,p3]=[g(k-1)[d],g(k)[d],g(k+1)[d],g(k+2)[d]];
          return .5*(2*p1+(p2-p0)*v+(2*p0-5*p1+4*p2-p3)*v*v+(3*p1-p0-3*p2+p3)*v*v*v)
        };
        Q.push([h(0),h(1)])
      }
      const tilt=i=>{
        const[x0,y0]=Q[Math.max(0,i-1)],[x1,y1]=Q[Math.min(N,i+1)],d=Math.atan2(y1-y0,x1-x0)*57.3;
        return Math.abs(d)>90?(d>0?d-180:d+180):d
      };
      f.style.zIndex=14;
      top.style.zIndex=13;
      top.style.transformOrigin='50% 50%';
      mood('wow');
      answer('wow');
      look(a.x,a.y);
      fire.kick(1);
      await run(top,[{transform:'none'},{transform:'perspective(520px) rotateX(-40deg)'}],{duration:220,easing:'ease-in',fill:'forwards'});
      const ms=1750;
      mood('happy');
      const go3=[0,.25,.5,.75].map(k=>setTimeout(()=>fire.wind(k<.5?1:-1),k*ms));
      run(top,Q.map(([x,y],i)=>({transform:`translate(${x-a.x}px,${y-a.y}px) rotate(${tilt(i)}deg) scale(${mix(.8,.62,i/N)},${mix(.8,.2,Math.min(1,i/6))})`})),{duration:ms,easing:'cubic-bezier(.35,.1,.6,.95)',fill:'forwards'});
      await run(f,Q.map(([x,y],i)=>{
        const k=Math.min(1,i/6),j=c.y-f.offsetHeight*.02;
        return{transform:i<5?`translate(${mix(0,x-c.x,soft(i/5))}px,${mix(0,y-j-f.offsetHeight*.42,soft(i/5))-60*Math.sin(i/5*3.14)}px) scale(.72)`:`translate(${x-c.x}px,${y-j-f.offsetHeight*.42}px) rotate(${tilt(i)*.7}deg) scale(.72)`}
      }),{duration:ms,easing:'cubic-bezier(.35,.1,.6,.95)',fill:'forwards'});
      go3.forEach(clearTimeout);
      await run(f,[{transform:`translate(0,${w*.06-f.offsetHeight*.42}px) scale(.72)`},{transform:`translateY(-34%) rotate(200deg) scale(.86)`,offset:.5},{transform:'rotate(360deg)'}],{duration:380,easing:'ease-in',fill:'forwards'});
      f.getAnimations().forEach(x=>x.cancel());
      f.style.zIndex='';
      run(top,[{opacity:1},{opacity:0}],{duration:120}).then(()=>top.remove());
      top.style.visibility='hidden'
    },
    // takes a deep breath, burns the page with one shot and fires two rockets after it
    async top=>{
      const a=mid(top),S=box($('#scene')),m=lips(),bang=(x,y,n,c)=>{
        burst(x,y,n,c);
        burst(x,y,n>>1,['#fff','#fff1c4']);
        const r=document.createElement('i');
        r.className='ring';
        r.style.cssText=`left:${x}px;top:${y}px;border-color:${c[0]}`;
        B.append(r);
        r.animate([{transform:'scale(.2)',opacity:1},{transform:'scale(2.1)',opacity:0}],{duration:560,easing:EASE}).onfinish=()=>r.remove();
        wave()
      };
      const shot=async(x,y,c)=>{
        mood('open');
        answer('phu');
        run(lean,[{transform:'scale(1.12,.9)'},{transform:'scale(.92,1.14)',offset:.4},{transform:'none'}],{duration:260});
        fire.kick(1.1);
        await spark(m.x,m.y-m.w*.2,x,y,340);
        bang(x,y,20,c)
      };
      mood('shut');
      look(a.x,a.y);
      await run(lean,[{transform:'none'},{transform:'scale(1.22,1.16)'}],{duration:520,easing:'ease-out'});
      await shot(a.x,a.y,['#c2371f','#fffaf0','#ffd666']);
      top.remove();
      run($('#lich'),[0,-5,4,-2,0].map(r=>({transform:`rotate(${r}deg)`})),{duration:460});
      await wait(120);
      await shot(S.left+S.width*(phone()?.2:.14),S.top+S.height*.05,['#8fd3ff','#7df5bd','#b3a4ff']);
      await wait(60);
      await shot(S.left+S.width*.84,S.top+S.height*.02,['#ff9ac1','#ffd666','#8fd3ff'])
    }];
    let canh=0,idler,today1;
    // while it waits for the answer the flame does not sit still
    function fidget(){
      clearTimeout(idler);
      if(calm)return;
      idler=setTimeout(()=>{
        if(!$('#cui')||busy)return;
        if(rest==='idle'){
          const k=Math.random()*4|0,m=mid($('#flame'));
          if(k===0)act('happy',800,true);
          else if(k===1){
            const e=bulbs()[today],p=mid(e);
            look(p.x,p.y);
            run(e,[{transform:'none'},{transform:'rotate(12deg)'},{transform:'rotate(-9deg)'},{transform:'none'}],{duration:700})
          }
          else if(k===2){
            mood('shut');
            run(lean,[{transform:'none'},{transform:'rotate(8deg) scale(1.1,1.08)',offset:.55},{transform:'rotate(-12deg) scale(.94,1.05)',offset:.7},{transform:'none'}],{duration:760});
            setTimeout(()=>{
              burst(m.x-m.w*.2,m.y+m.h*.1,12);
              fire.kick(1.3,-1);
              mood('idle')
            },470)
          }else{
            const c=mid($('#so'));
            look(c.x,c.y);
            fire.kick(.8,-.4)
          }
        }
        fidget()
      },2600+Math.random()*1800)
    }
    // day: what the app knows about the person's days (greetingFacts in new-day.js)
    function greet(day,lit){
      today1=day;
      return day.missed?lost():back(lit)
    }
    async function back(lit){
      desk();
      let left=false;
      const leave=()=>{
        if(left)return;
        left=true;
        clearTimeout(idler);
        curtain('home')
      },n=Math.max(1,today1.streak);
      wire(today1.streak-(today1.studied?1:0));
      const L=$('#lich'),top=PAGE1(day(1),today1.yesterday?'':thang(day(1)),today1.yesterday);
      L.prepend(PAGE1(day(0),thang(day(0))),top);
      const s=$('#skip');
      s.hidden=false;
      s.textContent='Vào luôn';
      // gone past without an answer: nothing is stored, the server asks once a day, and lessons take the middle amount
      const past=()=>busy||left||leave();
      s.onclick=past;
      keys(e=>e.key==='Escape'&&past());
      if(lit){
        clearTimeout(PIN.ngu);
        mood('peek');
        await wait(600)
      }else{
        mood('sleep');
        calm||setTimeout(snore,150);
        await wait(1300)
      }
      if(left)return;
      wake();
      B.dataset.light=5;
      for(let i=0;i<today;i++)pop1(bulbs()[i],180+i*70);
      await wait(900);
      if(left)return;
      clearTimeout(calmer);
      top.style.zIndex=12;
      L.style.zIndex=4;
      await ACTS[calm?0:canh](top);
      calm&&top.remove();
      L.style.zIndex='';
      if(left)return;
      thud();
      fire.kick(1.7);
      act('happy',900);
      const m=lips();
      burst(m.x,m.y,12);
      days(n,!today1.streak);
      await wait(620);
      if(left)return;
      const h=new Date().getHours();
      askMood(`${h<4?'Khuya rồi':'Chào buổi '+(h<11?'sáng':h<14?'trưa':h<18?'chiều':'tối')}, ${me.name}! | Hôm nay bạn thế nào?`,leave);
      fidget()
    }
    // the streak is gone: the missed days fall next to a cold bowl, and it asks for a new light
    async function lost(){
      desk();
      wire(0);
      const L=$('#lich'),n=Math.min(6,today1.missed+1),pages=[];
      L.prepend(PAGE1(day(0),thang(day(0))));
      for(let k=1;k<=n;k++){
        const p=PAGE1(day(k),k===today1.missed+1?'':thang(day(k)),k===today1.missed+1);
        p.style.zIndex=k;
        L.insertBefore(p,L.lastElementChild);
        pages.unshift(p)
      }
      const ask=()=>{
        say(`Lạnh quá… ${today1.missed} ngày rồi. Sưởi cho mình nhé?`);
        const r=document.createElement('div');
        r.className='row';
        r.innerHTML='<button class="go">Thắp lại</button><button class="later">Vào Trang chủ</button>';
        $('#bub').append(r);
        const[a,b]=r.children;
        b.onclick=()=>busy||curtain('home');
        a.onclick=async()=>{
          if(busy)return;
          busy=true;
          const q=mid(a),f=mid($('#flame'));
          $('#bub').hidden=true;
          r.remove();
          mood('peek');
          await spark(q.x,q.y,f.x,f.y+f.h*.22);
          wake();
          B.dataset.light=4;
          await wait(700);
          days(1,true);
          await wait(500);
          busy=false;
          $('#bub').hidden=false;
          askMood('Cháy lại rồi! | Hôm nay bạn thế nào?',()=>curtain('study'));
          fidget()
        }
      };
      const S=box($('#scene')),SPOT=[[.665,.9,-16],[.125,.93,12],[.82,.93,8],[.335,.76,-9],[.93,.86,20],[.03,.83,-20]];
      L.style.zIndex=6;
      await wait(420);
      await Promise.all(pages.map(async(p,i)=>{
        const a=mid(p),[x,y,g]=SPOT[i],X=S.left+S.width*x-a.x,Y=S.top+S.height*y-a.y,end=`translate(${X}px,${Y}px) rotate(${g}deg) scale(.4,.27)`;
        p.style.transformOrigin='50% 50%';
        await wait(i*170);
        if(i===0)mood('peek');
        p.style.zIndex=20+i;
        await run(p,[{transform:'none'},{transform:'perspective(520px) rotateX(-30deg)',offset:.16},{transform:`translate(${X*.3+40}px,${Y*.34}px) rotate(${g*1.6}deg) scale(.8)`,offset:.45},{transform:`translate(${X*.75-24}px,${Y*.72}px) rotate(${-g}deg) scale(.58)`,offset:.74},{transform:end}],{duration:900,easing:'ease-in-out',fill:'forwards'});
        p.style.transform=end
      }));
      mood('sad');
      await wait(200);
      ask();
      setTimeout(()=>B.dataset.awake||(mood('sleep'),snore()),1500)
    }
    keys(e=>{
      if(e.key==='Escape'&&B.dataset.mode==='back'&&$('#bub .later')&&!busy)curtain('home')
    });
    $('#skip').onclick=async()=>{
      if(busy)return;
      busy=true;
      await away();
      go(5)
    };
    const FINE=matchMedia('(hover:hover) and (pointer:fine)').matches;
    $('#light').innerHTML=`<svg class="tay" viewBox="0 0 54 60" aria-hidden="true" stroke="#0b0910" stroke-width="5" stroke-linejoin="round" stroke-linecap="round" fill="#fff6e0">${FINE?'<path d="M13 5V45L22.500 36.500L29.500 53L38 49.500L31 33.500L43.500 32.500Z"/>':'<path d="M19 33V11a5.500 5.500 0 0 1 11 0V26l12.500 3.500q6 2 5 8.500l-3 13q-1 5-6 5H26q-4 0-6.500-3.500L8 39q-3-5 1-7.500t7 1.500Z"/>'}</svg>${FINE?'Click':'Nhấn'} vào màn hình`;
    const first=()=>B.dataset.step==='0'&&!B.dataset.mode;
    $('#light').onclick=e=>first()&&light(e);
    B.addEventListener('pointerdown',e=>first()&&light(e));
    keys(e=>first()&&(e.key==='Enter'||e.key===' ')&&light(e));
    mood('sleep');
    canh=how.day%3;
    if(how.scene==='film')name();
    else if(how.scene==='door')door();
    else if(how.scene==='greet')greet(how.today);
    else cho();
    return{stop(){
      [talker,idler,snorer,calmer,PIN.ngu].forEach(clearTimeout);
      FILM?.fire.stop();
      FILM=null;
      fire.stop()
    }}
  }

  root.FocusDeskDesk = { open };
})(window);
