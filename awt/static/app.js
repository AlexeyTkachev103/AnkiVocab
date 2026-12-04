const $ = (id) => document.getElementById(id);
let currentWord = null;
let currentPreview = null;
let previewRequest = 0;
let ankiWords = null; // Set of lowercase words already in the Anki deck
const fieldIds = {definition:'f-definition', importance:'f-importance', translation:'f-translation', formed_from:'f-formed', sentence:'f-sentence'};

async function jget(url){ const r = await fetch(url); return r.json(); }
async function jpost(url, body){ const r = await fetch(url, {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body||{})}); return r.json(); }

function syncThemeToggle(){
  const btn = $('theme-toggle');
  if(btn) btn.setAttribute('aria-pressed', document.documentElement.classList.contains('dark'));
}

function toggleTheme(){
  const dark = document.documentElement.classList.toggle('dark');
  try{localStorage.setItem('awt-theme',dark?'dark':'light');}catch(e){}
  syncThemeToggle();
}

async function loadAll(){
  loadStatus();
  await loadAnkiWords();
}

async function loadStatus(){
  const s = await jget('/api/status');
  renderAnkiStatus(s.anki);
  $('llm-value').textContent = s.llm.provider + ' · ' + (s.llm.model||'?');
}

function renderAnkiStatus(anki){
  const value = $('anki-value');
  value.textContent = anki.ok
    ? ankiLabel(anki) + ' · ' + (anki.deck_exists ? 'deck ok' : 'deck missing')
    : (anki.backend === 'ankiweb' ? 'AnkiWeb · ' : '') + 'unreachable';
  value.title = anki.ok ? '' : (anki.error || '');
  $('card-anki').classList.toggle('bad', !anki.ok);
}

function ago(iso){
  const t = Date.parse(iso||''); if(isNaN(t)) return 'never';
  const m = Math.round((Date.now()-t)/60000);
  return m<1 ? 'just now' : m<60 ? m+'m ago' : m<1440 ? Math.round(m/60)+'h ago' : Math.round(m/1440)+'d ago';
}

function ankiLabel(a){
  return a.backend==='ankiweb' ? 'AnkiWeb · '+a.user+' · synced '+ago(a.last_sync) : 'AnkiConnect v'+a.version;
}

async function loadAnkiWords(){
  try{
    const d = await jget('/api/anki/words');
    ankiWords = d.ok ? new Set((d.words||[]).map(w=>w.toLowerCase())) : null;
  }catch(e){ ankiWords = null; }
}

function inAnki(word){ return !!(ankiWords && ankiWords.has(String(word).toLowerCase())); }

function manualPreview(e){
  e.preventDefault();
  const w=$('manual-word').value.trim();
  if(!w) return false;
  previewWord(w);
  return false;
}

async function previewWord(word){
  const request = ++previewRequest;
  currentWord = word;
  currentPreview = null;
  $('preview-word').textContent = word;
  $('preview-word').removeAttribute('lang');
  $('preview-languages').hidden = true;
  $('definition-label').textContent = 'Definition';
  $('translation-label').textContent = 'Translation';
  $('preview-panel').classList.remove('hidden');
  $('preview-msg').textContent = 'generating description…';
  $('preview-msg').className = 'msg';
  for(const id of Object.values(fieldIds)) $(id).value = '';
  $('prev-word').textContent = '';
  $('prev-meaning').replaceChildren();
  $('prev-raw').textContent = '';
  $('preview-push').disabled = true;
  $('copy-description').disabled = true;
  try{
    if(ankiWords === null) await loadAnkiWords();
    if(request !== previewRequest) return;
    const d = await jpost('/api/preview', {word});
    if(request !== previewRequest) return;
    if(!d.ok) throw new Error(d.error||'failed');
    fillPreview(word, d);
    const dup = inAnki(word);
    $('preview-msg').textContent = dup ? '⚠ already in Anki — push will be skipped. You can still review/edit.' : 'review / edit, then push.';
    $('preview-msg').className = dup ? 'msg err' : 'msg good';
    $('preview-push').disabled = false;
    $('copy-description').disabled = false;
  }catch(e){
    if(request !== previewRequest) return;
    $('preview-msg').textContent = 'error: '+e.message;
    $('preview-msg').className = 'msg err';
  }
}

function fillPreview(word, data){
  const {source, target} = data.languages;
  currentPreview = {word, source, target, comments: data.importance_comments};
  $('preview-languages').textContent = `${source.name} → ${target.name}`;
  $('preview-languages').hidden = false;
  $('definition-label').textContent = `Definition (${source.name})`;
  $('translation-label').textContent = `Translation (${target.name})`;
  for(const [key, id] of Object.entries(fieldIds)){
    const input = $(id);
    input.value = data.fields[key] ?? '';
    if(key !== 'importance') input.lang = key === 'translation' ? target.code : source.code;
  }
  $('preview-word').lang = source.code;
  $('prev-word').lang = source.code;
  $('prev-word').textContent = word;
  $('prev-meaning').innerHTML = data.meaning_html; // markup built and escaped on the server
  $('prev-raw').textContent = data.meaning_html;
}

