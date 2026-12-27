'use strict';
const $ = (id) => document.getElementById(id);
const state = {token:'', offset:0, limit:40, items:[], total:0, group:null, scanId:null, pdf:false, crop:true, zoom:100, dirty:false, generation:0, saving:null, timer:null, busy:false, listVersion:0, openVersion:0, lastStats:null};
const flagNames = {missing_body:'Thiếu phần nghĩa',headword_noise:'Ký tự lạ ở đầu mục',long_headword:'Đầu mục dài bất thường',long_entry_check_for_missing_boundaries:'Có thể gộp nhầm nhiều mục',low_headword_confidence:'Đầu mục OCR chưa chắc',low_text_confidence:'Nghĩa OCR chưa chắc',weak_boundary:'Ranh giới mục chưa rõ',homonym_or_ocr_collision:'Đồng âm / OCR trùng',manual_merge:'Vừa ghép · cần đọc lại',manual_split:'Vừa tách · cần đọc lại'};
const spellNames = {unknown_word:'Từ lạ',double_space:'Dấu cách',space_before_punctuation:'Dấu cách',missing_space_after_punctuation:'Dấu câu',repeated_word:'Lặp từ',repeated_punctuation:'Lặp dấu',stray_symbol:'Ký tự OCR',unmatched_bracket:'Ngoặc',unmatched_quote:'Ngoặc kép'};
const fieldNames = {headword:'đầu mục',body:'phần nghĩa'};
const stateNames = {unreviewed:'Chưa duyệt',reviewed:'Đã duyệt',deferred:'Để sau',excluded:'Đã bỏ'};
let noticeTimer;
function notice(message, error=false) { clearTimeout(noticeTimer); $('notice').textContent=message; $('notice').classList.toggle('error',error); if(!error) noticeTimer=setTimeout(()=>{$('notice').textContent='';},6500); }
async function api(path, data) {
  const response = await fetch(path, data === undefined ? {} : {method:'POST',headers:{'Content-Type':'application/json','X-Review-Token':state.token},body:JSON.stringify(data)});
  const result = await response.json();
  if(!response.ok) throw new Error(result.error || `HTTP ${response.status}`);
  if(result.stats) stats(result.stats);
  return result;
}
function stats(value) { state.lastStats=value;$('stat-queue').textContent=value.queue.toLocaleString('vi'); $('stat-spelling').textContent=(value.spelling||0).toLocaleString('vi'); $('stat-done').textContent=(value.states.reviewed||0).toLocaleString('vi'); $('undo').disabled=state.busy||!value.can_undo; $('redo').disabled=state.busy||!value.can_redo; }
function busy(value) { state.busy=value; for(const node of document.querySelectorAll('.editor-content input,.editor-content textarea,.editor-content button,#approve,#save,#defer,#export')) node.disabled=value || (Boolean(node.closest('.excluded-card')) && /INPUT|TEXTAREA/.test(node.tagName)); if(state.lastStats)stats(state.lastStats); }
function markDirty() { state.dirty=true; state.generation++; $('save-status').textContent='Đang chờ lưu…'; clearTimeout(state.timer); state.timer=setTimeout(()=>saveDraft().catch(error=>notice(error.message,true)),850); }
function forms() { return [...document.querySelectorAll('.entry-card[data-id]')].filter(node=>!node.classList.contains('excluded-card')); }
function edits() { return forms().map(node=>({id:node.dataset.id,revision:Number(node.dataset.revision),headword:node.querySelector('[name=headword]').value,homonym:Number(node.querySelector('[name=homonym]').value),body:node.querySelector('[name=body]').value,eligible:node.querySelector('[name=eligible]').checked,note:node.querySelector('[name=note]').value})); }
function applyRevisions(revisions) { for(const [id,revision] of Object.entries(revisions||{})) { for(const node of forms()) if(node.dataset.id===id) node.dataset.revision=revision; for(const item of state.group?.entries||[]) if(item.record.id===id) item.revision=revision; } }
async function saveDraft() {
  clearTimeout(state.timer);
  if(state.saving) { await state.saving; if(state.dirty) return saveDraft(); return; }
  if(!state.dirty || !forms().length) return;
  const generation=state.generation, snapshot=edits();
  document.body.classList.add('saving'); $('save-status').textContent='Đang lưu…';
  state.saving=(async()=>{const result=await api('/api/save',{edits:snapshot}); applyRevisions(result.revisions); if(state.generation===generation){state.dirty=false;$('save-status').textContent='Đã lưu tự động';} else {state.timer=setTimeout(()=>saveDraft().catch(error=>notice(error.message,true)),850);} })();
  try { await state.saving; } catch(error) { $('save-status').textContent='Chưa lưu được'; throw error; } finally { state.saving=null;document.body.classList.remove('saving'); }
}
async function listing(selectNext=false) {
  const version=++state.listVersion;
  const currentIndex=state.items.findIndex(item=>item.id===state.group?.id);
  const query=new URLSearchParams({q:$('search').value,queue:$('queue').value,offset:state.offset,limit:state.limit,body:$('body-search').checked?'1':'0'});
  const result=await api('/api/list?'+query);
  if(version!==state.listVersion) return;
  state.items=result.items;state.total=result.total;
  if(state.offset>=result.total && state.offset>0){state.offset=Math.max(0,state.offset-state.limit);return listing(selectNext);}
  $('list-count').textContent=`${result.total.toLocaleString('vi')} nhóm`;
  $('list-page').textContent=result.total?`${state.offset+1}–${Math.min(state.offset+state.limit,result.total)}`:'0';
  $('list-prev').disabled=state.offset===0; $('list-next').disabled=state.offset+state.limit>=result.total;
  const container=$('entry-list');container.replaceChildren();
  for(const item of state.items) {
    const button=document.createElement('button');button.className='list-item';button.dataset.id=item.id;
    const title=document.createElement('strong');title.textContent=item.headword;
    const meta=document.createElement('span');meta.className='list-meta';
    const dot=document.createElement('i');dot.className='risk-dot risk-'+item.priority;meta.append(dot);
    const label=document.createElement('span');label.textContent=`tr. ${item.page||'?'}${item.count>1?' · '+item.count+' mục đồng âm':''}`;meta.append(label);
    if(item.spelling_count){const spell=document.createElement('span');spell.className='spell-count';spell.textContent=`· ${item.spelling_count} chính tả`;meta.append(spell);}
    button.append(title,meta);button.addEventListener('click',()=>openGroup(item.id).catch(error=>notice(error.message,true)));container.append(button);
  }
  if(!state.items.length){const p=document.createElement('p');p.className='empty';p.textContent='Không có nhóm phù hợp. Đổi hàng chờ hoặc từ tìm kiếm.';container.append(p);}
  highlightList();
  if(selectNext && state.items.length) {
    const still=state.items.findIndex(item=>item.id===state.group?.id);
    const index=still>=0?Math.min(still+1,state.items.length-1):Math.max(0,Math.min(currentIndex,state.items.length-1));
    await openGroup(state.items[index].id);
  } else if(selectNext && !state.items.length) {
    state.group=null;state.scanId=null;state.dirty=false;$('editor').replaceChildren();
    const done=document.createElement('div');done.className='empty';done.textContent='Hàng chờ này đã trống. Chọn hàng khác để tiếp tục.';$('editor').append(done);
    $('group-title').textContent='Đã xong hàng chờ';$('group-meta').textContent='Các bản sửa được lưu riêng, có thể quay lại bất cứ lúc nào.';updateImage();
  }
}
function highlightList(){for(const node of document.querySelectorAll('.list-item'))node.classList.toggle('active',node.dataset.id===state.group?.id);}
async function openGroup(id) {
  if(state.busy) return;
  await saveDraft();
  const version=++state.openVersion;
  const group=await api('/api/entry?'+new URLSearchParams({id}));
  if(version!==state.openVersion)return;
  state.group=group;state.scanId=null;state.dirty=false;
  history.replaceState(null,'','?'+new URLSearchParams({entry:id}));
  $('group-title').textContent=group.headword;
  $('group-meta').textContent=`${group.entries.length} mục cùng đầu từ · đọc và duyệt chung, không gộp mất nghĩa`;
  $('save-status').textContent='Đã tải · lưu tự động khi sửa';
  const container=$('editor');container.replaceChildren();
  group.entries.forEach((item,index)=>renderEntry(item,index,container));
  const first=group.entries.find(item=>item.state!=='excluded')||group.entries[0];
  if(first) selectScan(first.record.id);
  highlightList();container.scrollTo(0,0);
}
function renderEntry(item,index,container) {
  const record=item.record;
  const card=$('entry-template').content.firstElementChild.cloneNode(true);
  card.dataset.id=record.id;card.dataset.revision=item.revision;
  card.querySelector('.entry-number').textContent=`Mục ${index+1}`;
  card.querySelector('.entry-state').textContent=stateNames[item.state];card.querySelector('.entry-state').classList.add('state-'+item.state);
  card.querySelector('.entry-page').textContent=`trang ${record.page||'?'} · OCR ${record.headword_confidence??'?'}%`;
  card.querySelector('.view-scan').addEventListener('click',()=>selectScan(record.id));
  for(const flag of record.review_flags||[]){const chip=document.createElement('span');chip.className='flag'+(flag==='homonym_or_ocr_collision'?' neutral':(['missing_body','headword_noise','long_headword','long_entry_check_for_missing_boundaries'].includes(flag)?' critical':''));chip.textContent=flagNames[flag]||flag;card.querySelector('.flags').append(chip);}
  card.querySelector('[name=headword]').value=record.headword;
  card.querySelector('[name=homonym]').value=record.homonym||0;
  card.querySelector('[name=body]').value=record.body;
  const reference=/^(?:(?:d|đg|t)\.\s*)?(?:x[.,]|Như\s)/i.test(record.body);
  card.querySelector('[name=eligible]').checked=Boolean(record.eligible || (item.state!=='reviewed'&&!reference));
  card.querySelector('[name=note]').value=record.review_note||'';
  card.querySelector('.original').textContent=item.original.headword+'\n\n'+item.original.body;
  for(const input of card.querySelectorAll('input,textarea')){
    input.addEventListener('input',()=>{markDirty();if(input.name==='headword'||input.name==='body')scheduleSpell(card);});
    input.addEventListener('focus',()=>selectScan(record.id));
  }
  renderSpell(card,item.spell_issues||[]);
  card.querySelector('.merge').disabled=!item.previous;
  card.querySelector('.merge').title=item.previous?`Ghép vào “${item.previous.headword}”; có thể hoàn tác`:'Không có mục trước';
  card.querySelector('.merge').addEventListener('click',()=>mutateEntry('/api/merge',card).catch(error=>notice(error.message,true)));
  card.querySelector('.exclude').addEventListener('click',()=>mutateEntry('/api/state',card,{state:'excluded'}).catch(error=>notice(error.message,true)));
  card.querySelector('.split').addEventListener('click',async()=>{
    const body=card.querySelector('[name=body]');
    const offset=[...body.value.slice(0,body.selectionStart)].length;
    const suggestion=body.value.slice(body.selectionStart,body.selectionEnd).trim();
    const headword=prompt('Đầu mục mới (đặt con trỏ ở đầu mục đó trong phần nghĩa trước khi tách):',suggestion);
    if(headword===null) return;
    try{await mutateEntry('/api/split',card,{offset,headword});}catch(error){notice(error.message,true);}
  });
  if(item.state==='excluded'){
    card.classList.add('excluded-card');
    card.querySelector('.spell-panel').hidden=true;
    for(const input of card.querySelectorAll('input,textarea'))input.disabled=true;
    card.querySelector('.merge').hidden=true;card.querySelector('.split').hidden=true;
    const restore=card.querySelector('.exclude');restore.classList.remove('danger');restore.textContent='Khôi phục mục';restore.replaceWith(restore.cloneNode(true));
    card.querySelector('.exclude').addEventListener('click',()=>mutateEntry('/api/state',card,{state:'unreviewed'}).catch(error=>notice(error.message,true)));
  }
  container.append(card);
}
function scheduleSpell(card) {
  clearTimeout(card._spellTimer);
  card._spellTimer=setTimeout(()=>refreshSpell(card).catch(()=>{}),700);
}
async function refreshSpell(card) {
  if(!card.isConnected||card.classList.contains('excluded-card')) return;
  const headword=card.querySelector('[name=headword]').value;
  const body=card.querySelector('[name=body]').value;
  const result=await api('/api/spell',{headword,body});
  if(!card.isConnected) return;
  renderSpell(card,result.issues||[]);
}
function renderSpell(card,issues) {
  const panel=card.querySelector('.spell-panel');
  if(!panel) return;
  panel.replaceChildren();
  if(!issues.length){panel.hidden=true;return;}
  panel.hidden=false;
  const head=document.createElement('div');head.className='spell-panel-head';
  const title=document.createElement('span');title.textContent=`Chính tả · ${issues.length} gợi ý`;
  const grow=document.createElement('span');grow.className='grow';grow.textContent='Chỉ là gợi ý, không tự sửa từ.';
  head.append(title,grow);
  const again=document.createElement('button');again.className='small';again.textContent='Kiểm tra lại';again.addEventListener('click',()=>refreshSpell(card).catch(error=>notice(error.message,true)));head.append(again);
  if(issues.some(issue=>issue.auto)){
    const fix=document.createElement('button');fix.className='small';fix.textContent='Sửa lỗi cơ học';fix.addEventListener('click',()=>fixMechanical(card).catch(error=>notice(error.message,true)));head.append(fix);
  }
  panel.append(head);
  const list=document.createElement('div');list.className='spell-issues';
  for(const issue of issues){
    const row=document.createElement('div');row.className='spell-issue';
    const main=document.createElement('div');main.className='spell-issue-main';
    const kind=document.createElement('span');kind.className='spell-kind';kind.textContent=spellNames[issue.kind]||issue.kind;main.append(kind,' ');
    const where=document.createElement('span');where.textContent=`${fieldNames[issue.field]||issue.field}: `;main.append(where);
    if(issue.token){const token=document.createElement('span');token.className='spell-token';token.textContent=issue.token;main.append(token,' ');}
    const message=document.createElement('span');message.textContent=issue.message;main.append(message);
    const suggestions=document.createElement('div');suggestions.className='spell-suggestions';
    for(const suggestion of issue.suggestions||[]){
      const button=document.createElement('button');button.type='button';button.textContent=suggestion;
      button.addEventListener('click',()=>applySpellFix(card,issue,suggestion).catch(error=>notice(error.message,true)));
      suggestions.append(button);
    }
    if(issue.replacement!==null&&issue.replacement!==undefined&&(!issue.suggestions||!issue.suggestions.length)){
      const button=document.createElement('button');button.type='button';button.className='spell-fix';button.textContent='Sửa';
      button.addEventListener('click',()=>applySpellFix(card,issue,issue.replacement).catch(error=>notice(error.message,true)));
      suggestions.append(button);
    }
    if(suggestions.children.length)main.append(suggestions);
    row.append(main);list.append(row);
  }
  panel.append(list);
}
async function applySpellFix(card,issue,replacement) {
  const node=card.querySelector(`[name=${issue.field}]`);if(!node)return;
  const current=node.value;const start=Number(issue.start);const end=Number(issue.end);
  if(!Number.isInteger(start)||!Number.isInteger(end)||start<0||end<start||end>current.length){notice('Văn bản đã thay đổi; kiểm tra lại chính tả trước khi sửa.',true);return;}
  const expected=current.slice(start,end);
  if(issue.token&&expected!==issue.token){notice('Vị trí đã thay đổi; kiểm tra lại chính tả trước khi sửa.',true);return;}
  node.value=current.slice(0,start)+replacement+current.slice(end);
  node.dispatchEvent(new Event('input',{bubbles:true}));
  node.focus();
  await refreshSpell(card);
}
async function fixMechanical(card) {
  const result=await api('/api/spell',{headword:card.querySelector('[name=headword]').value,body:card.querySelector('[name=body]').value});
  const byField={};
  for(const issue of result.issues||[]) if(issue.auto&&issue.replacement!==null&&issue.replacement!==undefined) (byField[issue.field]||(byField[issue.field]=[])).push(issue);
  let changed=0;
  for(const [field,issues] of Object.entries(byField)){
    const node=card.querySelector(`[name=${field}]`);if(!node)continue;
    let text=node.value;
    for(const issue of issues.sort((a,b)=>b.start-a.start)){
      const expected=text.slice(issue.start,issue.end);
      if(issue.token!==null&&issue.token!==undefined&&expected!==issue.token)continue;
      text=text.slice(0,issue.start)+issue.replacement+text.slice(issue.end);changed++;
    }
    if(text!==node.value){node.value=text;node.dispatchEvent(new Event('input',{bubbles:true}));}
  }
  if(changed)notice(`Đã sửa ${changed} lỗi dấu cách/dấu câu cơ học.`);else notice('Không còn lỗi cơ học có thể sửa an toàn.');
  await refreshSpell(card);
}
async function mutateEntry(path,card,extra={}) {
  await saveDraft();busy(true);
  try{const result=await api(path,{id:card.dataset.id,revision:Number(card.dataset.revision),...extra});state.dirty=false;await listing();await openGroupAfterBusy(result.id||state.group.id);notice('Đã cập nhật. Có thể dùng Hoàn tác.');}finally{busy(false);}
}
async function openGroupAfterBusy(id){const previous=state.busy;state.busy=false;try{await openGroup(id);}finally{state.busy=previous;}}
function selectScan(id) {
  if(state.scanId===id) return;
  state.scanId=id;
  for(const node of document.querySelectorAll('.entry-card'))node.classList.toggle('scan-selected',node.dataset.id===id);
  const entry=state.group.entries.find(item=>item.record.id===id)?.record;
  if(!entry) return;
  const pages=[...new Set([entry.page,...(entry.lines||[]).map(line=>line.page)].filter(Boolean))];
  $('scan-page').replaceChildren(...pages.map(page=>{const option=document.createElement('option');option.value=page;option.textContent=page;return option;}));
  updateImage();
}
function updateImage() {
  const available=state.pdf&&state.scanId&&$('scan-page').value;
  $('scan').hidden=!available;$('scan-placeholder').hidden=available;
  if(!available){$('scan-placeholder').textContent=state.pdf?'Mục này chưa có vị trí trang.':'Chạy công cụ với --pdf để xem bản scan cạnh phần sửa.';return;}
  $('scan').src='/api/image?'+new URLSearchParams({id:state.scanId,page:$('scan-page').value,crop:state.crop?'1':'0'});
  $('crop-toggle').textContent=state.crop?'Xem toàn trang':'Xem cận mục';
}
async function navigate(delta){await saveDraft();const index=state.items.findIndex(item=>item.id===state.group?.id);if(index+delta>=0&&index+delta<state.items.length)await openGroup(state.items[index+delta].id);else if(delta>0&&state.offset+state.limit<state.total){state.offset+=state.limit;await listing();if(state.items.length)await openGroup(state.items[0].id);}else if(delta<0&&state.offset>0){state.offset-=state.limit;await listing();if(state.items.length)await openGroup(state.items.at(-1).id);}}
async function approve(target='reviewed'){await saveDraft();if(!forms().length)return;busy(true);try{const result=await api('/api/save',{edits:edits(),state:target});applyRevisions(result.revisions);state.dirty=false;state.busy=false;await listing(true);notice(target==='reviewed'?'Đã duyệt cả nhóm.':'Đã chuyển nhóm sang Để sau.');}finally{busy(false);}}
async function filterChanged(){await saveDraft();state.offset=0;localStorage.setItem('review-queue',$('queue').value);await listing();if(state.items.length)await openGroup(state.items[0].id);}
$('save').addEventListener('click',()=>saveDraft().then(()=>notice('Đã lưu.')).catch(error=>notice(error.message,true)));
$('approve').addEventListener('click',()=>approve().catch(error=>notice(error.message,true)));
$('defer').addEventListener('click',()=>approve('deferred').catch(error=>notice(error.message,true)));
$('group-prev').addEventListener('click',()=>navigate(-1).catch(error=>notice(error.message,true)));
$('group-next').addEventListener('click',()=>navigate(1).catch(error=>notice(error.message,true)));
for(const [id,redo]of[['undo',false],['redo',true]])$(id).addEventListener('click',async()=>{try{await saveDraft();const result=await api(redo?'/api/redo':'/api/undo',{});state.dirty=false;await listing();if(result.id)await openGroup(result.id);notice(redo?'Đã làm lại.':'Đã hoàn tác.');}catch(error){notice(error.message,true);}});
$('export').addEventListener('click',async()=>{try{await saveDraft();busy(true);notice('Đang xuất JSONL và tạo SQLite…');const result=await api('/api/export',{});notice(`Đã xuất ${result.entries.toLocaleString('vi')} mục.\nJSONL: ${result.jsonl}\nSQLite: ${result.database}\nChạy “bash tools/build.sh” để cập nhật APK.`);}catch(error){notice(error.message,true);}finally{busy(false);}});
$('list-prev').addEventListener('click',async()=>{try{await saveDraft();state.offset=Math.max(0,state.offset-state.limit);await listing();}catch(error){notice(error.message,true);}});
$('list-next').addEventListener('click',async()=>{try{await saveDraft();state.offset+=state.limit;await listing();}catch(error){notice(error.message,true);}});
$('reload').addEventListener('click',()=>filterChanged().catch(error=>notice(error.message,true)));
$('queue').addEventListener('change',()=>filterChanged().catch(error=>notice(error.message,true)));
$('body-search').addEventListener('change',()=>filterChanged().catch(error=>notice(error.message,true)));
let searchTimer;$('search').addEventListener('input',()=>{clearTimeout(searchTimer);searchTimer=setTimeout(()=>filterChanged().catch(error=>notice(error.message,true)),300);});
$('scan-page').addEventListener('change',updateImage);
$('crop-toggle').addEventListener('click',()=>{state.crop=!state.crop;updateImage();});
for(const [id,step]of[['zoom-out',-25],['zoom-in',25]])$(id).addEventListener('click',()=>{state.zoom=Math.max(75,Math.min(200,state.zoom+step));$('scan').className='zoom-'+state.zoom;$('zoom-label').textContent=state.zoom+'%';});
document.addEventListener('keydown',event=>{const typing=/INPUT|TEXTAREA|SELECT/.test(document.activeElement?.tagName);if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='s'){event.preventDefault();saveDraft().catch(error=>notice(error.message,true));}else if((event.ctrlKey||event.metaKey)&&event.key==='Enter'){event.preventDefault();approve().catch(error=>notice(error.message,true));}else if(event.altKey&&['ArrowDown','ArrowUp'].includes(event.key)){event.preventDefault();navigate(event.key==='ArrowDown'?1:-1).catch(error=>notice(error.message,true));}else if(!typing&&(event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='z'){event.preventDefault();$(event.shiftKey?'redo':'undo').click();}});
async function start(){const session=await api('/api/session');state.token=session.token;state.pdf=session.pdf;stats(session.stats);$('source-label').textContent=session.source+' · lưu sửa riêng trong SQLite';const remote=session.network_access??!['127.0.0.1','localhost'].includes(location.hostname);document.querySelector('.local-dot').textContent=remote?'Máy chủ riêng':'Cục bộ';$('queue').value=localStorage.getItem('review-queue')||'needs';await listing();const requested=new URLSearchParams(location.search).get('entry');if(requested)await openGroup(requested);else if(state.items.length)await openGroup(state.items[0].id);}
start().catch(error=>notice(error.message,true));
