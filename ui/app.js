/* Harry — the app's page logic.
   Based on Iris's design script (design/voiceover-main.html); the demo parts are
   replaced with the real thing: the Gemini key, generating paragraphs, Redo,
   real playback, the waveform and the internet state. Projects, export and the
   remaining settings are step 3 and still behave like the design for now. */
const $=(q,r=document)=>r.querySelector(q), $$=(q,r=document)=>[...r.querySelectorAll(q)];
const CFG=window.HARRY_CFG||{};
const post=(o)=>{try{window.webkit.messageHandlers.harry.postMessage(JSON.stringify(o))}catch(e){}};
let tt,undoFn=null;function toast(m,ms){undoFn=null;const t=$('#toast');t.classList.remove('act');t.textContent=m;t.classList.add('show');clearTimeout(tt);tt=setTimeout(()=>t.classList.remove('show'),ms||2600)}
// toast with an Undo button: stays 6 s, Ctrl+Z (outside the text) also undoes
function toastUndo(m,fn){const t=$('#toast');t.innerHTML='';t.append(m);const b=document.createElement('button');b.className='undo';b.dataset.undo='';b.textContent='Undo';t.append(b);
  t.classList.add('show','act');undoFn=fn;clearTimeout(tt);tt=setTimeout(()=>{t.classList.remove('show','act');undoFn=null},6000)}
function runUndo(){const f=undoFn;undoFn=null;$('#toast').classList.remove('show','act');clearTimeout(tt);if(f)f()}
const S={gen:false,busy:false,ids:[],playing:false,t:0,speed:1,fmt:'MP3',offline:false,durs:[],total:0,audio:null,
  hasKey:!!CFG.hasKey,keyLast4:CFG.keyLast4||'',keyAdded:CFG.keyAdded||''};
const START=[
  "Okay so, real talk. You've been editing videos the hard way, and I've been there too.",
  "This is Flowcut. You drop your clip in, and it finds the best bits for you. No timeline, no headache.",
  "It cuts the silences, adds captions, and gets it ready for Reels, Shorts and TikTok in one go.",
  "Honestly? It took me two minutes. So yeah, give it a try. Link's right below."
];
const WPS=2.5; // casual pace ≈ 150 words a minute
const fmt=s=>{s=Math.max(0,Math.round(s));return Math.floor(s/60)+':'+String(s%60).padStart(2,'0')};
const esc=s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const W=$('#win');

/* ---------- script paragraphs ---------- */
function paraHTML(i,txt){return `<div class="para" data-i="${i}">
  <span class="n">${String(i+1).padStart(2,'0')}</span>
  <div class="tx" contenteditable="true" spellcheck="false" data-tx>${esc(txt)}</div>
  <div class="side-act"><span class="dur" data-dur>—</span>
    <div class="acts"><button class="mini" data-pp aria-label="Play paragraph"><svg viewBox="0 0 24 24" fill="currentColor"><path d="M7 4.5v15c0 .8.9 1.3 1.6.9l12-7.5c.6-.4.6-1.4 0-1.8l-12-7.5C7.9 3.2 7 3.7 7 4.5z"/></svg></button>
    <button class="mini regen" data-regen><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12a9 9 0 1 1-2.6-6.4M21 4v5h-5"/></svg>Redo</button>
    <button class="mini del" data-del aria-label="Delete paragraph" title="Delete paragraph"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 6.5h16M9 6.5V4.8c0-.7.6-1.3 1.3-1.3h3.4c.7 0 1.3.6 1.3 1.3v1.7M6.2 6.5l.9 12.8c.1.9.8 1.7 1.8 1.7h6.2c1 0 1.7-.8 1.8-1.7l.9-12.8M10 11v6M14 11v6"/></svg></button></div></div></div>`}
function render(){const sc=$('[data-script]');sc.innerHTML=START.map((t,i)=>paraHTML(i,t)).join('')+`<button class="addp" data-add><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><path d="M12 5v14M5 12h14"/></svg>Add paragraph</button>`;count();}
function paraText(p){const tx=p.querySelector('[data-tx]');return (p.classList.contains('playing')?(tx.dataset.raw||tx.innerText):tx.innerText).replace(/\s+/g,' ').trim()}
function texts(){return $$('.para').map(paraText)}
function count(){const t=texts().filter(Boolean),w=t.join(' ').split(/\s+/).filter(Boolean).length;
  $('[data-words]').textContent=w;$('[data-len]').textContent=fmt(w/WPS);$('[data-paras]').textContent=t.length;genNote();}
