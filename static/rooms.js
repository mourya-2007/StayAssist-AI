// The same date and room rules drive the two front-desk views.
// Final availability is always checked inside the SQLite transaction.
function availableUnits(snapshot,b){
 const others=snapshot.bookings.filter(x=>x.id!==b.id&&x.status==='confirmed'&&x.kind==='room');
 return snapshot.units.filter(u=>u.item===b.item&&
   (b.start>snapshot.today||(!u.dirty&&!others.some(x=>x.unit===u.number)))&&
   !others.some(x=>(x.unit===u.number||x.planned===u.number)&&x.start<b.end&&b.start<x.end));
}
function roomPicker(snapshot,b){
 const future=b.start>snapshot.today;
 const choices=availableUnits(snapshot,b);
 const options=choices.map(u=>'<option '+(u.number===b.planned?'selected':'')+'>'+u.number+'</option>').join('');
 const clear=b.planned?'<button data-unit-op="clear">Unassign</button>':'';
 return '<div class="roomPicker" data-stay="'+b.id+'">'+
 (options?'<select aria-label="Choose room for booking '+b.id+'"><option value="">Choose room</option>'+options+'</select>'+
 '<button data-unit-op="plan" class="'+(future?'primary':'')+'">'+(b.planned?'Reassign':'Assign room')+'</button>'+
 (future?'':'<button class="primary" data-unit-op="arrive">Check in</button>'):
 '<small>'+(future?'No room free for the full stay. Review other assignments.':'No ready room. Check cleaning, occupied rooms and date conflicts.')+'</small>')+
 clear+(future?'<small>Check-in opens '+b.start+'</small>':'')+'</div>';
}
async function operateRoom(button,snapshot,post,reload,notify){
 const group=button.closest('[data-stay]');
 const b=snapshot.bookings.find(x=>x.id===Number(group.dataset.stay));
 const op=button.dataset.unitOp;
 const unit=op==='clear'?'':group.querySelector('select').value;
 if(op!=='clear'&&!unit)return notify('Choose a room number first.');
 if(op==='arrive'&&b.planned&&b.planned!==unit&& !confirm('Change room '+b.planned+' to '+unit+'?'))return;
 if(!confirm((op==='arrive'?'Check in ':op==='clear'?'Remove the assignment for ':'Assign ')+b.name+(unit?' · Room '+unit:'')+' · '+b.start+' → '+b.end+'?'))return;
 button.disabled=true;
 try{
  await post(op==='arrive'?op:'plan',{unit,id:b.id,revision:b.revision});
  await reload();
  notify(op==='arrive'?'Checked in · Room '+unit:unit?'Room '+unit+' assigned. Check in on arrival.':'Room released.');
 }catch(error){await reload().catch(()=>{});notify(error.message)}
 finally{button.disabled=false}
}
function signalDesk(){
 try{localStorage.setItem('sa-live',Date.now()+'-'+Math.random())}catch{}
}
function watchDesk(update){
 let running=false,again=false;
 async function tick(){
  if(document.hidden)return;
  if(running){again=true;return}
  running=true;
  try{await update()}finally{running=false;if(again){again=false;setTimeout(tick,100)}}
 }
 addEventListener('focus',tick);
 document.addEventListener('visibilitychange',tick);
 addEventListener('storage',e=>{if(e.key==='sa-live')tick()});
 setInterval(tick,3000);
}
