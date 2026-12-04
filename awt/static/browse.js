// Read-only deck browser. Note HTML comes from the collection, so it is rebuilt
// node by node from an allowlist instead of being assigned via innerHTML.
const PAGE = 50;
const ALLOWED_TAGS = new Set(['DIV','P','BR','B','I','U','STRONG','EM','SPAN','SUB','SUP','UL','OL','LI']);
const DROPPED_TAGS = new Set(['SCRIPT','STYLE','TEMPLATE','IFRAME','OBJECT','EMBED','SVG','MATH']);
const browse = {deck:null, q:'', offset:0, total:0};

function cleanHtml(html){
  const src = new DOMParser().parseFromString('<body>'+(html||''), 'text/html').body;
  const frag = document.createDocumentFragment();
  (function walk(from, to){
    for(const n of from.childNodes){
      if(n.nodeType === Node.TEXT_NODE){ to.appendChild(document.createTextNode(n.textContent)); }
      else if(n.nodeType === Node.ELEMENT_NODE && !DROPPED_TAGS.has(n.tagName)){
        if(ALLOWED_TAGS.has(n.tagName)){
          const el = document.createElement(n.tagName);
          const dir = n.getAttribute('dir'), lang = n.getAttribute('lang');
          if(dir === 'ltr' || dir === 'rtl' || dir === 'auto') el.dir = dir;
          if(lang && /^[a-z]{2,3}(?:-[a-z0-9]{2,8})*$/i.test(lang)) el.lang = lang;
          walk(n, el);
          to.appendChild(el);
        } else walk(n, to); // unknown tag: keep its text, drop the tag
      }
    }
  })(src, frag);
  return frag;
}

function plainText(html){
  const spaced = (html||'').replace(/<(br|\/div|\/p|\/li)\b[^>]*>/gi, ' ');
  const body = new DOMParser().parseFromString('<body>'+spaced, 'text/html').body;
  body.querySelectorAll([...DROPPED_TAGS].join(',')).forEach(n=>n.remove());
  return (body.textContent||'').replace(/\s+/g, ' ').trim();
}

function el(tag, cls, text){
  const e = document.createElement(tag);
  if(cls) e.className = cls;
  if(text != null) e.textContent = text;
  return e;
}

function browseMsg(text, cls){ $('browse-msg').textContent = text||''; $('browse-msg').className = 'msg '+(cls||''); }

async function loadStatusLine(){
  try{
    const s = await jget('/api/status');
    $('browse-status').textContent = s.anki.ok ? ankiLabel(s.anki) : 'Anki unreachable: '+(s.anki.error||'');
  }catch(e){ $('browse-status').textContent = ''; }
}

async function loadDecks(){
  const box = $('deck-list');
  const d = await jget('/api/decks');
  if(!d.ok){ box.textContent = 'error: '+d.error; box.className = 'msg err'; return; }
  box.className = '';
  box.replaceChildren();
  if(!d.decks.length){ box.textContent = 'no decks'; box.className = 'muted'; return; }
  for(const deck of d.decks){
    const parts = deck.name.split('::');
    const b = el('button', 'deck-btn'+(deck.name===browse.deck?' active':''));
    b.style.paddingLeft = (8 + 14*(parts.length-1))+'px';
    b.title = deck.name;
    b.append(el('span', 'deck-name', parts[parts.length-1]), el('span', 'deck-count', String(deck.note_count)));
    b.onclick = ()=>openDeck(deck.name);
    box.appendChild(b);
  }
}

function openDeck(name){
  browse.deck = name; browse.q = ''; browse.offset = 0;
  try{ localStorage.setItem('awt-browse-deck', name); }catch(e){}
  $('note-q').value = ''; $('note-q').disabled = false; $('note-search').disabled = false;
  $('deck-title').textContent = name;
  document.querySelectorAll('.deck-btn').forEach(b=>b.classList.toggle('active', b.title===name));
  loadNotes();
}

function searchNotes(e){
  e.preventDefault();
  if(!browse.deck) return false;
  browse.q = $('note-q').value.trim(); browse.offset = 0;
  loadNotes();
  return false;
}

function pageBy(dir){
  browse.offset = Math.max(0, browse.offset + dir*PAGE);
  loadNotes();
}

async function loadNotes(){
  const list = $('note-list');
  browseMsg('loading…');
  const qs = new URLSearchParams({deck:browse.deck, q:browse.q, offset:browse.offset, limit:PAGE});
  const d = await jget('/api/notes?'+qs);
  if(!d.ok){ browseMsg('error: '+d.error, 'err'); list.replaceChildren(); $('pager').classList.add('hidden'); return; }
  browse.total = d.total;
  browseMsg(d.total ? '' : (browse.q ? 'no notes match.' : 'this deck has no notes.'));
  list.replaceChildren(...d.notes.map(noteRow));
  const last = Math.min(d.offset + d.notes.length, d.total);
  $('page-info').textContent = d.total ? (d.offset+1)+'–'+last+' of '+d.total : '';
  $('page-prev').disabled = d.offset === 0;
  $('page-next').disabled = last >= d.total;
  $('pager').classList.toggle('hidden', d.total <= PAGE);
}

function noteRow(note){
  const [front, ...rest] = note.fields;
  const row = el('div', 'note-row');
  const head = el('button', 'note-head');
  head.append(
    el('span', 'note-front', plainText(front && front[1]) || '(empty)'),
    el('span', 'note-back muted', plainText(rest.length ? rest[0][1] : ''))
  );
  let body = null;
  head.onclick = ()=>{
    if(body){ body.remove(); body = null; row.classList.remove('open'); return; }
    body = noteCard(note);
    row.appendChild(body); row.classList.add('open');
  };
  row.appendChild(head);
  return row;
}

function noteCard(note){
  const [front, ...rest] = note.fields;
  const card = el('div', 'anki-card note-card');
  const word = el('div', 'anki-word'); word.appendChild(cleanHtml(front && front[1]));
  const meaning = el('div', 'anki-meaning');
  for(const [name, value] of rest){
    if(rest.length > 1) meaning.appendChild(el('div', 'card-label', name));
    const v = el('div'); v.appendChild(cleanHtml(value)); meaning.appendChild(v);
  }
  card.append(word, el('hr'), meaning, el('div', 'note-meta muted', note.model+' · note '+note.id));
  return card;
}

async function browseSync(){
  const b = $('browse-sync'); b.disabled = true;
  $('browse-status').textContent = 'syncing…';
  try{
    const d = await jpost('/api/ankiweb/sync', {});
    if(!d.ok) alert('Sync failed:\n'+d.error);
    await loadDecks();
    if(browse.deck) await loadNotes();
  }finally{ b.disabled = false; loadStatusLine(); }
}

document.addEventListener('DOMContentLoaded', async ()=>{
  await loadDecks();
  loadStatusLine();
  let last = null;
  try{ last = localStorage.getItem('awt-browse-deck'); }catch(e){}
  if(last && [...document.querySelectorAll('.deck-btn')].some(b=>b.title===last)) openDeck(last);
});