function mood(){return $('[data-mood]').value.trim()}
function setDur(p,html){p.querySelector('[data-dur]').innerHTML=html}

/* ---------- waveform ---------- */
const BARS=96;
function buildWave(peaks){const wv=$('[data-wave]');let h='';for(let i=0;i<BARS;i++){
    const v=peaks?.12+.88*(peaks[i]||0):.25+.75*Math.abs(Math.sin(i*.37)*Math.cos(i*.11)+.25*Math.sin(i*1.7));
    h+=`<i style="height:${Math.max(6,Math.min(100,Math.round(v*100)))}%"></i>`}wv.innerHTML=h;}
function total(){return S.total||S.durs.reduce((a,b)=>a+b,0)}
function paint(){const tot=total()||1,p=S.t/tot,n=Math.round(p*BARS);$$('[data-wave] i').forEach((b,i)=>b.classList.toggle('p',i<n));
  $('[data-cur]').textContent=fmt(S.t);
  // which paragraph is playing + word highlight
  let acc=0,idx=-1,frac=0;S.durs.forEach((d,i)=>{if(idx<0&&d>0&&S.t<acc+d){idx=i;frac=(S.t-acc)/d}acc+=d});
  $$('.para').forEach((p,i)=>{const on=S.playing&&i===idx;if(on&&!p.classList.contains('playing')){p.classList.add('playing');const tx=p.querySelector('[data-tx]');tx.dataset.raw=tx.innerText;tx.contentEditable='false';tx.innerHTML=tx.innerText.split(/(\s+)/).map(w=>/\s+/.test(w)?w:`<span class="w">${esc(w)}</span>`).join('')}
    if(!on&&p.classList.contains('playing')){p.classList.remove('playing');const tx=p.querySelector('[data-tx]');tx.textContent=tx.dataset.raw||tx.innerText;tx.contentEditable=S.busy?'false':'true'}
    if(on){const ws=p.querySelectorAll('.w'),k=Math.floor(frac*ws.length);ws.forEach((w,j)=>w.classList.toggle('said',j<=k))}});}
function marks(){const tot=total()||1;let acc=0;const out=[];S.durs.slice(0,-1).forEach(d=>{acc+=d;if(d>0&&acc<tot-.05)out.push(`<b style="left:${acc/tot*100}%"></b>`)});$('[data-marks]').innerHTML=out.join('')}

/* ---------- generate + redo (real Gemini, via harry.py) ---------- */
function genNote(){const n=texts().filter(Boolean).length;$('[data-gen-note]').textContent=S.offline?'Needs internet · reconnect to generate':
  !S.hasKey?'Add your Gemini key in Settings first':'Uses your Gemini key · '+n+' paragraph'+(n===1?'':'s')}
function lockScript(on){$$('[data-tx]').forEach(tx=>{if(!tx.closest('.playing'))tx.contentEditable=on?'false':'true'});
  const a=$('[data-add]');if(a)a.disabled=on;$('[data-script]').classList.toggle('locked',on);}
function setBusy(on,label){S.busy=on;if(on&&undoFn){undoFn=null;$('#toast').classList.remove('show','act')}lockScript(on);lockDel();const b=$('[data-gen]');b.disabled=on||S.offline;$('[data-orb]').classList.toggle('talk',on||S.playing);
  $('[data-gen-l]').textContent=label||(S.gen?'Generate again':'Generate voiceover');if(!on)$('[data-gbar]').style.width='0';}
const MAXCH=5000,MAXP=200;
function tooLong(){const t=texts();if(t.filter(Boolean).length>MAXP){toast('That\'s more than '+MAXP+' paragraphs. Split it into two projects',4200);return true}
  const i=t.findIndex(x=>x.length>MAXCH);if(i>=0){toast('Paragraph '+(i+1)+' is too long ('+t[i].length.toLocaleString('en')+' characters, max 5,000). Split it',4200);return true}return false}
