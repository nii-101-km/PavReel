const $ = (selector) => document.querySelector(selector);
let state = {project: null, job: {running: false}};
let activeColumn = 0;
let editedId = null;
let projectAction = 'create';
let columnAction = 'insert';
let pendingImages = {};
let lastDraw = '';
let toastTimer;

function escapeHtml(value) {
  return String(value ?? '').replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
}
function showError(message) {
  const toast = $('#toast'); toast.textContent = message; toast.style.display = 'block';
  clearTimeout(toastTimer); toastTimer = setTimeout(() => { toast.style.display = 'none'; }, 8000);
}
async function api(path, body) {
  const options = body === undefined ? {} : {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)};
  const response = await fetch('/api/' + path, options);
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || 'Request failed');
  return result;
}
async function action(path, body) {
  try { state = await api(path, body); render(); return true; }
  catch (error) { showError(error.message); return false; }
}
function item(id) { return state.project?.variants.find(v => v.id === id); }
function result(v) { return v?.results.find(r => r.id === v.selected_result); }
function url(path) { return '/api/file?path=' + encodeURIComponent(path); }
function clock(seconds) { let n = Math.round(seconds); return String(Math.floor(n / 60)).padStart(2,'0') + ':' + String(n % 60).padStart(2,'0'); }
function activeSettings(v) {
  const r = result(v); return r ? {start:r.start,end:r.end,duration:r.duration} : v;
}
function seam(a, b) {
  const r1=result(a), r2=result(b);
  if (!r1 || !r2 || r1.end_hash !== r2.start_hash) return 'none';
  if (r1.right_source) return r1.right_source.variant_id === b.id && r1.right_source.result_id === r2.id ? 'match' : 'mismatch';
  if (!r2.source) return 'none';
  return r2.source.variant_id === a.id && r2.source.result_id === r1.id ? 'match' : 'mismatch';
}
function overlapSeconds(a,b) {
  const r1=result(a), r=result(b);
  const leftMatch = r1 && r && r1.end_hash === r.start_hash && r.source?.variant_id === a.id && r.source?.result_id === r1.id;
  return leftMatch && r.overlap ? ((r.overlap-1)*8+1)/r.fps : 0;
}
function slot(v, isActive, col) {
  if (!v) return '<div class="slot"><div class="placeholder">No variants</div><div class="placeholder">Add a variant</div></div>';
  const data = activeSettings(v);
  const image = (path, label) => path ? `<img src="${url(path)}" alt="${label}">` : `<div class="placeholder">${label}</div>`;
  return `<div class="slot${isActive?' active':''}" data-preview="${escapeHtml(v.id)}" data-column="${col}" title="Open video">` +
    `<button class="badge" data-edit="${escapeHtml(v.id)}">${escapeHtml(v.name)}</button>` + image(data.start,'First frame') + image(data.end,'Last frame') +
    `${result(v)?'':'<span class="pending">No video</span>'}</div>`;
}
function render() {
  const p = state.project;
  $('#project-name').textContent = p?.name || 'Timeline';
  $('#empty').hidden = !!p; $('#timeline').hidden = !p;
  $('#status').textContent = state.job.error || state.job.message || (p ? 'Project saved' : 'Waiting for a project');
  $('#status-dot').className = 'dot ' + (state.job.error ? 'red' : state.job.running ? 'purple' : 'dim');
  const link=$('#export-link'); link.hidden = !state.job.output; if(state.job.output) link.href=url(state.job.output);
  $('#generate').disabled = !!state.job.running; $('#assemble').disabled = !!state.job.running; $('#loop-decode').disabled = !!state.job.running;
  if (!p) return;
  const signature=JSON.stringify([p.columns,p.variants,state.job.running,window.innerHeight,window.innerWidth]);
  if (signature === lastDraw) return; lastDraw=signature;
  const timeline=$('#timeline'); let elapsed=0;
  const count=Math.max(3,Math.min(11,2*Math.floor(Math.max(100,window.innerHeight-275)/75/2)+1));
  timeline.innerHTML = p.columns.map((id,i) => {
    const v=item(id), current=result(v), prev=i?item(p.columns[i-1]):null;
    const len=current?.duration ?? v?.duration ?? 0; const start=elapsed; elapsed+=Math.max(0,len-overlapSeconds(prev,v));
    const idx=p.variants.findIndex(x=>x.id===id); let cells='';
    for(let offset=-Math.floor(count/2);offset<=Math.floor(count/2);offset++) {
      let choice=p.variants.length ? p.variants[((Math.max(0,idx)+offset)%p.variants.length+p.variants.length)%p.variants.length] : null;
      cells+=slot(choice,offset===0&&!!id,i);
    }
    return `<section class="column" data-column="${i}"><div class="column-heading"><span>${clock(start)} — ${clock(elapsed)}</span><small>${i+1}</small></div><div class="reel" data-wheel="${i}"><button class="reel-arrow" data-shift="-1" data-column="${i}" aria-label="Previous variant">▲</button><div class="reel-list">${cells}</div><button class="reel-arrow" data-shift="1" data-column="${i}" aria-label="Next variant">▼</button></div></section>`;
  }).join('');
  $('#summary').textContent = `${p.columns.length} columns · ${p.variants.length} variants · ${clock(elapsed)}`;
  requestAnimationFrame(drawConnections);
}
function drawConnections() {
  const timeline=$('#timeline'); if (!state.project) return;
  timeline.querySelectorAll('.connection').forEach(x=>x.remove());
  const box=timeline.getBoundingClientRect(), columns=[...timeline.querySelectorAll('.column')];
  for(let i=0;i<columns.length-1;i++) {
    const status=seam(item(state.project.columns[i]),item(state.project.columns[i+1]));
    if(status==='none') continue;
    const a=columns[i].querySelector('.slot.active'), b=columns[i+1].querySelector('.slot.active'); if(!a||!b)continue;
    const x=a.getBoundingClientRect(), y=b.getBoundingClientRect();
    for(const top of [x.top,x.bottom-2]) { let line=document.createElement('span');line.className='connection '+status;line.title=status==='match'?'Images and latent match':'Images match, but the latent differs';Object.assign(line.style,{left:(x.right-box.left+timeline.scrollLeft-2)+'px',top:(top-box.top+timeline.scrollTop)+'px',width:Math.max(0,y.left-x.right+4)+'px'});timeline.append(line); }
  }
}
async function shiftColumn(index, shift) {
  if(!state.project?.variants.length)return;
  activeColumn=index; const all=state.project.variants, current=all.findIndex(v=>v.id===state.project.columns[index]);
  const next=all[((Math.max(0,current)+shift)%all.length+all.length)%all.length];
  await action('column',{action:'choose',index,variant:next.id});
}
$('#timeline').addEventListener('click',async event=>{
  const edit=event.target.closest('[data-edit]'); if(edit){event.stopPropagation();activeColumn=Number(edit.closest('[data-column]').dataset.column);openVariant(edit.dataset.edit);return;}
  const arrow=event.target.closest('[data-shift]'); if(arrow){await shiftColumn(Number(arrow.dataset.column),Number(arrow.dataset.shift));return;}
  const cell=event.target.closest('[data-preview]'); if(cell){activeColumn=Number(cell.dataset.column);preview(item(cell.dataset.preview));}
});
let lastWheel=0;
$('#timeline').addEventListener('wheel',event=>{const reel=event.target.closest('[data-wheel]');if(!reel)return;event.preventDefault();if(Date.now()-lastWheel<180)return;lastWheel=Date.now();shiftColumn(Number(reel.dataset.wheel),event.deltaY>0?1:-1)},{passive:false});
$('#timeline').addEventListener('scroll',drawConnections);
window.addEventListener('resize',()=>{lastDraw='';render();});
function openProject(mode){projectAction=mode;$('#project-title').textContent=mode==='create'?'New project':'Open project';$('#project-submit').textContent=mode==='create'?'Create':'Open';$('#project-path').value=state.path||'';$('#project-dialog').showModal();}
$('#project-new').onclick=$('#empty-new').onclick=()=>openProject('create');
$('#project-open').onclick=$('#empty-open').onclick=()=>openProject('open');
$('#project-form').onsubmit=async e=>{e.preventDefault();if(await action('project/'+projectAction,{path:$('#project-path').value}))$('#project-dialog').close()};
$('#project-save').onclick=()=>{if(state.project){$('#status').textContent='The project is saved automatically';}else showError('Create or open a project first.')};
$('#settings').onclick=()=>{if(!state.project){showError('Create or open a project first.');return}const s=state.project.settings;for(const [id,key] of [['image-folder','folder'],['default-prompt','default_prompt'],['comfy-url','comfy_url'],['comfy-path','comfy_path'],['width','width'],['height','height'],['fps','fps']])$('#'+id).value=s[key];$('#project-filter').value=s.filter||'none';$('#settings-dialog').showModal()};
$('#settings-form').onsubmit=async e=>{e.preventDefault();let values={};for(const [id,key] of [['image-folder','folder'],['default-prompt','default_prompt'],['comfy-url','comfy_url'],['comfy-path','comfy_path'],['width','width'],['height','height'],['fps','fps']])values[key]=$('#'+id).value;values.filter=$('#project-filter').value;if(await action('settings',values))$('#settings-dialog').close()};
async function pickFolder(target){try{let d=await api('pick-folder',{});if(d.path)$(target).value=d.path}catch(e){showError(e.message)}}
$('#folder-browse').onclick=()=>pickFolder('#image-folder');$('#project-browse').onclick=()=>pickFolder('#project-path');
$('#import-folder').onclick=async()=>{if(!$('#image-folder').value){showError('Choose an image folder.');return}await action('import',{path:$('#image-folder').value})};
$('#variant-add').onclick=async()=>{if(!state.project){showError('Create a project first.');return}await action('variant/add',{})};
function openVariant(id){let v=item(id);if(!v)return;editedId=id;pendingImages={};$('#variant-title').textContent=v.name;$('#start-name').textContent=v.start_name||v.start?.split('/').pop()||'Not selected';$('#end-name').textContent=v.end_name||v.end?.split('/').pop()||'Not selected';$('#start-file').value='';$('#end-file').value='';$('#duration').value=v.duration;$('#prompt').value=v.prompt;$('#selected-for-generation').checked=v.selected_for_generation;$('#use-left-latent').checked=v.use_left_latent!==false;$('#use-right-latent').checked=!!v.use_right_latent;$('#latent-elements').value=v.latent_elements??1;$('#skip-image-if-latent').checked=v.skip_image_if_latent!==false;const select=$('#result-select');select.innerHTML='<option value="">No generation selected</option>'+v.results.map((r,i)=>`<option value="${escapeHtml(r.id)}">Generation ${i+1} · ${r.duration} s</option>`).join('');select.value=v.selected_result||'';showResultInfo();$('#variant-dialog').showModal()}
function showResultInfo(){const v=item(editedId),r=v?.results.find(x=>x.id===$('#result-select').value);$('#result-info').textContent=r?`This generation: ${r.start_name||'First frame'} → ${r.end_name||'Last frame'} · ${r.width}×${r.height}, ${r.fps} fps, ${r.duration} s. Prompt: ${r.prompt}`:'The settings below apply to the next generation.'}
$('#result-select').onchange=showResultInfo;
for(const key of ['start','end']) $('#'+key+'-file').onchange=event=>{const file=event.target.files[0];if(file){pendingImages[key]=file;$('#'+key+'-name').textContent=file.name}};
function readFile(file){return new Promise((resolve,reject)=>{let r=new FileReader();r.onload=()=>resolve(r.result.split(',')[1]);r.onerror=()=>reject(new Error('Could not read the image.'));r.readAsDataURL(file)})}
async function saveVariant() {
  for(const [field,file] of Object.entries(pendingImages)) await api('upload',{id:editedId,field,name:file.name,data:await readFile(file)});
  pendingImages={};
  const values={duration:Number($('#duration').value),prompt:$('#prompt').value,selected_for_generation:$('#selected-for-generation').checked,use_left_latent:$('#use-left-latent').checked,use_right_latent:$('#use-right-latent').checked,latent_elements:Number($('#latent-elements').value),skip_image_if_latent:$('#skip-image-if-latent').checked,selected_result:$('#result-select').value||null};
  return action('variant/update',{id:editedId,values});
}
$('#variant-form').onsubmit=async e=>{e.preventDefault();try{if(await saveVariant())$('#variant-dialog').close()}catch(err){showError(err.message)}};
$('#variant-regenerate').onclick=async()=>{try{if(!await saveVariant())return;if(await action('variant/regenerate',{id:editedId,column:activeColumn}))$('#variant-dialog').close()}catch(err){showError(err.message)}};
$('#variant-duplicate').onclick=async()=>{if(await action('variant/add',{source:editedId}))$('#variant-dialog').close()};
$('#variant-delete').onclick=async()=>{if(confirm('Delete this shared variant from all columns? Files will remain in the project folder.'))if(await action('variant/delete',{id:editedId}))$('#variant-dialog').close()};
function columnDialog(mode){if(!state.project){showError('Create a project first.');return}columnAction=mode;$('#column-title').textContent=mode==='insert'?'Insert column':'Delete column';$('#column-label').firstChild.textContent=mode==='insert'?'Insert after column (0 for beginning)':'Column number';$('#column-number').min=mode==='insert'?0:1;$('#column-number').max=state.project.columns.length;$('#column-number').value=mode==='insert'?state.project.columns.length:Math.max(1,activeColumn+1);$('#column-dialog').showModal()}
$('#column-insert').onclick=()=>columnDialog('insert');$('#column-delete').onclick=()=>columnDialog('delete');
$('#column-form').onsubmit=async e=>{e.preventDefault();let n=Number($('#column-number').value);if(await action('column',{action:columnAction,index:columnAction==='insert'?n:n-1}))$('#column-dialog').close()};
$('#generate').onclick=()=>action('generate',{});$('#assemble').onclick=()=>action('assemble',{});$('#loop-decode').onclick=()=>action('loop/decode',{});
function preview(v){if(!v)return;let r=result(v);$('#preview-title').textContent=v.name;let video=$('#preview-video');video.pause();video.hidden=!r;video.removeAttribute('src');$('#preview-frames').hidden=!!r;$('#preview-message').textContent=r?'':'Not generated yet';if(!r){for(const [id,path,label] of [['preview-first',v.start,'First frame'],['preview-last',v.end,'Last frame']]){const frame=$('#'+id);frame.replaceChildren();if(path){const image=document.createElement('img');image.src=url(path);image.alt=label;frame.append(image)}else frame.textContent=label+' not selected'}}if(r){const filters={none:'none',film:'sepia(.26) contrast(1.09) saturate(.86)',mono:'grayscale(1)',warm:'sepia(.24) saturate(1.15)',cool:'saturate(.88) hue-rotate(15deg)',vivid:'saturate(1.5) contrast(1.08)'};video.style.filter=filters[state.project.settings.filter]||'none';video.src=url(r.video);video.load()}$('#preview-dialog').showModal()}
$('#preview-dialog').addEventListener('close',()=>$('#preview-video').pause());
for(const b of document.querySelectorAll('[data-close]')) b.onclick=()=>b.closest('dialog').close();
async function poll(){try{const next=await api('state');state=next;render()}catch(error){$('#status').textContent='Cannot connect to PavReel'}setTimeout(poll,1800)}
poll();
