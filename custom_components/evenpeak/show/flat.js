import { skyOf } from "./weather.js";
// A drawn picture for devices without 3D graphics. Same input as the 3D one, in kW.
const noise = (i, s) => { const x = Math.sin(i * 127.1 + s * 311.7) * 43758.5; return x - Math.floor(x); }, k = (v, n = 1) => v.toFixed(n);
export function drawFlat(s, n, dark) {
 const small=s.clientWidth<760,W=small?400:1200,H=small?600:560,G=small?505:462,night=n.hour<n.rise||n.hour>n.set;
 const sky=night?['#0a1530','#3b3f6b']:dark?['#1d4a70','#7ba6b8']:['#8fcdf0','#fdeccb'],far=night?'#2b3158':dark?'#5a8398':'#b9d3dc',mid=night?'#1f2748':dark?'#3f6a7c':'#93b9c1',near=night?'#19203a':dark?'#2c5355':'#6f9f95',gr=night?'#10182c':dark?'#1f403d':'#e9f1ee',gr2=night?'#0c1222':dark?'#19342f':'#d2e2dc';
 const grey=skyOf(n.sky,night,dark);if(grey)sky.splice(0,2,...grey);
 const tx=night||dark?'#fff':'#0f2230';
 const hs=small?.7:1,hx=small?2:300,bx=small?258:760,bs=small?.68:1,px=small?368:1070;
 const at=(x,y)=>[hx+x*hs,G+y*hs];// house coordinates: ground is y 0
 const P=(...p)=>p.map(q=>at(...q).map(v=>v.toFixed(1)).join()).join(' ');
 const roof=(u,v)=>[20+u*300+v*(-20+0)+ (1-v)*40*(1-2*u)*.9,-255+v*125];
 let panels='';const C=6,R=3,g=.012;for(let c=0;c<C;c++)for(let r=0;r<R;r++){const u=.07+c*.144,v=.08+r*.29,a=.144-g,b=.29-.03;
  panels+=`<polygon points="${P(roof(u,v),roof(u+a,v),roof(u+a,v+b),roof(u,v+b))}" fill="url(#pan)"/><polyline points="${P(roof(u+a/2,v),roof(u+a/2,v+b))}" stroke="#6f93c4" stroke-width=".7" opacity=".6"/>`}
 const ar=(n.hour-n.rise)/(n.set-n.rise||1),sx=night?(small?345:1010):(small?235:640+ar*330),sy=night?(small?135:95):(small?168:215-Math.sin(Math.PI*Math.min(1,Math.max(0,ar)))*85);
 const hills=(pts,f)=>`<path d="M0 ${H}L${pts.map(([x,y])=>`${x*W} ${G-y*(small?.75:1)}`).join('L')}L${W} ${H}Z" fill="${f}"/>`;
 const inv=at(322,-78),bw=92*bs,bh=190*bs,by=G-bh,lvl=n.soc/100,win=night?'#ffd987':dark?'#38586b':'#a9cbd9';
 const flow=(d,c,kw,rev)=>kw<.05?`<path d="${d}" fill="none" stroke="${c}" stroke-width="3" opacity=".3"/>`:`<path d="${d}" fill="none" stroke="${c}" stroke-width="${3+kw*.5}" opacity=".35" stroke-linecap="round"/><path class="dot" style="--t:${(3.4/(.7+kw*.45)).toFixed(2)}s${rev?';animation-direction:reverse':''}" d="${d}" fill="none" stroke="${c}" stroke-width="${6+kw*.55}" stroke-linecap="round" stroke-dasharray="0.1 23.9"/>`;
 const lab=(x,y,a,b,anchor='start',col=tx,big=small?20:28)=>`<text x="${x}" y="${y}" text-anchor="${anchor}" fill="${col}" font-size="${big}" font-weight="600">${a}</text><text x="${x}" y="${y+(small?17:22)}" text-anchor="${anchor}" fill="${col}" font-size="${small?14:16}">${b}</text>`;
 const charging=n.battery>.05,using=n.battery<-.05,rf=at(170,-190),stars=night?Array.from({length:small?26:60},(_,i)=>`<circle cx="${noise(i,1)*W}" cy="${noise(i,2)*G*.6}" r="${.6+noise(i,3)*1.1}" fill="#fff" opacity="${.3+noise(i,4)*.6}"/>`).join(''):'';
 const gold=night?'#ffc445':'#ffb300',blue=night||dark?'#7db4ff':'#1f6fd6',green=night||dark?'#3fe0ad':'#07966f';
 const w=n.sky||{},cl=night?'#4a5166':w.grey>.8?'#8f9ca6':'#f3f6f8',puff=(x,y,r)=>`<g fill="${cl}" opacity=".95"><ellipse cx="${x}" cy="${y}" rx="${r*1.9}" ry="${r*.62}"/><circle cx="${x-r*.6}" cy="${y-r*.35}" r="${r*.68}"/><circle cx="${x+r*.45}" cy="${y-r*.5}" r="${r*.85}"/></g>`;
 const top=small?150:60,clouds=Array.from({length:w.clouds||0},(_,i)=>puff((small?.08:.42)*W+(small?.92:.56)*W*((i*.37+.2)%1),top+noise(i,5)*50,(small?20:34)*(.8+noise(i,6)*.5))).join('');
 // Two equal copies above each other move down by one height, so the fall has no visible seam
 const drops=(c,f,t)=>c?[Array.from({length:Math.round(c/(small?6:3))},(_,i)=>[noise(i,7)*W,noise(i,8)*H,i])].map(a=>`<g class="fall" style="--t:${t}s">${[0,-H].map(o=>a.map(([x,y,i])=>f(x,y+o,i)).join('')).join('')}</g>`).join(''):'';
 const wet=night||dark?'#dcebf6':'#fff',count=Math.round((w.rain||0)/(small?9:4));
 // Three strengths of thin streaks, each one single path, so that many drops stay light for the browser
 const rain=count?`<g class="fall" style="--t:.8s" fill="none" stroke="${wet}" stroke-linecap="round">${[.35,.55,.8].map((o,k)=>`<path opacity="${o}" stroke-width="${.7+k*.25}" d="${[0,-H].map(up=>Array.from({length:Math.ceil(count/3)},(_,i)=>{const l=8+k*3+noise(i*3+k,9)*5;return `M${(noise(i*3+k,7)*W).toFixed()} ${(noise(i*3+k,8)*H+up).toFixed()}l${(-l*.1).toFixed(1)} ${l.toFixed(1)}`}).join('')).join('')}"/>`).join('')}</g>`:'';
 const weather=rain+drops(w.snow||w.hail,(x,y,i)=>`<circle cx="${x.toFixed()}" cy="${y.toFixed()}" r="${1.5+noise(i,9)*2}" fill="#fff"/>`,w.hail?.7:7)
  +(w.fog?[.5,.68,.84].map((y,i)=>`<ellipse cx="${W*(.3+i*.25)}" cy="${H*y}" rx="${W*.5}" ry="34" fill="${night?'#8d97ad':'#fff'}" opacity=".3"/>`).join(''):'')+(w.bolt?`<path d="M${W*.76} ${top+50}l-14 50h16l-20 56" fill="none" stroke="#ffe98a" stroke-width="5" stroke-linejoin="round"/>`:'');
 s.setAttribute('viewBox',`0 0 ${W} ${H}`);
 s.innerHTML=`<defs><linearGradient id="sky" x2="0" y2="1"><stop stop-color="${sky[0]}"/><stop offset=".82" stop-color="${sky[1]}"/></linearGradient>
 <linearGradient id="pan" x2="1" y2="1"><stop stop-color="${night?'#1b2a4c':'#274b86'}"/><stop offset="1" stop-color="${night?'#101a33':'#122b57'}"/></linearGradient>
 <radialGradient id="glow"><stop stop-color="${night?'#dfe6ff':'#fff3c4'}" stop-opacity=".9"/><stop offset="1" stop-color="${night?'#dfe6ff':'#ffe08a'}" stop-opacity="0"/></radialGradient>
 <linearGradient id="fill" x2="0" y2="1"><stop stop-color="#35d3a2"/><stop offset="1" stop-color="#0a8f6c"/></linearGradient>
 <linearGradient id="case" x2="1"><stop stop-color="#fbfcfd"/><stop offset="1" stop-color="#cfd8de"/></linearGradient></defs>
 <rect width="${W}" height="${H}" fill="url(#sky)"/>${stars}
 <circle cx="${sx}" cy="${sy}" r="${night?70:small?80:150}" fill="url(#glow)" opacity="${night?.35:1}"/>
 ${night?`<path d="M${sx-10} ${sy-24}a26 26 0 1 0 26 38a22 22 0 1 1-26-38z" fill="#eef1ff"/>`:`<circle cx="${sx}" cy="${sy}" r="${small?24:40}" fill="#ffc21f"/>`}
 ${hills([[0,120],[.07,165],[.13,140],[.2,205],[.24,188],[.28,232],[.33,178],[.4,150],[.47,176],[.55,128],[.64,168],[.71,150],[.79,212],[.84,190],[.9,222],[1,150]],far)}
 ${hills([[0,82],[.1,108],[.2,84],[.32,118],[.45,78],[.58,102],[.72,72],[.86,112],[1,86]],mid)}
 <path d="M0 ${G-28}Q${W*.25} ${G-78} ${W*.5} ${G-36}T${W} ${G-46}V${H}H0Z" fill="${near}"/>
 <rect y="${G-4}" width="${W}" height="${H-G+4}" fill="${gr}"/><path d="M0 ${G+42}Q${W*.4} ${G+18} ${W} ${G+52}V${H}H0Z" fill="${gr2}"/>
 ${clouds}
 ${n.pv>.05?flow(`M${sx} ${sy+(small?30:46)}Q${(sx+rf[0])/2+20} ${rf[1]-(small?10:20)} ${rf[0]+20*hs} ${rf[1]+8}`,gold,n.pv):''}
 <ellipse cx="${at(180,0)[0]}" cy="${G+4}" rx="${200*hs}" ry="${11*hs}" fill="#0b1b24" opacity=".16"/>
 <polygon points="${P([30,0],[30,-132],[310,-132],[310,0])}" fill="${night?'#3a4160':dark?'#c9d3d6':'#fffaf0'}"/><polygon points="${P([30,-132],[310,-132],[310,-112],[30,-112])}" fill="#0b1b24" opacity=".14"/>
 <polygon points="${P([250,-300],[278,-300],[278,-225],[250,-225])}" fill="${night?'#2c3350':'#b4685a'}"/>
 <polygon points="${P(roof(-.04,-.02),roof(1.0,-.02),roof(1.06,1.06),roof(-.06,1.06))}" fill="${night?'#20273f':'#7c3f38'}"/>${panels}
 ${[[62,-88],[122,-88],[238,-88]].map(([x,y])=>`<polygon points="${P([x,y],[x+42,y],[x+42,y+48],[x,y+48])}" fill="${win}" stroke="#fff" stroke-width="${3*hs}"/><polyline points="${P([x+21,y],[x+21,y+48])}" stroke="#fff" stroke-width="${2*hs}"/>`).join('')}
 <polygon points="${P([184,0],[184,-88],[222,-88],[222,0])}" fill="${night?'#6d4a36':'#8a5a3c'}"/><circle cx="${at(215,-42)[0]}" cy="${at(215,-42)[1]}" r="${2.6*hs}" fill="#ffe6a8"/>
 <path d="M${px} ${G+6}V${G-(small?215:300)}M${px-(small?24:46)} ${G-(small?196:272)}h${small?48:92}" stroke="${night?'#59617f':'#5e5148'}" stroke-width="${small?6:10}" stroke-linecap="round" fill="none"/>
 <path d="M${px} ${G-(small?200:277)}Q${px+60} ${G-(small?185:235)} ${W+30} ${G-(small?200:275)}" stroke="${night?'#59617f':'#5e5148'}" stroke-width="2" fill="none"/>
 ${flow(`M${px-(small?20:40)} ${G-(small?199:277)}Q${(px+inv[0])/2} ${G-(small?150:190)} ${inv[0]} ${inv[1]-8}`,blue,Math.abs(n.grid),n.grid<0)}
 ${flow(`M${inv[0]} ${inv[1]+22*hs}V${G+18*hs}H${bx+bw/2}V${G}`,green,Math.abs(n.battery),using)}
 <rect x="${inv[0]-13*hs}" y="${inv[1]-20*hs}" width="${28*hs}" height="${44*hs}" rx="${5*hs}" fill="#eef2f4" stroke="#8b99a3"/><circle cx="${inv[0]+1}" cy="${inv[1]-8*hs}" r="${3.4*hs}" fill="#17c08a"/>
 <ellipse cx="${bx+bw/2}" cy="${G+3}" rx="${bw*.68}" ry="${7*bs}" fill="#0b1b24" opacity=".2"/>
 <rect x="${bx+bw*.3}" y="${by-9*bs}" width="${bw*.4}" height="${14*bs}" rx="${4*bs}" fill="#8b99a3"/>
 <rect x="${bx}" y="${by}" width="${bw}" height="${bh}" rx="${15*bs}" fill="url(#case)"/>
 <rect x="${bx+9*bs}" y="${by+9*bs}" width="${bw-18*bs}" height="${bh-18*bs}" rx="${9*bs}" fill="#22313a"/>
 <clipPath id="cl"><rect x="${bx+9*bs}" y="${by+9*bs}" width="${bw-18*bs}" height="${bh-18*bs}" rx="${9*bs}"/></clipPath>
 <g clip-path="url(#cl)"><rect x="${bx}" y="${by+9*bs+(bh-18*bs)*(1-lvl)}" width="${bw}" height="${bh}" fill="url(#fill)"/>${[.25,.5,.75].map(v=>`<path d="M${bx+9*bs} ${by+9*bs+(bh-18*bs)*v}h${bw}" stroke="#22313a" stroke-width="2.5"/>`).join('')}</g>
 ${weather}
 <text x="${bx+bw/2}" y="${by+bh*.57}" text-anchor="middle" fill="#fff" font-size="${small?21:30}" font-weight="700" style="paint-order:stroke;stroke:#0b2a24;stroke-width:${small?4:5}px;stroke-linejoin:round">${k(n.soc,0)}%</text>
 ${n.pv>.05?lab(small?sx-32:sx+56,sy+(small?-2:2),k(n.pv)+' kW',`from the sun`,small?'end':'start'):''}
 ${lab(at(170,0)[0],G+(small?44:50),k(n.load)+' kW','house uses','middle')}
 ${lab(bx+bw/2,G+(small?44:50),k(Math.abs(n.battery))+' kW',charging?'charging':using?'giving power':'resting','middle')}
 ${small?lab(W-10,G-248,k(Math.abs(n.grid))+' kW',n.grid<-.05?'sold':'from the grid','end'):lab(px,G+50,k(Math.abs(n.grid))+' kW',n.grid<-.05?'sold':'from the grid','middle')}`;
}