function generate(){if(S.busy)return toast('Harry is still recording…');
  if(S.offline){toast('No internet. Harry needs a connection to make audio');return;}
  if(!S.hasKey){toast('Add your Gemini key first');return view('welcome');}
  if(!texts().some(Boolean)){toast('Write something for Harry to say first');return;}
  if(tooLong())return;
  stopSample();stop();setBusy(true,'Harry is recording…');post({cmd:'generate',paras:texts(),style:mood()});}
function regen(p){if(S.busy)return toast('Harry is still recording…');
  if(S.offline){toast('No internet. Can\'t redo this paragraph right now');return;}
  if(!S.hasKey){toast('Add your Gemini key first');return view('welcome');}
  if(!paraText(p))return toast('This paragraph is empty');
  if(paraText(p).length>MAXCH)return toast('This paragraph is too long (max 5,000 characters). Split it',4200);
  stopSample();stop();setBusy(true,'Redoing paragraph '+(+p.dataset.i+1)+'…');post({cmd:'redo',i:+p.dataset.i,paras:texts(),style:mood()});}

/* ---------- delete a paragraph ---------- */
// bins are off while Harry is recording (Generate or Redo: the whole script is locked then) and while playing
function lockDel(){$$('.para').forEach(p=>{const b=p.querySelector('[data-del]');if(!b)return;const off=S.busy||S.playing;b.disabled=off;
  b.title=off?(S.playing?'Pause to delete':'Wait for Harry to finish'):'Delete paragraph'})}
// numbers 01, 02… and data-i follow the order on screen
function renumber(){$$('.para').forEach((p,i)=>{p.dataset.i=i;p.querySelector('.n').textContent=String(i+1).padStart(2,'0')})}
// the take follows S.ids: harry.py joins the remaining clips again
function noAudio(){S.gen=false;S.t=0;S.durs=[];S.total=0;S.ids=[];if(S.audio){S.audio.pause();S.audio.src='';S.audio=null}
  $('[data-wave]').classList.add('empty');buildWave();$('[data-marks]').innerHTML='';$('[data-tot]').textContent='0:00';$('[data-export]').disabled=true;paint()}
function syncAudio(){post({cmd:'retake',ids:S.ids});if(!S.ids.some(Boolean))noAudio()}
function caretEnd(el){el.focus();const r=document.createRange();r.selectNodeContents(el);r.collapse(false);const s=getSelection();s.removeAllRanges();s.addRange(r)}
function delPara(p,how){if(S.busy||S.playing)return;
  const all=$$('.para'),i=all.indexOf(p),snap={html:p.outerHTML,i,ids:S.ids.slice(),t:S.t};
  let timer;const restore=()=>{if(S.busy)return toast('Wait for Harry to finish');
      if(p.isConnected&&all.length>1){clearTimeout(timer);p.classList.remove('out');return toast('Paragraph '+(snap.i+1)+' kept')}
      const now=$$('.para');if(all.length===1){now[0].outerHTML=snap.html}
      else{const ref=now[snap.i]||$('[data-add]');ref.insertAdjacentHTML('beforebegin',snap.html)}
      S.ids=snap.ids;S.t=snap.t;renumber();syncAudio();lockDel();count();toast('Paragraph '+(snap.i+1)+' is back');};
  if(all.length===1){ // last one left: empty it, never take it away, so there's always somewhere to type
    const tx=p.querySelector('[data-tx]');if(!paraText(p))return toast('Nothing to delete');
    tx.textContent='';p.classList.remove('done');p.querySelector('[data-dur]').textContent='—';noAudio();post({cmd:'retake',ids:[]});count();tx.focus();
    return toastUndo('Paragraph cleared',restore);}
  const go=()=>{if(!p.isConnected)return;p.parentNode.removeChild(p);if(S.ids.length>i){S.ids.splice(i,1);syncAudio()}renumber();lockDel();count();
    if(how==='key')caretEnd(all[i-1].querySelector('[data-tx]'));
    else{const next=$$('.para')[Math.min(i,all.length-2)];next.querySelector('[data-del]').focus()}};
  if(how==='key'){go();return toastUndo('Paragraph deleted',restore)}
  p.classList.add('out');timer=setTimeout(go,160);toastUndo('Paragraph '+(i+1)+' deleted',restore);}

