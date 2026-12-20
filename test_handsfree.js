// Run with node test_handsfree.js. No browser, microphone or packages required.
const fs=require('node:fs'),assert=require('node:assert/strict'),vm=require('node:vm');
const page=fs.readFileSync(__dirname+'/static/demo.html','utf8');
const code=page.slice(page.indexOf('const voiceDesk ='),page.indexOf('})();',page.indexOf('const voiceDesk ='))+5);
const tick=()=>new Promise(r=>setImmediate(r));
function desk(whisper=false){
  const dom={},heard=[],timers=new Map(),events={};
  let clock=0,rec,utter,node,tracks=0,answer='room rates',cuts=0,macAudio;
  const $=id=>dom[id]??={value:'',textContent:'',checked:false,dataset:{},classList:{toggle(){}},
    setAttribute(k,v){this[k]=v},replaceChildren(){},focus(){}};
  $('speechLang').value='en-IN';$('speed').value='1';$('speak').checked=true;$('handsFree').checked=true;
  class Recognition{
    static async available(){return 'available'}
    start(){rec=this;this.onstart?.()}
    abort(){this.closed=true}
    result(text,final=true){
      const row=[{transcript:text}];row.isFinal=final;
      this.onresult?.({results:[row]});if(final)this.onend?.();
    }
  }
  Recognition.prototype.processLocally=false;
  const synth={getVoices:()=>[{name:'Test',localService:true,lang:$('speechLang').value}],
      speak(u){utter=u;u.onstart()},cancel(){cuts++;utter?.onend?.()}};
  class AudioContext{
    sampleRate=16000;async resume(){} close(){}
    createMediaStreamSource(){return {connect(){}}}
    createScriptProcessor(){return node={connect(){},disconnect(){}}}
  }
  const env={$,connected:true,draft:{},service:{},proposal:'',AudioContext,Option:class{},
    document:{hidden:false,addEventListener(k,v){events[k]=v}},
    window:{SpeechRecognition:whisper?null:Recognition,speechSynthesis:synth,SpeechSynthesisUtterance:true,addEventListener(k,v){events[k]=v}},
    SpeechSynthesisUtterance:class{constructor(text){this.text=text}},
    setTimeout(fn,ms){timers.set(++clock,{fn,ms});return clock},clearTimeout(id){timers.delete(id)},
    navigator:{mediaDevices:{async getUserMedia(){tracks++;return {getTracks:()=>[{stop(){tracks--}}]}}}},
    api:async()=>({whisper:true,multilingual:true}),AbortController,
    Audio:class{constructor(){macAudio=this}play(){return Promise.resolve()}pause(){this.paused=true}removeAttribute(){}},
    URL:{createObjectURL:()=>'',revokeObjectURL(){}},
    fetch:async(url,args)=>{
      if(url==='/api/speech')return {ok:true,blob:async()=>({})};
      assert.equal(url,'/api/transcribe');assert.ok(args.body.length>=3200);
      return {ok:true,json:async()=>({text:answer})};
    },
    send(id){heard.push($('message').value);$('message').value='';env.voice.speak('Standard and Deluxe rooms are available',id)}
  };
  vm.runInNewContext(code+';this.voice=voiceDesk;',env);
  return {$,heard,events,env,get rec(){return rec},get cuts(){return cuts},get tracks(){return tracks},
    get mac(){return macAudio},get utter(){return utter},set answer(x){answer=x},
    sample(level,n){for(let i=0;i<n;i++)node.onaudioprocess?.({inputBuffer:{getChannelData:()=>new Float32Array(2048).fill(level)}})},
    timer(ms){const [key,t]=[...timers].find(([,v])=>v.ms===ms);timers.delete(key);t.fn()},
    async start(){ $('call').onclick();await tick() }
  };
}
(async()=>{
  const b=desk();await b.start();b.rec.result('Room rates');
  const late=b.utter.onend;
  b.rec.result('Standard and Deluxe',false);assert.equal(b.cuts,0);
  b.rec.result('Actually',false);assert.equal(b.cuts,1);
  late();b.rec.result('Actually, make it three nights');
  assert.deepEqual(b.heard,['Room rates','Actually, make it three nights']);
  b.rec.result('repeat');assert.equal(b.heard.length,2);
  b.rec.result('Deluxe');assert.equal(b.heard[2],'Deluxe');
  b.rec.result('Goodbye');assert.equal(b.$('call')['aria-pressed'],'false');
  const normal=desk();normal.$('handsFree').checked=false;await normal.start();
  const first=normal.rec;first.result('hi');assert.equal(normal.rec,first);
  normal.utter.onend();normal.timer(280);await tick();
  for(let i=0;i<3;i++){normal.rec.onerror({error:'no-speech'});if(i<2){normal.timer(350);await tick()}}
  assert.equal(normal.$('call')['aria-pressed'],'false');
  const hi=desk();hi.$('speechLang').value='hi-IN';await hi.start();
  hi.rec.result('किराया');hi.rec.result('कॉल बंद करो');assert.deepEqual(hi.heard,['किराया']);
  const mac=desk();mac.$('replyVoice').value='mac:Test';await mac.start();
  mac.rec.result('Room rates');await tick();const player=mac.mac;
  mac.rec.result('Suite');assert.equal(player.paused,true);await tick();mac.events.pagehide();
  assert.ok(mac.rec.closed);
  const w=desk(true);await w.start();
  w.sample(.12,4);w.sample(0,9);await tick();assert.equal(w.tracks,1);
  w.sample(0,30);assert.equal(w.cuts,0);
  w.answer='Actually two guests';w.sample(.15,3);assert.equal(w.cuts,1);
  w.sample(0,9);await tick();assert.deepEqual(w.heard,['room rates','Actually two guests']);
  w.env.document.hidden=true;w.events.visibilitychange();assert.equal(w.tracks,0);
  const review=desk();await review.start();review.env.draft.step='review';
  const original=review.rec;review.rec.result('name correction');assert.equal(review.rec,original);
  review.utter.onend();assert.equal(review.$('call')['aria-pressed'],'false');
  console.log('Voice simulation passed for browser, Mac playback, Whisper, Hindi, silence, review and cleanup.');
})().catch(e=>{console.error(e);process.exitCode=1});
