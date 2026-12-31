/**
 * FocusDeskCorner - Góc học: the room with the student card, the boss shelf, the books and the drawers (sound, lessons, mood,
 * PIN, backup, about). Approved by Fish on 26/12/2026; drawing, words and movement stay as approved, and so do the short names
 * (what was agreed: docs/design/ui8/goc-hoc). It lives in a shadow root like views/desk.js: its styles (css/corner.css) and ids
 * touch nothing of the app, and everything it shows or asks for comes in `how` (views/profile-page.js).
 */
(function (root) {
  "use strict";

  const ROOM = `<link rel="stylesheet" href="/css/corner.css">
<div class="body"><div class="cuon">
<main id="phong">
<h1 class="an">Cá nhân</h1>
<svg id="tuong" aria-hidden="true"><defs><pattern id="br" width="300" height="210" patternUnits="userSpaceOnUse"><path d="M20 30h64M36 48h64M190 112h70M172 130h64M80 178h50" stroke="#2b2547" stroke-width="5" stroke-linecap="round"/></pattern></defs><rect width="100%" height="100%" fill="url(#br)"/></svg>
<div id="toi"></div>
<div id="khung">
 <section class="o treo" id="treo" style="--x:0;--y:62;--w:392" aria-label="Thẻ học viên">
  <svg class="day" viewBox="0 0 392 120" aria-hidden="true" stroke="#0b0910" stroke-linejoin="round"><path d="M92-40L178 72M300-40L214 72" stroke-width="34"/><path d="M92-40L178 72M300-40L214 72" stroke="#ff8a2a" stroke-width="24"/><path d="M92-40L178 72M300-40L214 72" stroke="#ffd666" stroke-width="4" stroke-dasharray="9 11"/><rect x="164" y="54" width="64" height="24" rx="7" fill="#b9bdd4" stroke-width="5"/><path d="M196 78v22" stroke-width="17"/><path d="M196 78v24" stroke="#d8ddf0" stroke-width="8"/><circle cx="196" cy="66" r="4" fill="#0b0910"/></svg>
  <div class="the" id="the">
   <div class="mat truoc"><svg class="van" aria-hidden="true"><defs><pattern id="vn" width="120" height="26" patternUnits="userSpaceOnUse"><path d="M0 13q15-13 30 0t30 0 30 0 30 0M0 19q15-13 30 0t30 0 30 0 30 0" fill="none" stroke="#e3c896" stroke-width="1.300"/></pattern></defs><rect width="100%" height="100%" fill="url(#vn)"/></svg>
    <div class="bang"><b><svg viewBox="0 0 64 72" aria-hidden="true"><path fill="#ff7d26" d="M33 4C36 18 54 24 54 45C54 59 44 68 32 68C19 68 10 59 10 47C10 39 15 33 20 29C21 35 24 37 27 37C25 25 28 13 33 4Z"/><path fill="#ffd666" d="M32 31C35 40 46 43 46 53C46 61 39 65 32 65C24 65 18 61 18 54C18 48 24 45 25 41C28 44 30 43 32 31Z"/></svg>FocusDesk</b></div>
    <div class="than"><h2>THẺ HỌC VIÊN</h2>
     <div class="ai"><button class="anhb" id="anhb" data-to="anh" aria-label="Đổi ảnh thẻ"><span class="anh" id="anh"></span><svg class="chup" viewBox="0 0 64 64" aria-hidden="true" stroke="#0b0910" stroke-width="4.500" stroke-linejoin="round" stroke-linecap="round"><circle cx="32" cy="32" r="29" fill="#ffa552"/><path d="M16 24h7l4-6h10l4 6h7q3 0 3 3v17q0 3-3 3H16q-3 0-3-3V27q0-3 3-3Z" fill="#fff6e0"/><circle cx="32" cy="35" r="7" fill="#8fd3ff"/></svg></button><div class="ten"><strong id="ten"></strong><span class="cap"><svg viewBox="0 0 48 48" aria-hidden="true"><circle cx="24" cy="24" r="21" fill="#ffc04d" stroke="#0b0910" stroke-width="4"/><circle cx="24" cy="24" r="14.500" fill="none" stroke="#0b0910" stroke-width="2.500"/><path d="M24 14l3.200 6.600 7.200 1-5.200 5 1.300 7.200L24 30.300l-6.500 3.500 1.300-7.200-5.200-5 7.200-1Z" fill="#fff6e0" stroke="#0b0910" stroke-width="2.500" stroke-linejoin="round"/></svg><span id="cap"></span></span></div></div>
     <div class="exp"><div class="thanh" id="thanh"><i></i></div><p><span><b data-n="exp"></b>/<span id="moc"></span> EXP</span><span id="thieu"></span></p></div>
     <dl><div><dt>Câu đã làm</dt><dd data-n="lam"></dd></div><div><dt>Trả lời đúng</dt><dd><span data-n="dung"></span>%</dd></div><div><dt>Chuỗi ngày học</dt><dd><span data-n="chuoi"></span> ngày</dd></div><div><dt>Kỷ lục</dt><dd><span data-n="dai"></span> ngày</dd></div></dl><p class="trongthe">Làm xong bài đầu tiên, thẻ sẽ in số câu và chuỗi ngày của bạn.</p>
     <div class="chan"><div class="ma"><div id="ma" role="img" aria-label="Mã vạch 60 ngày gần nhất, vạch dày là ngày học nhiều"></div><small>60 ngày gần nhất</small></div><button class="xoay" id="xoay1"><svg class="ic" viewBox="0 0 64 64" aria-hidden="true"><path d="M9 26Q14 11 32 10Q46 10 53 20M55 38Q50 53 32 54Q18 54 11 44"/><path d="M55 8Q54 14 54 21Q47 22 41 21M9 56Q10 50 10 43Q17 42 23 43"/></svg>Lật thẻ</button></div></div>
    <svg class="dau" id="dau" viewBox="0 0 120 120" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="6"><g class="xong"><circle cx="60" cy="60" r="54" fill="#f7ebd6"/><circle cx="60" cy="60" r="45" stroke-width="3"/><text x="60" y="57" text-anchor="middle" font-size="22" font-weight="700" fill="currentColor" stroke="none">ĐÃ HỌC</text><text id="ngaydau" x="60" y="79" text-anchor="middle" font-size="19" font-weight="700" fill="currentColor" stroke="none"></text></g><g class="cho"><circle cx="60" cy="60" r="54" stroke-width="5" stroke-dasharray="11 10" fill="#f4ead6ee"/><text id="con" x="60" y="56" text-anchor="middle" font-size="21" font-weight="700" fill="#5d4c33" stroke="none"></text><text x="60" y="79" text-anchor="middle" font-size="16" font-weight="600" fill="#5d4c33" stroke="none">hôm nay</text></g></svg>
   </div>
   <div class="mat sau" inert><svg class="van" aria-hidden="true"><rect width="100%" height="100%" fill="url(#vn)"/></svg><div class="tu"></div>
    <div class="than">
     <div class="muc"><svg class="ic" viewBox="0 0 64 64" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="5.500" stroke-linejoin="round"><path d="M12 9h40q4 0 4 4v38q0 4-4 4H12q-4 0-4-4V13q0-4 4-4Z"/><path d="M20 22h.1M32 22h.1M44 22h.1M20 33h.1M32 33h.1M44 33h.1M32 44h.1" stroke-width="7.500" stroke-linecap="round"/></svg><span><b>Mã PIN</b><small id="pinn"></small></span><button class="nho" id="pinb" data-to="pin"></button></div>
     <div class="muc"><svg class="ic" viewBox="0 0 64 64" aria-hidden="true"><path d="M32 8V41M19 29Q26 35 32 42Q38 35 45 29"/><path d="M9 41Q8 49 10 56Q32 59 54 56Q56 49 55 41"/></svg><span><b>Sao lưu</b><small>Bài làm và tài liệu</small></span><button class="nho" data-to="saoluu" aria-label="Mở sao lưu">Mở</button></div>
     <div class="muc"><svg class="ic" viewBox="0 0 64 64" aria-hidden="true"><path class="m" d="M32 8Q45 14 57 21Q45 29 32 34Q19 29 7 21Q19 14 32 8Z"/><path d="M8 33Q20 41 32 46Q44 41 56 33"/><path d="M8 45Q20 53 32 58Q44 53 56 45"/></svg><span><b id="tep"></b><small id="cho"></small></span></div>
     <div class="muc" id="khoaapp"><svg class="ic" viewBox="0 0 64 64" aria-hidden="true"><path class="m" d="M12 30Q32 27 52 30Q54 43 51 56Q32 59 13 56Q10 43 12 30Z"/><path d="M20 28Q18 8 32 7Q46 8 44 28"/><path d="M32 40V47"/></svg><span><b>Khoá app</b><small>Gõ PIN để mở lại</small></span><button class="nho" data-go="pin">Khoá</button></div>
     <p class="rieng">Dữ liệu chỉ nằm trên máy này. PIN khoá app, chưa mã hoá tệp dữ liệu.</p>
     <div class="chan" style="justify-content:flex-end"><button class="xoay" id="xoay2"><svg class="ic" viewBox="0 0 64 64" aria-hidden="true"><path d="M9 26Q14 11 32 10Q46 10 53 20M55 38Q50 53 32 54Q18 54 11 44"/><path d="M55 8Q54 14 54 21Q47 22 41 21M9 56Q10 50 10 43Q17 42 23 43"/></svg>Lật lại</button></div></div>
   </div>
  </div>
 </section>

 <div class="o cuaso" style="--x:486;--y:38;--w:178" aria-hidden="true"><svg viewBox="0 0 230 280" stroke="#0b0910" stroke-width="7" stroke-linejoin="round" stroke-linecap="round"><rect x="8" y="8" width="214" height="244" rx="16" fill="#6b4a32"/><rect id="troi" x="28" y="28" width="174" height="204" rx="8"/><g id="canh" stroke="none"></g><rect x="28" y="28" width="174" height="204" rx="8" fill="none"/><path d="M115 28v204M28 130h174" stroke-width="17"/><path d="M115 28v204M28 130h174" stroke="#6b4a32" stroke-width="7"/><rect x="0" y="246" width="230" height="22" rx="8" fill="#8a5a3a"/></svg></div>
 <button class="o lich" id="lich" style="--x:716;--y:62;--w:132"><span class="to" style="display:block"><span class="bloc"><b id="ngay"></b><span id="thuw"></span><small id="thang"></small></span><i class="gay"></i></span></button>
 <section class="o ke" style="--x:884;--y:74;--w:596" aria-label="Boss đã hạ"><div class="hop" id="hop"></div><div class="vanke"><span class="bien" id="bien"></span></div></section>

 <div class="o" id="quang" style="--x:530;--y:-30;--w:900" aria-hidden="true"><i></i></div>
 <section class="o dodac" style="--x:470;--y:312;--w:1010" aria-label="Bàn học">
  <div class="gia" id="gia"></div>
  <div class="lua"><svg class="cuib" viewBox="0 0 230 110" stroke="#0b0910" stroke-width="6" stroke-linejoin="round" aria-hidden="true"><ellipse cx="115" cy="62" rx="100" ry="26" fill="#1a1524"/><rect x="26" y="34" width="120" height="22" rx="11" fill="#8a5a3a" transform="rotate(16 86 45)"/><rect x="86" y="34" width="120" height="22" rx="11" fill="#6b4a32" transform="rotate(-16 146 45)"/><circle cx="33" cy="30" r="7" fill="#d9a877"/><circle cx="198" cy="30" r="7" fill="#d9a877"/></svg>
   <button id="flame" aria-label="Ngọn lửa, bấm để hỏi chuyện"><div class="grow"><div class="lean"><div class="lu"><canvas></canvas><svg class="matlua" viewBox="0 0 64 72" stroke="#1c120a" stroke-width="2.3" stroke-linejoin="round" stroke-linecap="round"><g class="face"><g class="cheek" stroke="none"><ellipse cx="21" cy="54.500" rx="3" ry="2"/><ellipse cx="43" cy="54.500" rx="3" ry="2"/></g><path class="mouth" fill="none"/><path class="eyes" fill="none" stroke-width="2.700"/></g></svg></div></div></div></button>
   <svg class="cui" viewBox="0 0 230 130" stroke="#0b0910" stroke-width="6" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true"><path d="M58 104l-10 20h22l6-16M172 104l10 20h-22l-6-16" fill="#2a2438"/><path d="M18 26Q26 102 78 112H152Q204 102 212 26Z" fill="#3f3856"/><path d="M34 42Q42 86 74 98" fill="none" stroke="#6a6188" stroke-width="7"/><rect x="5" y="5" width="220" height="25" rx="12" fill="#e9c46a"/><path d="M22 14h56" stroke="#fff1c4" stroke-width="5"/><circle cx="115" cy="70" r="25" fill="#2a2438" stroke-width="5"/><g id="khoa" stroke-width="4.500"><circle cx="115" cy="58" r="14" fill="#ffd666"/><circle cx="115" cy="58" r="5" fill="#2a2438" stroke-width="4"/><path d="M110 72h10v26h12v9h-22Z" fill="#ffd666"/></g></svg></div>
  <div id="bub"><div id="say" role="status"></div></div>
  <div class="bangten" aria-hidden="true"><svg viewBox="0 0 220 92" stroke="#0b0910" stroke-width="6" stroke-linejoin="round"><path d="M32 70h156l12 16H20Z" fill="#4a3222"/><rect x="10" y="12" width="200" height="60" rx="12" fill="#6b4a32"/><rect x="24" y="24" width="172" height="36" rx="7" fill="#e9c46a" stroke-width="4"/><text id="ten2" x="110" y="51" text-anchor="middle" font-size="25" font-weight="700" fill="#1c120a" stroke="none"></text></svg></div>
 </section>

 <section class="o" id="giay" role="dialog" aria-modal="true" aria-labelledby="gt" style="--x:402;--y:40;--w:486" hidden></section>

 <nav class="o ngan" style="--x:470;--y:548;--w:1010" aria-label="Cài đặt">
  <button class="nk" data-to="hoc"><svg class="ic" viewBox="0 0 64 64" aria-hidden="true"><path class="m" d="M26.5 14.3L26.8 6.5L37.2 6.5L37.5 14.3L42.4 16.7L48.7 12.1L55.1 20.2L49.2 25.3L50.4 30.6L58.0 32.6L55.7 42.7L48.0 41.3L44.6 45.6L47.7 52.7L38.4 57.2L34.7 50.3L29.3 50.3L25.6 57.2L16.3 52.7L19.4 45.6L16.0 41.3L8.3 42.7L6.0 32.6L13.6 30.6L14.8 25.3L8.9 20.2L15.3 12.1L21.6 16.7Z"/><path d="M32 24Q40 25 40 32Q40 40 32 40Q24 40 24 32Q24 25 32 24Z"/></svg><span><b>Cài đặt học</b><small id="c1"></small></span></button>
  <button class="nk" data-to="amthanh"><svg class="ic" viewBox="0 0 64 64" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="5.500" stroke-linejoin="round" stroke-linecap="round"><path class="m" d="M8 25H19L33 12V52L19 39H8Z" fill="currentColor" fill-opacity=".3"/><path d="M43 23Q50 32 43 41M51 14Q64 32 51 50"/></svg><span><b>Âm thanh</b><small id="c4"></small></span></button>
  <button class="nk" data-to="gioithieu"><svg class="ic" viewBox="0 0 64 64" aria-hidden="true"><path class="m" d="M32 6Q55 7 58 31Q58 55 33 58Q8 57 6 33Q7 8 32 6Z"/><path d="M24 25Q25 17 33 17Q42 18 41 26Q40 32 32 34V38"/><path class="d" d="M32 47v.1"/></svg><span><b>Giới thiệu</b><small id="c2"></small></span></button>
  <button class="nk" data-to="tam"><svg class="ic" viewBox="0 0 64 64" aria-hidden="true"><path class="m" d="M32 6Q55 7 58 31Q58 55 33 58Q8 57 6 33Q7 8 32 6Z"/><path d="M23 24v5M41 24v5"/><path d="M20 38Q32 50 44 38"/></svg><span><b>Tâm trạng</b><small id="c3"></small></span></button>
 </nav>
</div>
<div id="mo"></div>
</main>
</div></div>`;

  function mount(inside, how) {
    const host = document.createElement("div");
    const shadow = host.attachShadow({ mode: "open" });
    shadow.innerHTML = ROOM;
    const [sheet, B] = shadow.children;
    inside.append(host);
    return new Promise((resolve) => {
      sheet.onload = sheet.onerror = () => resolve(perform(shadow, B, how));
    });
  }

  /** The whole room, from the approved mock. */
  function perform(scene, B, how) {
    const $=s=>B.querySelector(s),$$=s=>[...B.querySelectorAll(s)];
    const calm=matchMedia('(prefers-reduced-motion:reduce)').matches,EASE='cubic-bezier(.16,1,.3,1)',POP='cubic-bezier(.175,.885,.32,1.275)';
    const run=(el,frames,o)=>calm||!el?Promise.resolve():el.animate(frames,{easing:EASE,...o}).finished.catch(()=>{});
    const box=el=>{
      const r=el.getBoundingClientRect(),o=B.getBoundingClientRect();
      return new DOMRect(r.left-o.left,r.top-o.top,r.width,r.height)
    };
    const mid=el=>{
      const r=box(el);
      return{x:r.left+r.width/2,y:r.top+r.height/2,w:r.width}
    };
    const esc=t=>String(t).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'})[c]);
    const phone=()=>B.clientWidth<=760;
    let ME=null,resting=true; // what the page shows (how.facts), and whether another page is open
    const STAR='<svg viewBox="0 0 64 64"><path d="M32 6Q35 15 40 23Q49 23 58 26Q52 33 45 40Q47 49 48 58Q40 54 32 49Q24 54 16 58Q17 49 19 40Q12 33 6 26Q15 23 24 23Q29 15 32 6Z"/></svg>';
    // ---- the flame (same as the first screen): the face rides on the fire, the light in the room flickers with it ----
    const eyes=$('.eyes'),mouth=$('.mouth'),face=$('.face'),lean=$('.lean'),MAT=$('.matlua'),QG=$('#quang i');
    const fire=Lua($('.lu canvas'),{each:q=>{
      MAT.style.transform=`translate(${q.sway*.5}%,${(1-q.tall)*3}%) rotate(${q.sway*.45}deg) scale(${1+(1-q.tall)*.05},${1-(1-q.tall)*.09})`;
      QG.style.opacity=q.lit*(.5+q.flick*.3+q.boost*.3);
      QG.style.transform=`scale(${1+q.flick*.03+q.boost*.12})`
    }});
    const MAU=[0,['#ff9b4d','#ffbb66','#ffe49a'],['#ff8a35','#ffae48','#ffdb78'],['#ff7d26','#ffa63a','#ffd666'],['#ff6a1c','#ff9630','#ffd04f'],['#ff4f1a','#ff8426','#ffca3d']];   // a longer streak burns deeper
    const MOOD={sleep:['M22 49h6M36 49h6','M29 58q3 3 6 0'],idle:['M25 46v4M39 46v4','M24 56q8 7 16 0'],talk:['M25 46v4M39 46v4','M27 55q5 8 10 0Z'],happy:['M22 49q3-6 6 0M36 49q3-6 6 0','M23 55q9 13 18 0Z'],
    wow:['M22.500 46.500a2.700 3.300 0 1 0 5.400 0a2.700 3.300 0 1 0-5.400 0M36.500 46.500a2.700 3.300 0 1 0 5.400 0a2.700 3.300 0 1 0-5.400 0','M23 54q9 15 18 0Z'],sad:['M25 48v3M39 48v3M20 44l6-3M44 44l-6-3','M26 60q6-6 12 0'],shut:['M22 45l6 3-6 3M42 45l-6 3 6 3','M29 58h6'],peek:['M22 45l6 3-6 3M39 45v5','M28 58q4 2 8-1'],think:['M24 44v4M38 44v4','M28 59h9']};
    const MOVE={happy:[['none','translateY(-9%) scale(.93,1.1)','scale(1.12,.88)','translateY(-4%)','none'],620],wow:[['none','scale(1.1,.86)','translateY(-13%) scale(.92,1.15)','scale(1.1,.9)','none'],640],sad:[['none','scale(1.1,.82)','scale(1.07,.86)','none'],900]};
    let now='idle',calmer,talker,hold='';
    const burns=()=>ME.chuoi||ME.moi; // the fire of somebody new is small, not out
    const base=()=>hold||(burns()?'idle':'sleep');
    function mood(m){
      now=m;
      fire.to(m);
      eyes.setAttribute('d',MOOD[m][0]);
      mouth.setAttribute('d',MOOD[m][1]);
      eyes.setAttribute('fill',m==='wow'?'#1c120a':'none');
      mouth.setAttribute('fill',/Z$/.test(MOOD[m][1])?'#6b1d14':'none')
    }
    function act(m,ms=1200,silent=false){
      silent||AM.dap({happy:'vui',wow:'wow',sad:'buon',think:'nghi'}[m]);
      clearInterval(talker);
      clearTimeout(calmer);
      mood(m);
      burns()&&(m==='happy'||m==='wow')&&fire.kick(m==='wow'?1.6:1,Math.random()-.5);
      if(MOVE[m])run(lean,MOVE[m][0].map(transform=>({transform})),{duration:MOVE[m][1]});
      calmer=setTimeout(()=>mood(base()),ms)
    }
    function look(x,y){
      const c=mid($('#flame')),dx=x-c.x,dy=y-c.y,d=Math.hypot(dx,dy)||1,k=Math.min(1,d/260);
      face.style.transform=`translate(${dx/d*k*3.2}px,${dy/d*k*2.4}px)`
    }
    let ask=0;
    root.addEventListener('pointermove',e=>{
      if(resting||ask||!ME||!burns()||e.pointerType==='touch'||scene.activeElement?.matches?.('#giay input:not([type=range]):not([type=radio])'))return;
      const o=B.getBoundingClientRect(),x=e.clientX-o.left,y=e.clientY-o.top;
      ask=requestAnimationFrame(()=>{ask=0;look(x,y)})
    });
    (function blink(){
      setTimeout(()=>{
        if(now==='idle'&&!document.hidden&&!resting)run(eyes,[{transform:'none'},{transform:'scaleY(.1)'},{transform:'none'}],{duration:150});
        blink()
      },2400+Math.random()*2800)
    })();
    function burst(x,y,n,colors=['#ffd666','#ff8a2a','#fff1c4']){
      if(calm)return;
      for(let i=0;i<n;i++){
        const s=document.createElement('i'),a=i/n*6.283+Math.random()*.5,d=60+Math.random()*80;
        s.className='sp';
        s.style.cssText=`left:${x}px;top:${y}px;background:${colors[i%colors.length]}`;
        B.append(s);
        s.animate([{transform:`rotate(${a+1.57}rad) scale(.4)`},{transform:`translate(${Math.cos(a)*d}px,${Math.sin(a)*d}px) rotate(${a+1.57}rad) scale(1)`,offset:.6},{transform:`translate(${Math.cos(a)*d*1.2}px,${Math.sin(a)*d*1.2+26}px) rotate(${a+1.57}rad) scale(0)`}],{duration:620,easing:EASE}).onfinish=()=>s.remove()
      }
    }
    // whatever is tapped, the flame tells about it
    function say(text,label,go,silent=false){
      silent||AM.loi(text,burns()?now:'sleep');
      const b=$('#bub'),words=text.split(' ');
      $('#say').replaceChildren(...words.flatMap((w,i)=>{
        const s=document.createElement('span');
        s.textContent=w;
        run(s,[{opacity:0,transform:'translateY(8px)'},{opacity:1,transform:'none'}],{duration:180,delay:80+i*35,fill:'backwards'});
        return[s,' ']
      }));
      b.querySelector('button')?.remove();
      if(label){
        const x=document.createElement('button');
        x.textContent=label;
        x.onclick=()=>how.go(go);
        b.append(x)
      }
      run(b,[{transform:'scale(.8)',opacity:0},{transform:'none',opacity:1}],{duration:240,easing:POP});
      clearInterval(talker);
      if(calm||!burns())return;
      let n=Math.min(12,words.length+3);
      talker=setInterval(()=>{
        if(now!=='idle'&&now!=='talk')return clearInterval(talker);
        mood(n%2?'talk':'idle');
        if(!--n){clearInterval(talker);mood('idle')}
      },110)
    }
    function hello(silent){
      if(ME.trong)return say('Kệ còn trống. Môn đầu tiên của bạn sẽ đứng ở đây.','Thêm môn đầu tiên','add',silent);
      const left=Math.max(0,ME.can-ME.nay);
      if(!burns())say(`Lửa tắt rồi. Làm ${ME.can} câu là mình cháy lại.`,'Nhóm lại','quiz',silent);
      else if(left)say(`Còn ${left} câu nữa là giữ được lửa hôm nay.`,'Học tiếp','quiz',silent);
      else say('Hôm nay xong rồi, mai gặp lại nhé!','','',silent)
    }
    $('#flame').onclick=()=>{
      if(!ME)return;
      act(burns()?'happy':'sad',900);
      const c=mid($('#flame'));
      burns()&&burst(c.x,c.y,8);
      hello()
    };
    // ---- draw ----
    const PHOTO=`<svg viewBox="0 0 90 120"><path d="M4 120Q8 92 45 92T86 120Z" fill="#fff" stroke="#0b0910" stroke-width="3"/><path d="M45 96L31 90L36 108ZM45 96L59 90L54 108Z" fill="#fff" stroke="#0b0910" stroke-width="2.600" stroke-linejoin="round"/><path d="M42 98h6l2 22h-10Z" fill="#c2371f" stroke="#0b0910" stroke-width="2.400" stroke-linejoin="round"/><g transform="translate(-1 14) scale(1.43)" stroke="#1c120a" stroke-width="2.200" stroke-linejoin="round" stroke-linecap="round"><path fill="#ff7d26" d="M33 0C36 12 52 18 52 37C52 50 43 57 32 57C20 57 12 50 12 38C12 32 16 26 21 23C22 28 24 30 27 30C25 20 28 8 33 0Z"/><path fill="#ffd666" stroke="none" d="M32 25C35 33 44 36 44 44C44 51 38 54 32 54C25 54 20 51 20 45C20 40 24 37 25 34C28 36 30 35 32 25Z"/><path d="M25 38v4M39 38v4" stroke-width="2.700"/><path d="M27 48h10" stroke-width="2.700"/></g></svg>`;
    const SKY=h=>h>=5&&h<7?['#f7a072','<path d="M28 190q45-26 90-10t84-12v56q0 8-8 8H36q-8 0-8-8Z" fill="#5a4a7a"/><circle cx="76" cy="160" r="24" fill="#ffe29a"/>']:h>=7&&h<17?['#8fd3ff','<circle cx="158" cy="72" r="25" fill="#ffe07a"/><path d="M50 92q4-16 22-14q10-12 24-2q14-2 14 12q0 10-12 10H58q-12 0-8-6Z" fill="#fff"/><path d="M28 176q40-34 82-12t92-16v76q0 8-8 8H36q-8 0-8-8Z" fill="#6cc08b"/>']:h>=17&&h<19?['#e8743b','<circle cx="150" cy="150" r="27" fill="#ffd666"/><path d="M28 176q40-34 82-12t92-16v76q0 8-8 8H36q-8 0-8-8Z" fill="#4a2f55"/>']:['#26345f','<path d="M28 176q40-34 82-12t92-16v76q0 8-8 8H36q-8 0-8-8Z" fill="#1b2546"/><circle cx="150" cy="78" r="25" fill="#fff1c4"/><path d="M62 62v10M57 67h10M88 118v8M84 122h8M176 134v8M172 138h8" stroke="#fff1c4" stroke-width="4" fill="none"/>'];
    function draw(){
      const d=how.now(),set=(s,t)=>$(s).textContent=t,left=Math.max(0,ME.can-ME.nay);
      $('#anh').innerHTML=ME.anh?`<img alt="" src="${ME.anh}">`:PHOTO;
      set('#ten',ME.ten);
      set('#ten2',ME.ten);
      set('#moc',ME.moc);
      set('#cap',`Cấp ${ME.cap}`);
      set('#thieu',`còn ${ME.moc-ME.exp} lên cấp ${ME.cap+1}`);
      $('#thanh').style.setProperty('--v',ME.exp/ME.moc);
      $$('[data-n]').forEach(e=>e.textContent=ME[e.dataset.n]);
      $('#ma').innerHTML=ME.ngay60.map(v=>`<i style="flex-grow:${(1+v*4).toFixed(2)};opacity:${v?1:.16}"></i>`).join('');
      $('#dau').classList.toggle('roi',!left);
      set('#ngaydau',`${d.getDate()}.${d.getMonth()+1}`);
      set('#con',`còn ${left}`);
      B.toggleAttribute('data-trong',ME.trong);
      B.toggleAttribute('data-moi',ME.moi);
      set('#tep',ME.trong?'Chưa có môn nào':`${ME.mon} môn, ${ME.tep} tài liệu`);
      set('#pinn',ME.pin?'Hỏi mỗi lần mở app':'Đang tắt');
      set('#pinb',ME.pin?'Đổi':'Bật');
      $('#pinb').setAttribute('aria-label',ME.pin?'Đổi hoặc tắt mã PIN':'Bật mã PIN');
      $('#khoaapp').hidden=!ME.pin;
      set('#cho',`Đã dùng ${String(ME.mb).replace('.',',')} trên ${ME.mbmax} MB`);
      set('#ngay',d.getDate());
      set('#thuw',['Chủ nhật','Thứ hai','Thứ ba','Thứ tư','Thứ năm','Thứ sáu','Thứ bảy'][d.getDay()]);
      set('#thang',`Tháng ${d.getMonth()+1}`);
      const[c,s]=SKY(d.getHours());
      $('#troi').setAttribute('fill',c);
      $('#canh').innerHTML=s;
      set('#bien',ME.ha?`Đã hạ ${ME.ha} boss`:ME.trong?'Boss đang đợi':'Chưa hạ boss nào');
      $('#hop').innerHTML=ME.boss.map((b,k)=>`<button class="cau${b.sao?'':' chua'}" data-k="${k}"><span class="kinh">${b.sao?`<img alt="" src="/assets/boss/defeated-small.webp">`+[8,26,48,66,82].map((l,n)=>`<i style="--l:${l}%;--r:${[20,-14,8,-26,34][n]}deg"></i>`).join(''):b.chinh?`<img alt="" src="/assets/boss/shadow-small.webp">`:'?'}</span><span class="de" title="${esc(b.mon)}"><b>${esc(b.mon)}</b><small>${ME.trong?'Ngày '+b.ngay+' của môn':'Ngày '+b.ngay}</small>${b.sao?`<span class="sao" role="img" aria-label="${b.sao} sao">${[0,1,2,3].map(n=>STAR.replace('<svg',`<svg class="${n<b.sao?'':'x'}"`)).join('')}</span>`:ME.trong?'':`<small>${b.con?`còn ${b.con} ngày`:'đang đợi'}</small>`}</span></button>`).join('');
      $('#gia').innerHTML=ME.sach.map(([n,p,t,a,b],k)=>`<button class="sach" data-k="${k}" title="${esc(n)}" aria-label="${esc(n)}, đã thuộc ${p}%" style="--a:${a};--b:${b};--v:${p/100};--h:${[212,190,176,226,182][k]}"><b>${esc(n)}</b><span>${p}%</span></button>`).join('');
      if(ME.trong){
        const b=document.createElement('button');
        b.className='sachm';
        b.innerHTML='<svg viewBox="0 0 64 64" fill="none" stroke="currentColor" stroke-width="7" stroke-linecap="round" aria-hidden="true"><path d="M32 13q-1.500 19 .5 38M13 32.500q19-1.500 38-.5"/></svg><b>Môn đầu tiên</b>';
        b.onclick=()=>how.go('add');
        $('#gia').append(b)
      }
      set('#c1',`${ME.cau} câu mỗi bài`);
      set('#c2','Hướng dẫn, pháp lý');
      set('#c3',ME.mood===null?'Chưa chọn':TAM[ME.mood][0]);
      set('#c4',!ME.tieng?'Đang tắt':ME.nhac?'Có tiếng, có nhạc':'Có tiếng, tắt nhạc');
      const lv=Math.max(ME.moi?1:0,[0,1,3,7,14,30].filter(n=>ME.chuoi>=n).length-1);
      B.style.setProperty('--toi',[1,.75,.55,.35,.2,.05][lv]);
      B.style.setProperty('--quang',[0,.55,.75,.9,1,1][lv]);
      B.style.setProperty('--co',[.5,.8,.9,1,1.04,1.07][lv]);
      B.toggleAttribute('data-tat',!lv);
      lv?(fire.colors(MAU[lv]),fire.light()):fire.out();
      mood(base());
      $$('.cau').forEach(e=>e.onclick=()=>{
        const b=ME.boss[e.dataset.k];
        swirl(e);
        ME.trong?say(b.chinh?'Ngày 30 của một môn là boss chính. Khó hơn đấy.':'Học đủ 14 ngày của một môn thì gặp Kẻ Lãng Quên.','Thêm môn đầu tiên','add'):b.sao?say(`Kẻ Lãng Quên môn ${b.mon}: ${b.sao} sao, hạ ngày ${b.luc}.`,'Xem đường ray','path:'+b.id):say(b.con?`Còn ${b.con} ngày học nữa là gặp boss ${b.chinh?'chính':'phụ'} môn ${b.mon}.`:`Boss ${b.chinh?'chính':'phụ'} môn ${b.mon} đang đợi bạn.`,'Xem đường ray','path:'+b.id)
      });
      $$('.sach').forEach(e=>e.onclick=()=>{
        const[n,,t,,,id,nho,tong,thuoc]=ME.sach[e.dataset.k];
        act('happy',700);
        say(`${n}: đang nhớ ${nho}/${tong} câu, thuộc ${thuoc}. Có ${t} tài liệu.`,'Mở môn','subject:'+id)
      })
    }
    function swirl(e){
      run(e,[0,-7,6,-4,2,0].map(r=>({transform:`rotate(${r}deg)`})),{duration:420});
      e.querySelectorAll('.kinh i').forEach((p,k)=>{
        const x=(k-2)*-60,y=-260-k*90;
        run(p,[{transform:'none'},{transform:`translate(${x}%,${y}%) rotate(${200+k*70}deg)`,offset:.35},{transform:`translate(${-x*.8}%,${y*.55}%) rotate(${380+k*60}deg)`,offset:.68},{transform:'none'}],{duration:1500,easing:'ease-in-out'})
      })
    }
    $('#lich').onclick=()=>{
      run($('.bloc'),[{transform:'none'},{transform:'rotate(-3deg)'},{transform:'none'}],{duration:260});
      say(`Tháng này bạn học ${ME.thangnay} ngày.`,'Xem cả năm','notes')
    };
    function turn(){
      const t=$('#the'),on=t.classList.toggle('lat');
      $('.truoc').inert=on;
      $('.sau').inert=!on;
      $(on?'#xoay2':'#xoay1').focus({preventScroll:true})
    }
    $('#xoay1').onclick=$('#xoay2').onclick=turn;
    $('#khoaapp button').onclick=()=>how.lock();
    // ---- the drawers: each one holds a sheet of paper ----
    // the same fuel as in the opening scene (chosen by Fish, 26/12); counts as in the app
    const CUI=['<svg viewBox="0 0 120 100"><g stroke="#0b0910" stroke-width="6" stroke-linejoin="round" stroke-linecap="round"><path d="M22 84L84 34L91 42L29 93Z" fill="#e6c08a"/><path d="M80 30Q86 18 98 23Q106 32 98 42Q90 50 82 45Q74 38 80 30Z" fill="#d8402f"/></g><path d="M88 29Q92 26 96 29" stroke="#ffb3a6" stroke-width="4" fill="none" stroke-linecap="round"/><path d="M36 78L70 51" stroke="#fff0cf" stroke-width="4" stroke-linecap="round" opacity=".8"/></svg>',
    '<svg viewBox="0 0 150 100"><g stroke="#0b0910" stroke-width="6" stroke-linejoin="round" stroke-linecap="round"><path d="M26 36H120Q134 36 134 62Q134 88 120 88H26Z" fill="#8a5a35"/><ellipse cx="27" cy="62" rx="17" ry="26" fill="#f0cf98"/><path d="M84 36L92 16L108 20L104 36" fill="#8a5a35"/></g><g fill="none" stroke-linecap="round" stroke-width="4"><path d="M27 48Q36 52 34 63Q31 75 25 74Q18 70 20 60" stroke="#b98549"/><path d="M58 52H92M70 66H118M54 77H84" stroke="#5f3b20"/></g></svg>',
    '<svg viewBox="0 0 180 130"><g stroke="#0b0910" stroke-width="6" stroke-linejoin="round" stroke-linecap="round"><path d="M56 12H138Q150 12 150 32Q150 54 138 54H56Z" fill="#9c683e"/><ellipse cx="57" cy="33" rx="14" ry="21" fill="#f0cf98"/><path d="M30 52H116Q128 52 128 74Q128 98 116 98H30Z" fill="#8a5a35"/><path d="M78 74H156Q168 74 168 96Q168 120 156 120H78Z" fill="#7a4c2b"/><ellipse cx="79" cy="97" rx="15" ry="23" fill="#f0cf98"/><ellipse cx="31" cy="75" rx="15" ry="23" fill="#f7dcab"/><path d="M118 8Q108 60 126 124" fill="none" stroke-width="17"/><path d="M118 8Q108 60 126 124" fill="none" stroke="#e2483d" stroke-width="7"/></g><g fill="none" stroke-linecap="round" stroke-width="4" stroke="#b98549"><path d="M31 64Q38 68 36 77Q33 86 28 84"/><path d="M79 86Q86 90 84 99Q81 108 76 106"/><path d="M57 24Q63 28 61 35"/></g></svg>'];
    const TAM=[['Mệt mỏi','sleep',n=>`Được, hôm nay nhẹ thôi: ${n} câu.`],['Bình thường','idle',n=>`Ổn, ${n} câu như mọi khi nhé.`],['Hăng hái','wow',n=>`Cháy hết mình! ${n} câu đây.`]];
    const X='<button type="button" class="dong" aria-label="Đóng"><svg class="ic" viewBox="0 0 64 64" aria-hidden="true"><path d="M13 13Q32 33 51 51M51 13Q32 32 13 51"/></svg></button>';
    const eye=(id,label,ph)=>`<label class="f" for="${id}"><span>${label}</span><span class="eye"><input id="${id}" type="password" autocomplete="off" spellcheck="false" placeholder="${ph}"><button type="button" aria-pressed="false">Hiện</button></span></label>`;
    const ray=(id,label,min,max,step,v,u)=>`<label class="f" for="${id}"><span>${label}<output id="${id}o">${v} ${u}</output></span><input class="ray" id="${id}" type="range" min="${min}" max="${max}" step="${step}" value="${v}" data-u="${u}"></label>`;
    const VE=`<div class="ve"><svg viewBox="0 0 64 92" aria-hidden="true" stroke="#0b0910" stroke-width="5" stroke-linejoin="round"><path d="M26 40h12v38h11v10H38v-1H26Z" fill="#ffd666"/><path d="M38 60h10v9H38" fill="#ffd666"/><circle cx="32" cy="24" r="20" fill="#ffd666"/><circle cx="32" cy="22" r="7.500" fill="#6b4a32"/></svg><div><span class="so" id="mave" aria-label="Mã khôi phục"></span></div></div>`;
    const THUNG='<svg class="thung" viewBox="0 0 220 168" aria-hidden="true" stroke="#0b0910" stroke-width="6" stroke-linejoin="round" stroke-linecap="round"><g class="mo1"><path d="M30 70L44 14H176L190 70Z" fill="#6b4326"/><path d="M41 52H179" stroke="#4a2d18" stroke-width="5"/></g><g class="do"><path d="M46 34h38v64H46Z" fill="#ff9ac1"/><path d="M56 34v64" stroke-width="4"/></g><g class="do"><rect x="92" y="20" width="42" height="70" rx="6" fill="#fff"/><path d="M102 38h22M102 50h16" stroke-width="5"/></g><g class="do"><rect x="142" y="36" width="36" height="58" rx="7" fill="#ffd666" transform="rotate(9 160 65)"/></g><g><rect x="22" y="70" width="176" height="88" rx="9" fill="#a5703f"/><path d="M25 100H195M25 129H195" stroke="#7a4c2b" stroke-width="5"/><path d="M50 72v84M170 72v84" stroke-width="19"/><path d="M50 74v80M170 74v80" stroke="#d9a35c" stroke-width="8"/><circle cx="110" cy="115" r="27" fill="#fff1d6"/><path d="M111 95Q114 106 124 113Q126 134 110 134Q94 134 96 113Q104 108 111 95Z" fill="#ff7d26" stroke-width="4"/><path d="M111 113Q113 118 117 121Q117 130 110 130Q103 130 104 121Q109 119 111 113Z" fill="#ffd666" stroke="none"/></g><g class="dong1"><rect x="12" y="48" width="196" height="28" rx="9" fill="#bb8450"/><path d="M50 50v24M170 50v24" stroke="#d9a35c" stroke-width="8"/></g></svg>';
    const DAI='<svg viewBox="0 0 300 172" aria-hidden="true" stroke="#0b0910" stroke-width="6" stroke-linejoin="round" stroke-linecap="round"><path d="M236 52L282 12" stroke-width="13"/><path d="M236 52L282 12" stroke="#b9bdd4" stroke-width="4"/><circle cx="283" cy="11" r="7" fill="#ffd666" stroke-width="5"/><path d="M74 56V40Q74 26 90 26H190Q206 26 206 40V56" fill="none" stroke-width="17"/><path d="M74 56V40Q74 26 90 26H190Q206 26 206 40V56" fill="none" stroke="#f4ead6" stroke-width="5"/><path d="M44 158v8M256 158v8" stroke-width="14"/><rect x="12" y="52" width="276" height="108" rx="22" fill="#d8563f"/><path d="M30 66H270" stroke="#f08a68" stroke-width="6"/><g><circle cx="68" cy="110" r="37" fill="#f4ead6"/><circle cx="68" cy="110" r="28" fill="#2b2440"/><g class="loa"><circle cx="68" cy="110" r="19" fill="#5d5378" stroke-width="4"/><circle cx="68" cy="110" r="7" fill="#17132b" stroke="none"/></g></g><g><circle cx="232" cy="110" r="37" fill="#f4ead6"/><circle cx="232" cy="110" r="28" fill="#2b2440"/><g class="loa b"><circle cx="232" cy="110" r="19" fill="#5d5378" stroke-width="4"/><circle cx="232" cy="110" r="7" fill="#17132b" stroke="none"/></g></g><rect x="115" y="80" width="70" height="34" rx="8" fill="#4a4258"/><rect class="bat" x="115" y="80" width="70" height="34" rx="8" fill="#ffe08a"/><path d="M126 88v8M138 88v5M150 88v8M162 88v5M174 88v8" stroke-width="3"/><path class="kim" d="M128 86v22" stroke="#c2371f" stroke-width="5"/><circle cx="133" cy="137" r="12" fill="#f4ead6" stroke-width="5"/><path d="M133 137v-6" stroke-width="4"/><circle cx="167" cy="137" r="12" fill="#4a4258" stroke-width="5"/><circle class="bat" cx="167" cy="137" r="12" fill="#7df5bd" stroke-width="5"/><g class="not"><path d="M22 34V10L42 5V28" fill="none" stroke-width="12"/><path d="M22 34V10L42 5V28" fill="none" stroke="#ffb454" stroke-width="5"/><ellipse cx="17" cy="35" rx="7" ry="5.500" fill="#ffb454" stroke-width="4"/><ellipse cx="37" cy="29" rx="7" ry="5.500" fill="#ffb454" stroke-width="4"/></g><g transform="translate(62 26)"><g class="not b"><path d="M246 40V16Q258 18 258 28" fill="none" stroke-width="12"/><path d="M246 40V16Q258 18 258 28" fill="none" stroke="#5ee7d0" stroke-width="5"/><ellipse cx="240" cy="41" rx="7" ry="5.500" fill="#5ee7d0" stroke-width="4"/></g></g></svg>';
    const PAPER={
    amthanh:()=>[`Âm thanh`,`<button type="button" class="dai" id="dai" role="switch" aria-label="Âm thanh">${DAI}</button><p class="h" id="hint" style="text-align:center;margin-top:-4px"></p>
<div class="hangam" id="htieng"><div><span>Tiếng khi học</span><output id="totiengo"></output></div><input class="ray" id="totieng" type="range" min="5" max="100" step="5" value="${ME.toTieng}" data-u="%" aria-label="Độ to của tiếng"></div>
<div class="hangam" id="hnhac"><div><label class="cat1"><input type="checkbox" id="conhac"${ME.nhac?' checked':''}><i></i><span>Nhạc nền</span></label><output id="tonhaco"></output></div><input class="ray" id="tonhac" type="range" min="5" max="100" step="5" value="${ME.toNhac}" data-u="%" aria-label="Độ to của nhạc nền"></div>`],
    hoc:()=>[`Cài đặt học`,`${ray('cau','Mỗi bài',3,30,1,ME.cau,'câu')}<p class="h" id="hint"></p><button class="go">Lưu</button>`],
    gioithieu:()=>[`Giới thiệu & Pháp lý`,`<div class="cuongiay"><button type="button" class="go huongdan" id="huongdan">Hướng dẫn sử dụng</button><img class="logo" src="/assets/brand/logo-ngang.svg" alt="FocusDesk"><p class="h" id="ban"></p><p class="h">Chạy hẳn trên máy này: không cần mạng, không gửi bài của bạn đi đâu.</p><details open><summary>Quyền riêng tư</summary><p class="h">App chạy ngay trên máy, không cần mạng. Môn học, tài liệu, ghi chú và câu trả lời chỉ lưu trên máy này. Không quảng cáo, không theo dõi, không thu thập dữ liệu, tác giả không nhận được gì. Dữ liệu và tệp sao lưu chưa được mã hóa; mã PIN chỉ khóa việc mở app.</p></details><details><summary>Nguồn dữ liệu</summary><p class="h">Danh sách từ tiếng Việt của Hồ Ngọc Đức. Độ thông dụng của từ tiếng Anh từ wordfreq của Robyn Speer.</p></details><details open><summary>Bản quyền và giấy phép</summary><p class="h">FocusDesk, Copyright (C) 2026 ToiLaConCa, phát hành theo giấy phép GPL-3.0. App được cung cấp nguyên trạng, không có bảo hành; trong phạm vi pháp luật cho phép, tác giả không chịu trách nhiệm về thiệt hại khi dùng app. Chữ Be Vietnam Pro theo OFL. Nhạc và âm thanh viết riêng cho FocusDesk, theo GPL 3.</p></details><div id="them"></div></div>`],
    tam:()=>[`Hôm nay cho lửa ăn gì?`,`<div class="mat3">${TAM.map(([n],k)=>`<button type="button" aria-pressed="${ME.mood===k}">${CUI[k]}<b>${n}</b><small>${ME.co[k]} câu</small></button>`).join('')}</div>`],
    anh:()=>[`Ảnh thẻ của bạn`,`<input type="file" id="tepanh" class="an" accept="image/jpeg,image/png,image/webp,image/avif,image/gif" tabindex="-1" aria-hidden="true"><div class="cat" id="cat" role="group" tabindex="0" aria-label="Khung ảnh. Kéo để dời ảnh, hoặc dùng phím mũi tên"><div class="hinh" id="hinh">${ME.anh?`<img alt="Ảnh đang dùng" src="${ME.anh}">`:PHOTO}</div><svg class="vong" viewBox="0 0 100 100" fill="none" aria-hidden="true"><circle cx="50" cy="50" r="48" stroke="#0b0910" stroke-width="4.500"/><circle cx="50" cy="50" r="48" stroke="#fff6e0" stroke-width="2.500" stroke-dasharray="7 5"/></svg><span class="tha">Thả ảnh vào đây<small>hoặc bấm để chọn trong máy</small></span></div><div id="ozoom" hidden>${ray('zoom','Phóng to',100,300,2,100,'%')}</div><p class="h" id="hint">Thả ảnh vào khung, hoặc bấm nút để chọn trong kho ảnh. Ảnh chỉ nằm trong máy của bạn.</p><div class="row"><button class="go"></button><button type="button" class="later" id="go"></button></div>`],
    pin:()=>ME.pin?[`Mã PIN`,`${eye('pc','Mã đang dùng','')}${eye('p1','Mã mới','4 hoặc 5 số')}${eye('p2','Gõ lại mã mới','')}<p class="h" id="hint">Muốn tắt PIN thì chỉ cần gõ mã đang dùng.</p><div class="row"><button class="go">Đổi mã PIN</button><button type="button" class="later do" id="tatpin">Tắt PIN</button></div>`]:[`Bật mã PIN`,`${eye('p1','Mã PIN','4 hoặc 5 số')}${eye('p2','Gõ lại lần nữa','')}<p class="h" id="hint">Mở app sẽ hỏi mã này. PIN khoá app, chưa mã hoá tệp dữ liệu.</p><button class="go">Bật PIN</button>`],
    makp:()=>[`Mã khôi phục`,`${VE}<p class="h" id="hint">Quên PIN thì dùng mã này để đặt PIN mới. Mã chỉ hiện một lần, app không lưu lại bản đọc được.</p><label class="cat1"><input type="checkbox" id="cat"><i></i><span>Mình đã cất mã này</span></label><div class="row"><button type="button" class="later" id="chep">Chép mã</button><button class="go">Xong</button></div>`],
    saoluu:()=>[`Sao lưu`,`${THUNG}<p class="h" id="hint">Gói bài làm, câu hỏi và tài liệu gốc vào một tệp. Tệp chưa mã hoá, cất chỗ chỉ mình bạn mở được. PIN không đi kèm.</p><div class="row"><button class="go">Xuất bản sao lưu</button><button type="button" class="later" id="nhap">Nhập từ tệp</button></div><button type="button" class="xoahet" id="xoahet">Xóa toàn bộ dữ liệu</button><input type="file" id="tepsl" class="an" accept=".zip" tabindex="-1" aria-hidden="true">`],
    nhap:()=>[`Nhập bản này?`,`<ul class="dl"><li><b id="slten"></b></li><li id="sltin"></li></ul><p class="h" id="hint">Bản này sẽ thay dữ liệu đang có. App kiểm tra tệp trước, và tự sao lưu dữ liệu đang có để còn quay lại được.</p><div class="row"><button class="go">Nhập</button><button type="button" class="later" id="thoi">Thôi</button></div>`],
    xoa:()=>[`Xóa toàn bộ dữ liệu?`,`<p class="h" id="hint">Môn học, tài liệu, câu hỏi, bài làm, ghi chú, ảnh thẻ, mã PIN và các bản cất cũ trong app sẽ mất hẳn. Tệp sao lưu bạn đã lưu ở chỗ khác thì còn.</p>${ME.pin?eye('px','Mã PIN đang dùng',''):''}<label class="cat1"><input type="checkbox" id="hieu"><i></i><span>Mình hiểu là không lấy lại được</span></label><div class="row"><button type="button" class="later" id="thoi">Thôi</button><button class="go do">Xóa và đóng app</button></div>`],
    molai:()=>[`Mở lại app là xong`,`${THUNG}<p class="h" id="hint">Tệp dùng được: ${MOI.documents} tài liệu, ${MOI.questions} câu hỏi. Đóng app rồi mở lại là vào bản này. Dữ liệu cũ đã cất riêng, PIN giữ nguyên.</p><button class="go">Đóng app</button>`]};
    let MA='',MOI=null,DOI=0; // the recovery code while its sheet lies open; what a backup holds; which sheet lies open
    const REST=['#treo','#lich','.ke','.ngan','.dodac'],G=$('#giay');
    let from=null,busy=false;
    function paper(k,by){
      if(!ME||!PAPER[k]||busy)return;
      DOI++;
      if(!G.hidden)shut(true);
      from=by||$(`[data-to=${k}]`);
      const[h,body]=PAPER[k]();
      G.innerHTML=`<header><h2 id="gt">${h}</h2>${X}</header><form novalidate>${body}</form>`;
      G.hidden=false;
      $('#phong').dataset.mo=k;
      REST.forEach(s=>$(s).inert=true);
      from.classList.contains('nk')&&from.classList.add('mo');
      const a=mid(G),b=mid(from),small=phone();
      run(G,small?[{transform:'translateY(100%)'},{transform:'none'}]:[{transform:`translate(${b.x-a.x}px,${b.y-a.y}px) scale(.12) rotate(-14deg)`,opacity:.4},{opacity:1,offset:.4},{transform:'none',opacity:1}],{duration:small?300:360,easing:small?EASE:POP});
      G.querySelector('.dong').onclick=()=>shut();
      G.querySelector('form').onsubmit=e=>{e.preventDefault();busy||SAVE[k]?.()};
      G.querySelectorAll('.eye button').forEach(b=>b.onclick=()=>{
        const i=b.previousElementSibling,on=i.type==='password';
        i.type=on?'text':'password';
        b.textContent=on?'Ẩn':'Hiện';
        b.setAttribute('aria-pressed',on);
        i.focus()
      });
      G.querySelectorAll('.f input:not([type=range])').forEach(i=>{
        i.onfocus=()=>{
          const c=mid(i);
          look(c.x,c.y);
          hold=i.type==='password'?'shut':i.closest('.eye')?'peek':'';
          clearInterval(talker);
          mood(base())
        };
        i.onblur=()=>{hold='';mood(base())};
        i.oninput=()=>{i.removeAttribute('aria-invalid')}
      });
      G.querySelectorAll('.ray').forEach(i=>i.oninput=()=>{
        $('#'+i.id+'o').textContent=`${i.value} ${i.dataset.u}`;
        if(i.id==='cau'){
          const v=+i.value,[m,s]=v<=5?['sleep','Nhẹ nhàng thôi.']:v<=12?['idle','Vừa sức.']:v<20?['happy','Chăm đấy!']:['wow','Cháy hết mình!'];
          if(m!==i.m){
            i.m=m;
            hold=m;
            clearInterval(talker);
            mood(m);
            $('#say').textContent=s;
            if(MOVE[m])run(lean,MOVE[m][0].map(transform=>({transform})),{duration:MOVE[m][1]})
          }
        }
      });
      BIND[k]?.();
      say({xoa:'Khoan! Sao lưu một bản trước đã nhé?',hoc:'Muốn học nhiều hay ít? Đẩy xe thử đi.',gioithieu:'Mình ra câu hỏi nhờ mấy thứ này đây.',tam:'Nói thật nhé, mình chỉnh số câu theo bạn.',anh:'Chọn tấm nào tươi tươi vào nhé.',pin:'Mình nhắm mắt rồi, gõ đi.',amthanh:'Đài của mình đó. Vặn cho vừa tai nhé.',makp:'Cất mã này ở chỗ khác nhé. Đừng đưa mình, cháy mất đấy!',saoluu:'Gói đồ mang đi, hay mở thùng cũ ra?',nhap:'Xem kỹ ngày rồi hãy nhập nhé.',molai:'Hẹn gặp lại bạn sau vài giây!'}[k]);
      const c=mid(G);
      look(c.x,c.y);
      (k==='tam'&&!G.querySelector('[aria-pressed=true]')?G.querySelector('.mat3 button'):G.querySelector(k==='tam'?'[aria-pressed=true]':k==='anh'?'.go':k==='makp'?'#chep':k==='amthanh'?'#dai':k==='saoluu'||k==='molai'?'.go':k==='nhap'||k==='xoa'?'#thoi':small?'.dong':'input:checked,input'))?.focus({preventScroll:true,focusVisible:false})
    }
    async function shut(now){
      if(G.hidden||!now&&G.dataset.giu)return;
      lacLu?.cancel();
      lacLu=null;
      delete $('#phong').dataset.mo;
      REST.forEach(s=>$(s).inert=false);
      from?.classList.remove('mo');
      hold='';
      mood(base());
      face.style.transform='';
      const a=mid(G),b=mid(from),back=from;
      if(!now){
        busy=true;
        await run(G,phone()?[{transform:'none'},{transform:'translateY(100%)'}]:[{transform:'none',opacity:1},{transform:`translate(${b.x-a.x}px,${b.y-a.y}px) scale(.12) rotate(-10deg)`,opacity:.3}],{duration:210,easing:'ease-in'});
        busy=false
      }
      G.hidden=true;
      G.innerHTML='';
      now||back?.focus({preventScroll:true,focusVisible:false});
      now||hello()
    }
    $$('[data-to]').forEach(b=>b.onclick=()=>paper(b.dataset.to,b));
    $('#mo').onclick=()=>busy||shut();
    root.addEventListener('keydown',e=>{if(e.key==='Escape'&&!resting&&!G.hidden&&!busy&&!how.covered())shut()});
    function wrong(i,text){
      const h=$('#hint');
      h.className='h bad';
      h.textContent=text;
      h.setAttribute('role','alert');
      i?.setAttribute('aria-invalid','true');
      i?.focus();
      act('sad',1300);
      run(G,[0,-9,7,-4,0].map(x=>({transform:`translateX(${x}px)`})),{duration:300})
    }
    const wait=ms=>new Promise(r=>setTimeout(r,calm?0:ms));
    async function done(text,face='happy'){
      update();
      const by=from;
      await shut();
      act(face,1000);
      say(text);
      if(by?.classList.contains('nk'))run(by,[{transform:'scale(1.05)'},{transform:'none'}],{duration:260,easing:POP})
    }
    // ---- the photo: cut out in the browser, always covering the frame ----
    let C={};
    function canh(){
      const F=$('#cat'),w=F.clientWidth,h=F.clientHeight,W=C.cv.width,H=C.cv.height,k=Math.max(w/W,h/H)*C.z,x=(W*k-w)/2,y=(H*k-h)/2;
      C.k=k;
      C.x=Math.max(-x,Math.min(x,C.x));
      C.y=Math.max(-y,Math.min(y,C.y));
      C.cv.style.transform=`translate(${(w-W)/2+C.x}px,${(h-H)/2+C.y}px) scale(${k})`
    }
    function phong(z){
      z=Math.max(1,Math.min(3,z));
      C.x*=z/C.z;
      C.y*=z/C.z;
      C.z=z;
      $('#zoom').value=Math.round(z*100);
      $('#zoomo').textContent=Math.round(z*100)+' %';
      canh()
    }
    async function nhan(f){
      if(!f)return;
      if(!/^image\//.test(f.type))return wrong(null,'Tệp này không phải ảnh. Chọn ảnh JPG, PNG hoặc WebP nhé.');
      if(f.size>25e6)return wrong(null,'Ảnh này nặng hơn 25 MB. Chọn ảnh nhỏ hơn nhé.');
      let b;
      try{b=await createImageBitmap(f)}catch{return wrong(null,'Máy không mở được ảnh này. Chọn ảnh JPG, PNG hoặc WebP nhé.')}
      if(G.hidden||!$('#cat'))return;
      if(Math.min(b.width,b.height)<150)return wrong(null,'Ảnh này nhỏ quá, dán lên thẻ sẽ bị mờ.');
      const k=Math.min(1,1400/Math.max(b.width,b.height)),cv=document.createElement('canvas'),g=cv.getContext('2d');
      cv.width=Math.round(b.width*k);
      cv.height=Math.round(b.height*k);
      const n=g.createLinearGradient(0,0,0,cv.height);
      n.addColorStop(0,'#5fb0f5');
      n.addColorStop(1,'#2f7fd8');
      g.fillStyle=n;
      g.fillRect(0,0,cv.width,cv.height);
      g.imageSmoothingQuality='high';
      g.drawImage(b,0,0,cv.width,cv.height);
      b.close();
      C={cv,z:1,x:0,y:cv.height>cv.width*1.34?1e4:0};
      $('#hinh').replaceChildren(cv);
      phong(1);
      if(cv.height>cv.width*1.34){C.y*=.55;canh()}nutanh();
      const h=$('#hint');
      h.className='h';
      h.removeAttribute('role');
      h.textContent='Kéo cho mặt nằm trong vòng tròn, phần đó hiện ở góc trên.';
      act('happy',900);
      say('Ồ, đẹp đấy! Kéo cho cân nhé.');
      $('#cat').focus({preventScroll:true,focusVisible:false})
    }
    function nutanh(){
      const c=!!C.cv,a=$('#go');
      $('#cat').classList.toggle('keo',c);
      $('#ozoom').hidden=!c;
      G.querySelector('.go').textContent=c?'Dán vào thẻ':ME.anh?'Ảnh khác':'Chọn ảnh';
      a.hidden=!c&&!ME.anh;
      a.textContent=c?'Ảnh khác':'Dùng hình lửa'
    }
    function xuat(){
      const F=$('#cat'),w=F.clientWidth,h=F.clientHeight,o=document.createElement('canvas'),g=o.getContext('2d'),q=384/w;
      o.width=384;
      o.height=512;
      g.imageSmoothingQuality='high';
      g.setTransform(q*C.k,0,0,q*C.k,(w/2+C.x)*q,(h/2+C.y)*q);
      g.drawImage(C.cv,-C.cv.width/2,-C.cv.height/2);
      return new Promise(r=>o.toBlob(r,'image/jpeg',.87))
    }
    // the server looks at the PIN; it says how many tries are left, or how long to wait
    const thieu=c=>c.value.length<4&&(wrong(c,'Gõ mã PIN đang dùng.'),true);
    const chua=(c,r)=>{
      c.value='';
      wrong(c,r.wait?`Sai nhiều lần quá. Chờ ${r.wait<60?`${r.wait} giây`:`${Math.ceil(r.wait/60)} phút`} rồi thử lại.`:r.left?`Mã đang dùng không đúng, còn ${r.left} lần.`:r.text)
    };
    // asks the server while the button says so; nothing else can be pressed meanwhile
    async function cho(text,f){
      const b=G.querySelector('.go'),old=b.textContent;
      busy=true;
      b.textContent=text;
      b.setAttribute('aria-busy','true');
      const r=await f();
      busy=false;
      b.textContent=old;
      b.removeAttribute('aria-busy');
      return r
    }
    let TEP;
    // what is heard follows what is seen at once; a value is stored when it is let go (PUT /settings, CONTRACT C36)
    let lacLu;
    const hop=()=>how.hear({sound_on:ME.tieng,sound_volume:ME.toTieng/100,music_on:ME.nhac,music_volume:ME.toNhac/100});
    const BIND={
    amthanh(){
      const D=$('#dai'),ve=()=>{
        const co=ME.tieng&&ME.nhac;
        D.setAttribute('aria-checked',ME.tieng);
        D.classList.toggle('nhac',ME.nhac);
        D.style.setProperty('--kim',(ME.tieng?ME.nhac?ME.toNhac:ME.toTieng:0)*.44+'px');
        $('#htieng').inert=!ME.tieng;
        $('#hnhac').inert=!ME.tieng;
        $('#tonhac').disabled=!ME.nhac;
        $('#tonhac').style.opacity=ME.nhac?1:.42;
        $('#totiengo').textContent=ME.toTieng+' %';
        $('#tonhaco').textContent=ME.nhac?ME.toNhac+' %':'Tắt';
        $('#hint').textContent=ME.tieng?'Bấm vào đài để tắt hết.':'Đang tắt hết. Bấm vào đài để bật lại.';
        hop();
        draw();
        if(co&&!calm)lacLu??=lean.animate([{transform:'rotate(-3deg)'},{transform:'rotate(3deg)'}],{duration:780,iterations:Infinity,direction:'alternate',easing:'ease-in-out'});
        else{lacLu?.cancel();lacLu=null}
      };
      const keu=()=>AM.phat('dung',0),cat=async(name,value)=>{
        const text=await how.keepSound(name,value);
        if(!text)return;
        ME={...ME,...how.facts()};
        if(!D.isConnected)return draw();
        $('#conhac').checked=ME.nhac;
        $('#totieng').value=ME.toTieng;
        $('#tonhac').value=ME.toNhac;
        ve();
        wrong(null,text)
      },noi=(m,t,loud)=>{
        loud&&AM.loi(t,m);
        hold=m;
        clearInterval(talker);
        mood(m);
        $('#say').textContent=t
      };
      D.onclick=()=>{
        ME.tieng=!ME.tieng;
        ve();
        run(D,[{transform:'none'},{transform:'scale(1.04,.93)'},{transform:'none'}],{duration:240});
        ME.tieng?(keu(),how.music(),noi('happy','Có tiếng rồi!',1)):noi('sleep','Suỵt… im lặng học bài.');
        cat('sound_on',ME.tieng)
      };
      $('#conhac').onchange=e=>{
        ME.nhac=e.target.checked;
        ve();
        ME.nhac?(how.music(),noi('happy','Nhạc lên!',1)):noi('idle','Tắt nhạc, còn tiếng khi học.',1);
        cat('music_on',ME.nhac)
      };
      $('#totieng').addEventListener('input',e=>{
        ME.toTieng=+e.target.value;
        ve();
        ME.toTieng>=85?noi('wow','Ối, to quá!'):noi('idle',ME.toTieng<=20?'Nhỏ xíu.':'Vừa tai.')
      });
      $('#totieng').onchange=()=>{keu();cat('sound_volume',ME.toTieng/100)};
      $('#tonhac').onchange=()=>cat('music_volume',ME.toNhac/100);
      $('#tonhac').addEventListener('input',e=>{
        ME.toNhac=+e.target.value;
        ve();
        ME.toNhac>=85?noi('wow','Ối, to quá!'):noi('idle',ME.toNhac<=20?'Nhỏ xíu.':'Vừa tai.')
      });
      ve();
      how.music()
    },
    molai(){G.dataset.giu=1;G.querySelector('.dong').hidden=true},      // the server answers nothing else until the next start
    makp(){
      const ma=MA.split('-'),so=$('#mave');
      G.dataset.giu=1; // not before the person says the code is kept
      G.querySelector('.dong').hidden=true;
      ma.forEach((m,i)=>{
        const e=document.createElement('span');
        e.textContent=m;
        so.append(e);
        run(e,[{transform:'scale(.3)',opacity:0},{transform:'scale(1.16)',opacity:1,offset:.6},{transform:'none',opacity:1}],{duration:260,delay:340+i*90,fill:'backwards',easing:'ease-out'})
      });
      $('#chep').onclick=async()=>{
        try{await navigator.clipboard.writeText(MA)}catch{getSelection().selectAllChildren(so);document.execCommand('copy');getSelection().removeAllRanges()}$('#chep').textContent='Đã chép';
        act('happy',800)
      }
    },
    xoa(){
      $('#thoi').onclick=()=>busy||paper('saoluu',from);
      const c=$('#px');
      if(c){c.inputMode='numeric';c.maxLength=5;c.addEventListener('input',()=>c.value=c.value.replace(/\D/g,''))}
    },
    saoluu(){
      $('#xoahet').onclick=()=>busy||paper('xoa',from);
      $('#nhap').onclick=()=>busy||$('#tepsl').click();
      $('#tepsl').onchange=e=>{
        const f=e.target.files[0];
        e.target.value='';
        if(!f)return;
        if(!/\.zip$/i.test(f.name))return wrong(null,'Tệp này không phải bản sao lưu của FocusDesk. Dữ liệu của bạn vẫn nguyên.');
        TEP=f;
        paper('nhap',from)
      }
    },
    nhap(){
      const t=new Date(TEP.lastModified),z=x=>String(x).padStart(2,'0');
      $('#slten').textContent=TEP.name;
      $('#sltin').textContent=`${Math.max(.1,TEP.size/1048576).toFixed(1).replace('.',',')} MB, lưu lúc ${z(t.getHours())}:${z(t.getMinutes())}, ${z(t.getDate())}/${z(t.getMonth()+1)}/${t.getFullYear()}`;
      $('#thoi').onclick=()=>busy||paper('saoluu',from)
    },
    async gioithieu(){
      $('#huongdan').onclick=()=>how.guide();
      const mine=DOI,a=await how.about();
      if(mine!==DOI||G.hidden)return;
      const them=$('#them'),h=(tag,text)=>Object.assign(document.createElement(tag),{textContent:text});
      if(!a)return them.append(h('p','Chưa đọc được phần này. Đóng rồi mở lại nhé.'));
      const nguon=h('p','Mã nguồn: '),link=/^https:\/\//.test(a.source_url)?Object.assign(h('a',a.source_url),{href:a.source_url,target:'_blank',rel:'noopener'}):h('span',a.source_url);
      nguon.append(link);
      $('#ban').textContent=`Phiên bản ${a.version_name} (số kỹ thuật ${a.version})`;
      them.append(h('p','Dữ liệu của bạn nằm ở'),h('code',a.data_dir),nguon,...[{title:'Chính sách quyền riêng tư, toàn văn',text:a.privacy},...a.licences].map(({title,text})=>{
        const d=document.createElement('details');
        d.append(h('summary',title),h('pre',text));
        return d
      }))
    },
    pin(){
      ME.pin&&($('#tatpin').onclick=async()=>{
        const c=$('#pc');
        if(busy||thieu(c))return;
        const r=await cho('Đang tắt…',()=>how.pinOff(c.value));
        r.ok?done('Tắt PIN rồi. Mở app là vào thẳng.'):chua(c,r)
      });
      G.querySelectorAll('.eye input').forEach(i=>{
        i.inputMode='numeric';
        i.maxLength=5;
        i.addEventListener('input',()=>i.value=i.value.replace(/\D/g,''))
      })
    },
    anh(){
      C={};
      const F=$('#cat'),T=$('#tepanh');
      nutanh();
      T.onchange=()=>{nhan(T.files[0]);T.value=''};
      F.onclick=()=>C.cv||T.click();
      $('#go').onclick=()=>{
        if(busy)return;
        if(C.cv)return T.click();
        cho('Đang gỡ…',()=>how.photo(null)).then(text=>text?wrong(null,text):done('Được, để mình chụp thay bạn!'))
      };
      $('#zoom').addEventListener('input',e=>phong(e.target.value/100));
      F.addEventListener('wheel',e=>{if(C.cv){e.preventDefault();phong(C.z*(e.deltaY<0?1.07:.935))}},{passive:false});
      F.onpointerdown=e=>{
        if(!C.cv||e.button)return;
        F.setPointerCapture(e.pointerId);
        const x=e.clientX-C.x,y=e.clientY-C.y;
        F.onpointermove=m=>{
          C.x=m.clientX-x;
          C.y=m.clientY-y;
          canh()
        }
      };
      F.onpointerup=F.onpointercancel=()=>F.onpointermove=null;
      F.onkeydown=e=>{
        if(!C.cv)return(e.key==='Enter'||e.key===' ')&&(e.preventDefault(),T.click());
        const d={ArrowLeft:[-9,0],ArrowRight:[9,0],ArrowUp:[0,-9],ArrowDown:[0,9]}[e.key];
        if(d){
          e.preventDefault();
          C.x+=d[0];
          C.y+=d[1];
          canh()
        }else if('+=-'.includes(e.key)){e.preventDefault();phong(C.z*(e.key==='-'?.92:1.08))}
      };
      F.ondragenter=F.ondragover=e=>{e.preventDefault();F.classList.add('tren')};
      F.ondragleave=()=>F.classList.remove('tren');
      F.ondrop=e=>{
        e.preventDefault();
        F.classList.remove('tren');
        nhan(e.dataTransfer.files[0])
      }
    },
    tam(){
      G.querySelectorAll('.mat3 button').forEach((b,k)=>{
        const[,m,s]=TAM[k];
        b.onpointerenter=b.onfocus=()=>{hold=m;mood(m)};
        b.onpointerleave=()=>{hold='';mood(base())};
        b.onclick=async()=>{
          if(busy)return;
          const v=b.querySelector('svg'),a=mid(v),q=mid($('#flame')),f=document.createElement('div'),z=box($('#flame')),y=z.top+z.height*.72;
          if(!calm){
            busy=true;
            f.style.cssText=`position:fixed;z-index:80;left:${a.x}px;top:${a.y}px;width:${a.w}px;pointer-events:none;transform:translate(-50%,-50%)`;
            f.innerHTML=CUI[k];
            f.firstChild.style.cssText='display:block;width:100%;height:auto;overflow:visible';
            B.append(f);
            v.style.visibility='hidden';
            mood('wow');
            await run(f,[{transform:'translate(-50%,-50%)'},{transform:`translate(-50%,-50%) translate(${(q.x-a.x)*.5}px,${Math.min(0,y-a.y)-130}px) rotate(-190deg) scale(1.05)`,offset:.5},{transform:`translate(-50%,-50%) translate(${q.x-a.x}px,${y-a.y}px) rotate(-360deg) scale(.14)`}],{duration:680,easing:'ease-in-out'});
            f.remove();
            burst(q.x,y,8,['#e6c08a','#8a5a35','#ffd666']);
            busy=false
          }
          how.mood(k);
          done(s(ME.co[k]),k===2?'wow':'happy')
        }
      })
    }};
    const goi=(k,dau,cuoi)=>run(G.querySelector(k),dau,{duration:cuoi,easing:'ease-in',fill:'forwards'});
    const SAVE={
    async makp(){
      if(!$('#cat').checked)return wrong(null,'Cất mã ở chỗ khác trước, rồi đánh dấu vào ô.');
      MA='';
      delete G.dataset.giu;
      await done('Xong! Lần sau mở app dùng mã PIN nhé.')
    },
    async saoluu(){
      const b=G.querySelector('.go');
      busy=true;
      b.textContent='Đang gói…';
      b.setAttribute('aria-busy','true');
      mood('think');
      const packed=how.backup();
      await Promise.all([...G.querySelectorAll('.do')].map((e,i)=>run(e,[{transform:'none'},{transform:'translateY(-16px)',offset:.3},{transform:'translateY(52px)'}],{duration:380,delay:i*130,easing:'ease-in',fill:'forwards'})));
      goi('.mo1',[{opacity:1},{opacity:0}],90);
      await goi('.dong1',[{transform:'translateY(-62px) rotate(-5deg)',opacity:1},{transform:'none',opacity:1}],190);
      await run(G.querySelector('.thung'),[{transform:'none'},{transform:'scale(1.05,.9)'},{transform:'none'}],{duration:220});
      const t=mid(G.querySelector('.thung'));
      burst(t.x,t.y,12);
      await wait(260);
      const r=await packed;
      busy=false;
      if(!r.ok){
        paper('saoluu',from);
        return wrong(null,r.text)
      }
      r.save();
      await done(`Gói xong: ${r.name}`)
    },
    async nhap(){
      mood('think');
      const r=await cho('Đang nhập…',()=>how.restore(TEP));
      mood(base());
      if(!r.ok)return wrong(null,r.text);
      MOI=r;
      paper('molai',from)
    },
    async xoa(){
      const c=$('#px');
      if(c&&thieu(c))return;
      if(!$('#hieu').checked)return wrong(null,'Đánh dấu vào ô trước đã. Chưa xóa gì.');
      const r=await cho('Đang xóa…',()=>how.erase(c?c.value:''));
      if(!r.ok)return c?chua(c,r):wrong(null,r.text);
      await how.quit()||wrong(null,'Đóng cửa sổ này là dữ liệu được xóa.')
    },
    async molai(){await how.quit()||wrong(null,'Đóng cửa sổ này rồi mở lại app nhé.')},
    async pin(){
      const a=$('#p1'),b=$('#p2');
      const c=$('#pc');
      if(ME.pin&&thieu(c))return;
      if(a.value.length<4)return wrong(a,'Mã PIN cần 4 hoặc 5 số.');
      if(a.value!==b.value)return wrong(b,'Hai lần gõ chưa giống nhau.');
      const r=await cho('Đang lưu…',()=>how.setPin(a.value,c?.value));
      if(!r.ok)return c?chua(c,r):wrong(a,r.text);
      if(c)return done('Nhớ mã mới rồi. Mã khôi phục cũ vẫn dùng được.');
      MA=r.recovery;
      update();
      paper('makp',from)
    },
    async anh(){
      if(!C.cv)return $('#tepanh').click();
      const blob=await xuat(),a=box($('#cat')),l=document.createElement('i');
      l.className='loe';
      $('#cat').append(l);
      busy=true;
      await run(l,[{opacity:0},{opacity:1,offset:.3},{opacity:0}],{duration:240});
      busy=false;
      const text=await cho('Đang dán…',()=>how.photo(blob));
      l.remove();
      if(text)return wrong(null,text);
      if(calm)return done('Tách! Lên hình đẹp đấy.','wow');
      const url=how.facts().anh;
      const f=document.createElement('div');
      f.className='bayanh';
      f.innerHTML=`<img alt="" src="${url}">`;
      f.style.cssText=`left:${a.left}px;top:${a.top}px;width:${a.width}px;height:${a.height}px`;
      B.append(f);
      shut();
      const b=box($('#anh')),x=b.left+b.width/2-a.left-a.width/2,y=b.top+b.height/2-a.top-a.height/2,k=b.width/a.width;
      await run(f,[{transform:'none'},{transform:`translate(${x*.45}px,${y*.5-90}px) rotate(11deg) scale(${.35+k*.75})`,offset:.5},{transform:`translate(${x}px,${y}px) rotate(-3deg) scale(${k})`}],{duration:560,easing:'cubic-bezier(.5,0,.5,1)'});
      f.remove();
      update();
      run($('#anhb'),[{transform:'scale(1.16,.88)'},{transform:'scale(.95,1.06)',offset:.5},{transform:'none'}],{duration:320,easing:POP});
      const c=mid($('#anh'));
      burst(c.x,c.y,12);
      act('wow',1300);
      say('Tách! Lên hình đẹp đấy.')
    },
    async hoc(){
      const c=+$('#cau').value,text=await cho('Đang lưu…',()=>how.lesson(c));
      text?wrong(null,text):done(`Ghi rồi: mỗi bài ${c} câu.`)
    }};
    // ---- every time the page opens it fills itself again ----
    function num(e,delay,dur=750){
      const end=+e.textContent;
      if(calm||!Number.isFinite(end))return;
      cancelAnimationFrame(e.raf);
      const t0=performance.now()+delay;
      e.textContent=0;
      (function f(t){
        const k=Math.min(1,Math.max(0,(t-t0)/dur));
        e.textContent=Math.round(end*(1-(1-k)**3));
        if(k<1)e.raf=requestAnimationFrame(f)
      })(performance.now())
    }
    function stampIn(delay){
      run($('#dau'),[{transform:'rotate(-30deg) scale(2.600)',opacity:0},{transform:'rotate(-14deg) scale(.92)',opacity:1,offset:.6},{transform:'rotate(-14deg)',opacity:1}],{duration:340,delay,fill:'backwards',easing:'ease-in'})
    }
    function enter(){
      if($('#the').classList.contains('lat')){
        $('#the').classList.remove('lat');
        $('.truoc').inert=false;
        $('.sau').inert=true
      }
      run($('#treo'),[{transform:'translateY(-75%) rotate(-9deg)'},{transform:'translateY(2%) rotate(5deg)',offset:.42},{transform:'rotate(-2.600deg)',offset:.66},{transform:'rotate(1.200deg)',offset:.85},{transform:'none'}],{duration:1050,easing:'ease-out'});
      run($('#thanh i'),[{transform:'scaleX(0)'},{}],{duration:800,delay:420,fill:'backwards'});
      $$('[data-n]').forEach((e,k)=>num(e,240+k*60));
      run($('#ma'),[{clipPath:'inset(0 100% 0 0)'},{clipPath:'inset(0)'}],{duration:600,delay:520,fill:'backwards',easing:'steps(20)'});
      stampIn(980);
      $$('.sach').forEach((e,k)=>{
        run(e,[{transform:'translateY(115%)'},{transform:'translateY(-5%)',offset:.7},{transform:'none'}],{duration:420,delay:120+k*65,fill:'backwards'});
        e.animate&&!calm&&e.animate([{transform:'scaleY(0)'},{transform:`scaleY(${ME.sach[k][1]/100})`}],{pseudoElement:'::before',duration:700,delay:380+k*70,fill:'backwards',easing:EASE});
        num2(e.querySelector('span'),380+k*70)
      });
      $$('.cau').forEach((e,k)=>{
        if(k===moi)return;
        run(e,[{transform:'translateY(-46px)',opacity:0},{transform:'none',opacity:1,offset:.6},{transform:'scale(1.05,.94)',offset:.78},{transform:'none'}],{duration:380,delay:160+k*80,fill:'backwards',easing:'ease-in'});
        setTimeout(()=>swirlIn(e),420+k*80)
      });
      burns()&&act('wow',900,true);
      if(moi<0)hello(true);
      else land($$('.cau')[moi]);
      moi=-1
    }
    // a globe won in a fight lands last and harder than the others, and the flame is proud of it
    let moi=-1;
    function land(e){
      const b=ME.boss[e.dataset.k];
      say(`${b.mon} về tới rồi kìa!`,'','',true);
      setTimeout(()=>$('.ke').scrollIntoView({block:'center',behavior:calm?'auto':'smooth'}),350);
      run(e,[{transform:'translateY(-80cqh) scale(1.5)'},{transform:'none',offset:.6},{transform:'scale(1.12,.84)',offset:.74},{transform:'scale(.96,1.05)',offset:.88},{transform:'none'}],{duration:640,delay:1050,fill:'backwards',easing:'ease-in'});
      setTimeout(()=>{
        const c=mid(e);
        swirlIn(e);
        burst(c.x,c.y,16);
        $$('.cau').forEach((o,k)=>o!==e&&run(o,[{transform:'none'},{transform:`translateY(-10px) rotate(${k%2?3:-3}deg)`},{transform:'none'}],{duration:280}));
        act('wow',1500,true);
        say(`Đẹp chưa! ${b.mon} được ${b.sao} sao.`,'Xem đường ray','path:'+b.id,true)
      },calm?0:1430)
    }
    function num2(e,delay){
      const p=parseInt(e.textContent);
      if(calm)return;
      const t0=performance.now()+delay;
      e.textContent='0%';
      (function f(t){
        const k=Math.min(1,Math.max(0,(t-t0)/700));
        e.textContent=Math.round(p*(1-(1-k)**3))+'%';
        if(k<1)requestAnimationFrame(f)
      })(performance.now())
    }
    const swirlIn=e=>e.querySelectorAll('.kinh i').forEach((p,k)=>run(p,[{transform:`translate(${(2-k)*50}%,${-420-k*60}%) rotate(${160+k*50}deg)`},{transform:'none'}],{duration:900,easing:'ease-in-out'}));
    // ---- what the app may ask for ----
    /** The numbers may have changed: the page takes them over where it stands. */
    function update(){
      const facts=how.facts();
      if(!facts)return false;
      ME=facts;
      draw();
      return true
    }
    /** The page is opened. `won`: the boss just beaten, {id, ngay}; its globe lands on the shelf. */
    function open(won){
      resting=false;
      lean.style.visibility='inherit';
      if(!update())return false;
      fire.play();
      if(G.hidden){
        moi=won?ME.boss.findIndex(b=>b.sao&&b.id===won.id&&b.ngay===won.ngay):-1;
        enter()
      }
      return true
    }
    /** Another page is opened. A sheet that must not be closed yet, or waits for an answer, still lies there on the way back. */
    function rest(){
      resting=true;
      // Said on the flame itself: Qt WebEngine 140 lets an element that was once animated miss that its page is shown again.
      lean.style.visibility='hidden';
      fire.pause();
      G.dataset.giu||busy||shut(true)
    }
    fire.pause();
    // what is drawn ahead in one go (js/warm.js): all of it at once held Trang chủ for 100 ms
    const parts=['#tuong,#toi,#quang','.treo','.cuaso,.lich','.ke','.dodac','.ngan'].map(s=>$$(s));
    return{open,rest,update,parts,paper:k=>paper(k,k==='anh'?$('#anhb'):undefined)}
  }

  root.FocusDeskCorner = { mount };
})(window);