/* ---------- playback (real audio) ---------- */
let raf;
function tick(){if(!S.audio)return;S.t=S.audio.currentTime;paint();raf=requestAnimationFrame(tick)}
function play(){stopSample();if(!S.gen||!S.audio){toast(S.busy?'Harry is still recording…':'Generate first, then press play');return}
  if(S.t>=total()-.05)S.t=0;S.audio.currentTime=S.t;S.audio.playbackRate=S.speed;
  S.audio.play().then(()=>{S.playing=true;$('[data-play]').classList.add('on');$('[data-orb]').classList.add('talk');
    $('[data-ico]').innerHTML='<rect x="6" y="4.5" width="4" height="15" rx="1.2"/><rect x="14" y="4.5" width="4" height="15" rx="1.2"/>';
    cancelAnimationFrame(raf);raf=requestAnimationFrame(tick);lockDel()}).catch(()=>toast('Couldn\'t play the audio'));}
function stop(){S.playing=false;cancelAnimationFrame(raf);lockDel();if(S.audio&&!S.audio.paused)S.audio.pause();$('[data-play]').classList.remove('on');if(!S.busy)$('[data-orb]').classList.remove('talk');
  $('[data-ico]').innerHTML='<path d="M7 4.5v15c0 .8.9 1.3 1.6.9l12-7.5c.6-.4.6-1.4 0-1.8l-12-7.5C7.9 3.2 7 3.7 7 4.5z"/>';paint()}
function seek(t){S.t=Math.max(0,Math.min(total(),t));if(S.audio)S.audio.currentTime=S.t;paint()}
function loadTake(d){const was=S.playing,keepT=d.quiet?S.t:0;stop();
  if(S.audio){S.audio.removeAttribute('src');S.audio.load()}
  const a=new Audio(d.url);a.preload='auto';a.preservesPitch=true;a.playbackRate=S.speed;
  a.addEventListener('ended',()=>{stop();S.t=0;paint()});
  S.audio=a;S.gen=true;S.ids=d.ids||[];S.durs=d.durs;S.total=d.total;S.t=Math.min(keepT,S.total);a.currentTime=S.t;
  $('[data-tot]').textContent=fmt(S.total);$('[data-wave]').classList.remove('empty');buildWave(d.peaks);marks();paint();$('[data-export]').disabled=false;
  if(was)play();}

/* Hear Harry: the reference clip from AI Studio */
let sample,sampleOrb;
function stopSample(){if(sample){sample.pause();sample=null}if(sampleOrb){if(sampleOrb!==$('[data-orb]')||!(S.playing||S.busy))sampleOrb.classList.remove('talk');sampleOrb=null}}
function hear(orb){if(!CFG.sampleUrl)return toast('“Hey, it\'s Harry. Let\'s make something good.”');
  const same=sample&&sampleOrb===orb;stopSample();if(same)return;
  stop();const a=new Audio(CFG.sampleUrl);sample=a;sampleOrb=orb;orb.classList.add('talk');
  a.addEventListener('ended',()=>{if(sample===a)stopSample()});
  a.play().catch(()=>{if(sample===a)stopSample();toast('Couldn\'t play the sample')});}

/* ---------- internet ---------- */
function setOffline(off){S.offline=off;W.classList.toggle('offline',off);$('[data-net-l]').textContent=off?'Offline':'Online';
  $('[data-gen]').disabled=off||S.busy;genNote();}