function previewFields(){
  const fields = Object.fromEntries(Object.entries(fieldIds).map(([key, id]) => [key, $(id).value]));
  const n = $('f-importance').valueAsNumber;
  fields.importance = Number.isInteger(n) ? Math.max(1, Math.min(10, n)) : 5;
  return fields;
}

function renderMeaning(){
  if(!currentPreview) return;
  const fields = previewFields();
  const meaning = $('prev-meaning');
  for(const node of meaning.querySelectorAll('[data-field]')){
    node.textContent = String(fields[node.dataset.field]).replace(/[\r\n]/g, ' ').trim();
  }
  const comment = meaning.querySelector('[data-importance-comment]');
  if(comment) comment.textContent = ' — ' + currentPreview.comments[fields.importance];
  $('prev-raw').textContent = meaning.innerHTML;
}

async function copyDescription(){
  const text = $('prev-raw').textContent || $('prev-meaning').innerHTML || '';
  if(!text.trim()) return;
  try{
    if(navigator.clipboard && window.isSecureContext){
      await navigator.clipboard.writeText(text);
    } else {
      const ta = document.createElement('textarea');
      ta.value = text;
      ta.setAttribute('readonly', '');
      ta.style.position = 'fixed';
      ta.style.left = '-9999px';
      document.body.appendChild(ta);
      ta.select();
      document.execCommand('copy');
      document.body.removeChild(ta);
    }
    $('preview-msg').textContent = 'description copied to clipboard.';
    $('preview-msg').className='msg good';
  }catch(e){
    $('preview-msg').textContent = 'copy failed: '+e.message;
    $('preview-msg').className='msg err';
  }
}
document.addEventListener('input', e=>{
  if(Object.values(fieldIds).includes(e.target.id)) renderMeaning();
});

function closePreview(){
  $('preview-panel').classList.add('hidden');
  currentWord = null;
  currentPreview = null;
  previewRequest++;
}

async function regeneratePreview(){ if(currentWord) previewWord(currentWord); }

async function pushFromPreview(){
  const preview = currentPreview;
  if(!preview) return;
  $('preview-push').disabled = true;
  $('preview-msg').textContent = 'pushing…';
  $('preview-msg').className='msg';
  try{
    const d = await jpost('/api/push', {
      word: preview.word, fields: previewFields(),
      source_language: preview.source.code, target_language: preview.target.code
    });
    if(d.ok && ankiWords) ankiWords.add(preview.word.toLowerCase());
    if(preview !== currentPreview) return;
    if(d.exists){ $('preview-msg').textContent='already in Anki — not added.'; $('preview-msg').className='msg err'; return; }
    if(!d.ok) throw new Error(d.error||'failed');
    $('preview-msg').textContent = 'added as note '+d.note_id+'.'+(d.warning?' ⚠ '+d.warning:'');
    $('preview-msg').className = d.warning ? 'msg err' : 'msg good';
    loadAll();
  }catch(e){
    if(preview === currentPreview){ $('preview-msg').textContent='error: '+e.message; $('preview-msg').className='msg err'; }
  }finally{
    if(preview === currentPreview) $('preview-push').disabled = false;
  }
}

async function runConnectionTest(kind, label, summarize){
  const button = $('test-' + kind);
  const feedback = $('test-' + kind + '-feedback');
  if(button.getAttribute('aria-disabled') === 'true') return;

  function show(state, text){
    feedback.className = 'msg test-feedback ' + state;
    feedback.textContent = text;
  }

  // Keep the button in the tab order while preventing repeat requests.
  button.setAttribute('aria-disabled', 'true');
  button.setAttribute('aria-busy', 'true');
  show('pending', button.querySelector('.test-button-progress').textContent);
  try{
    const result = await jpost('/api/test/' + kind, {});
    if(!result.ok){
      show('err', result.error ? `${label} test failed: ${result.error}` : `${label} test failed. Try again.`);
      return;
    }
    const [state, message] = summarize(result);
    show(state, message);
  }catch(e){
    show('err', `Could not complete the ${label} test. Try again.`);
  }finally{
    button.removeAttribute('aria-disabled');
    button.removeAttribute('aria-busy');
  }
}

function testAnki(){
  return runConnectionTest('anki', 'Anki', result => {
    renderAnkiStatus(result);
    return result.deck_exists
      ? ['good', 'Anki is connected and the deck was found.']
      : ['err', 'Anki is connected, but the configured deck was not found.'];
  });
}

function testLlm(){
  return runConnectionTest('llm', 'AI', result => result.reply
    ? ['good', `AI responded: ${result.reply}`]
    : ['err', 'The AI provider returned an empty reply.']);
}

document.addEventListener('DOMContentLoaded', ()=>{
  syncThemeToggle();
  if($('manual-word')) loadAll();
});