/* ---------- events from harry.py ---------- */
window.harryEvent=(ev,d)=>{const paras=$$('.para');
  if(ev==='toast')return toast(d.message);
  if(ev==='net'){const was=S.offline;setOffline(!d.online);if(d.announce)toast(d.online?'Online ✓ Gemini is reachable':'Still offline. Check your Wi-Fi');else if(was&&d.online)toast('Back online');return}
  if(ev==='gen-start'){d.todo.forEach(i=>{const p=paras[i];if(p){p.classList.remove('done');setDur(p,'—')}});return}
  if(ev==='para'){const p=paras[d.i];if(!p)return;p.classList.remove('busy');
    if(d.state==='busy')p.classList.add('busy');
    if(d.state==='done'){p.classList.add('done');setDur(p,`<i class="ok"></i>${fmt(d.dur)}`)}
    if(d.state==='error'){p.classList.remove('done');setDur(p,'failed')}
    if(d.progress!=null)$('[data-gbar]').style.width=(d.progress*100)+'%';return}
  if(ev==='take'&&d.quiet){loadTake(d);return}
  if(ev==='take'){loadTake(d);setBusy(false);   // after loadTake, so the button reads "Generate again"
    if(d.failed&&d.failed.length)return;   // the gen-failed message follows
    if(d.redo!=null)toast('Paragraph '+(d.redo+1)+' redone · rest kept');
    else toast('Voiceover ready · '+fmt(d.total)+(d.kept&&d.made?' · '+d.made+' new, '+d.kept+' kept':''));return}
  if(ev==='gen-failed'){setBusy(false);$$('.para.busy').forEach(p=>p.classList.remove('busy'));
    toast(d.what?d.what+(d.partial?' (the rest is ready to play)':'')+'. '+d.message:d.message,5200);
    if(d.kind==='badkey')setTimeout(()=>view('settings'),900);return}
  if(ev==='key-saved'){Object.assign(S,{hasKey:true,keyLast4:d.keyLast4,keyAdded:d.keyAdded});keyStat();genNote();
    if(d.where==='welcome'){const cn=$('[data-connect]');cn.textContent='Connect';cn.disabled=false;
      $('[data-step2]').classList.add('ok');$('[data-step1]').classList.add('ok');toast('Connected ✓ Say hi to Harry');
      setTimeout(()=>{view(null);$('[data-wkey]').value='';$$('.step').forEach(s=>s.classList.remove('ok'))},900)}
    else{const b=$('[data-save-key]');b.disabled=false;b.textContent='Save';$('[data-key-in]').value='';toast('New key saved · Harry is ready')}return}
  if(ev==='key-failed'){if(d.where==='welcome'){const cn=$('[data-connect]');cn.textContent='Connect';cn.disabled=false;
      if(d.kind==='badkey'){$('[data-werr]').classList.add('show');return}
      if(d.kind==='offline')return toast('No internet. Connect to Wi-Fi first');
      return toast(d.message,4200)}
    const b=$('[data-save-key]');b.disabled=false;b.textContent='Save';
    return toast(d.kind==='badkey'?'That key didn\'t work. Check it was copied fully':d.message,4200)}
  if(ev==='key-tested'){const tk=$('[data-test-key]');tk.classList.remove('busy');tk.disabled=false;
    return toast(d.ok?'Key works ✓ Harry answered in '+d.secs+' s':d.kind==='badkey'?'That key isn\'t working any more. Paste a new one below':d.message,4200)}
  if(ev==='key-removed'){if(!d.ok)return toast(d.message,4200);Object.assign(S,{hasKey:false,keyLast4:'',keyAdded:''});keyStat();genNote();
    toast('Key removed');return setTimeout(()=>view('welcome'),500)}
  if(ev==='paste'){const i=$(d.target==='welcome'?'[data-wkey]':'[data-key-in]');if(!d.text)return toast('The clipboard is empty');i.value=d.text;i.focus();return toast('Pasted from clipboard')}
};

/* ---------- main screen clicks ---------- */
document.addEventListener('click',e=>{const t=e.target;
  if(t.closest('[data-gen]'))return generate();
  if(t.closest('[data-play]'))return S.playing?stop():play();
  const rg=t.closest('[data-regen]');if(rg)return regen(rg.closest('.para'));
  const dl=t.closest('[data-del]');if(dl)return delPara(dl.closest('.para'),'click');
  if(t.closest('[data-undo]'))return runUndo();
  const pp=t.closest('[data-pp]');if(pp){if(!S.gen)return toast('Generate first, then press play');const i=+pp.closest('.para').dataset.i;
    if(!(S.durs[i]>0))return toast('This paragraph has no audio yet. Press Generate');seek(S.durs.slice(0,i).reduce((a,b)=>a+b,0)+.01);if(!S.playing)play();return}
  const wv=t.closest('[data-wave]');if(wv&&S.gen){const r=wv.getBoundingClientRect();seek((e.clientX-r.left)/r.width*total());return}
  const ch=t.closest('[data-chip]');if(ch){$$('[data-chip]').forEach(c=>c.classList.toggle('on',c===ch));$('[data-mood]').value=ch.dataset.chip;toast('Mood: '+ch.textContent+' · applies on next Generate');return}
  const f=t.closest('[data-fmt]');if(f){S.fmt=f.dataset.fmt;$$('[data-fmt]').forEach(b=>b.classList.toggle('on',b===f));$('[data-exp-l]').textContent='Export '+S.fmt;return}
  if(t.closest('[data-export]'))return toast('Export comes in the next update');
  if(t.closest('[data-sample]'))return hear($('[data-orb]'));
  if(t.closest('[data-speed]')){S.speed=S.speed===1?1.25:S.speed===1.25?1.5:S.speed===1.5?.75:1;if(S.audio)S.audio.playbackRate=S.speed;
    t.closest('[data-speed]').textContent={1:'1.0',1.25:'1.25',1.5:'1.5',.75:'0.75'}[S.speed]+'×';return}
  if(t.closest('[data-net]'))return post({cmd:'check-net',announce:true});
  if(t.closest('[data-theme-t]')){const l=document.documentElement.dataset.theme==='dark';setTheme(l?'light':'dark');return}
  if(t.closest('[data-add]')){const n=$$('.para').length;t.closest('[data-add]').insertAdjacentHTML('beforebegin',paraHTML(n,''));const tx=$$('[data-tx]').pop();tx.focus();lockDel();count();return}
  if(t.closest('[data-new]'))return toast('Projects come in the next update');
  const ts=t.closest('[data-toast]');if(ts)return toast(ts.dataset.toast);
});
document.addEventListener('input',e=>{if(e.target.closest('[data-tx]')){const p=e.target.closest('.para');if(p.classList.contains('done')){p.classList.remove('done');setDur(p,'edited');}count();}
  if(e.target.matches('[data-mood]'))$$('[data-chip]').forEach(c=>c.classList.toggle('on',c.dataset.chip===e.target.value));});
/* paste plain text only into the script */
document.addEventListener('paste',e=>{const tx=e.target.closest&&e.target.closest('[data-tx]');if(!tx)return;e.preventDefault();
  document.execCommand('insertText',false,(e.clipboardData.getData('text/plain')||'').replace(/\r/g,''));});
document.addEventListener('keydown',e=>{const tx=e.target.closest&&e.target.closest('[data-tx]');
  if(tx&&e.key==='Backspace'&&!e.ctrlKey&&!e.altKey&&!tx.innerText.replace(/\n/g,'').trim()){const p=tx.closest('.para');if($$('.para').indexOf(p)>0&&!S.busy&&!S.playing){e.preventDefault();delPara(p,'key')}}
  // Ctrl+Z outside the text box undoes the last delete (inside the text box it stays normal text undo)
  if(e.ctrlKey&&e.key.toLowerCase()==='z'&&undoFn&&!e.target.closest('[contenteditable],textarea,input')){e.preventDefault();runUndo()}
  if(e.ctrlKey&&e.key==='Enter'){e.preventDefault();if(!W.classList.contains('v-settings')&&!W.classList.contains('v-welcome'))generate()}
  if(e.code==='Space'&&!e.target.closest('[contenteditable],textarea,input,button')&&!W.classList.contains('v-settings')&&!W.classList.contains('v-welcome')){e.preventDefault();S.playing?stop():play()}});
render();buildWave();paint();lockDel();

/* ===== views: settings + first launch ===== */
function view(v){W.classList.remove('v-settings','v-welcome');if(v)W.classList.add('v-'+v);history.replaceState(null,'',v?'#'+v:'#');
  stopSample();if(v)stop();
  $('[data-wintitle]').textContent=v==='settings'?'Settings — Harry':v==='welcome'?'Harry — AI Voiceover Studio':($('.head input').value||'Untitled')+' — Harry';}
function setTheme(t){const real=t==='system'?(matchMedia('(prefers-color-scheme: light)').matches?'light':'dark'):t;document.documentElement.dataset.theme=real;$('[data-theme-l]').textContent=real==='light'?'Light mode':'Dark mode';
  $$('[data-th]').forEach(b=>b.classList.toggle('on',b.dataset.th===t));}
function keyStat(){const k=$('.keystat');if(!k)return;const b=k.querySelector(':scope>div:not(.r)>b'),s=k.querySelector(':scope>div:not(.r)>span');
  const d=S.keyAdded?new Date(S.keyAdded+'T12:00:00').toLocaleDateString('en-GB',{day:'numeric',month:'short'}):'';
  if(S.hasKey){b.textContent='Connected';s.innerHTML='Key ending ••••&nbsp;'+esc(S.keyLast4)+(d?' · added '+esc(d):'')}
  else{b.textContent='No key';s.textContent=CFG.keyringOk===false?'The system keyring isn\'t available':'Paste a key below to connect Harry'}
  $('[data-test-key]').disabled=!S.hasKey;$('[data-remove-key]').disabled=!S.hasKey;}
document.addEventListener('click',e=>{const t=e.target;
  if(t.closest('[data-open-settings]'))return view('settings');
  if(t.closest('[data-close-settings]'))return view(S.hasKey?null:'welcome');
  const th=t.closest('[data-th]');if(th)return setTheme(th.dataset.th);
  const sg=t.closest('[data-segs] button');if(sg){sg.parentNode.querySelectorAll('button').forEach(b=>b.classList.toggle('on',b===sg));return toast('New exports default to '+sg.textContent);}
  const ey=t.closest('[data-eye]');if(ey){e.preventDefault();const i=ey.parentNode.querySelector('input');i.type=i.type==='password'?'text':'password';return;}
  const ps=t.closest('[data-paste]');if(ps)return post({cmd:'paste',target:'settings'});
  if(S.busy&&t.closest('[data-save-key],[data-test-key],[data-remove-key],[data-connect]'))return toast('Wait until Harry finishes recording');
  const sk=t.closest('[data-save-key]');if(sk){const v=$('[data-key-in]').value.trim();if(!v)return toast('Paste a key first');
    if(S.offline)return toast('No internet. Can\'t check the key right now');sk.disabled=true;sk.textContent='Checking…';post({cmd:'connect',key:v,where:'settings'});return;}
  const tk=t.closest('[data-test-key]');if(tk){if(S.offline)return toast('No internet. Can\'t test the key right now');tk.classList.add('busy');tk.disabled=true;post({cmd:'test-key'});return;}
  if(t.closest('[data-remove-key]'))return post({cmd:'remove-key'});
  if(t.closest('[data-reset-mood]')){$('[data-def-mood]').value='Say this casually and relaxed, like talking to a friend.';return toast('Default mood reset to casual');}
  if(t.closest('[data-check]'))return post({cmd:'check-net',announce:true});
  if(t.closest('[data-hear-big]'))return hear($('[data-bigorb]'));
  const cn=t.closest('[data-connect]');if(cn){const err=$('[data-werr]');err.classList.remove('show');
    if(S.offline)return toast('No internet. Connect to Wi-Fi first');
    const v=$('[data-wkey]').value.trim();if(!v)return toast('Paste your key first');
    cn.textContent='Checking…';cn.disabled=true;post({cmd:'connect',key:v,where:'welcome'});return;}
},true);
document.addEventListener('keydown',e=>{if(e.key==='Enter'&&e.target.matches('[data-wkey]')){e.preventDefault();$('[data-connect]').click()}
  if(e.key==='Enter'&&e.target.matches('[data-key-in]')){e.preventDefault();$('[data-save-key]').click()}});
document.addEventListener('input',e=>{if(e.target.matches('[data-wkey]'))$('[data-werr]').classList.remove('show')});
// keep connection text in sync with the online/offline state
new MutationObserver(()=>{const off=W.classList.contains('offline');$('[data-conn-p]').textContent=off?'Offline':'Online';$('[data-conn-l]').textContent=off?'No internet. Harry can\'t make new audio until you reconnect.':'Gemini is reachable. Harry is ready.'}).observe(W,{attributes:true,attributeFilter:['class']});
keyStat();genNote();
if(location.hash==='#settings')view('settings');
else if(location.hash==='#welcome'||!S.hasKey)view('welcome');
post({cmd:'check-net'});
