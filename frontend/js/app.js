import {icon, hydrate} from './icons.js';
import {request, upload, startJob} from './api.js';
import {showPreview, clearPreview} from './preview.js';

const $ = s => document.querySelector(s);
const categories = [
  {id:'image', icon:'image', name:'Image Converter', description:'Convert between image formats.'},
  {id:'pdf', icon:'pdf', name:'PDF Converter', description:'Convert PDFs and create PDF files.'},
  {id:'document', icon:'document', name:'Document Converter', description:'Convert Word and text documents.'},
  {id:'presentation', icon:'slides', name:'Presentation Converter', description:'Convert presentations to PDF.'}
];
const editNames = {
  resize_image:'Resize Image', compress_image:'Compress Image', rotate_image:'Rotate Image',
  quality_image:'Change Image Quality', merge:'Merge PDF', split:'Split PDF',
  extract:'Extract PDF Pages', rearrange:'Rearrange PDF Pages', rotate:'Rotate PDF Pages', compress:'Compress PDF',
  lock:'Lock PDF', unlock:'Unlock PDF'
};
const pdfToolHelp = {
  merge:'Combine PDFs in the order shown.',
  split:'Create a PDF for each page range, such as 1-3;4-6.',
  extract:'Choose pages or ranges, such as 1,3-5.',
  rearrange:'Enter every page once in the desired order, such as 3,1,2.',
  rotate:'Rotate selected pages or leave the page field blank to rotate all.',
  compress:'Optimize PDF contents without reducing image quality. Already optimized files may stay the same size.',
  lock:'Protect your PDF document with a password.',
  unlock:'Remove PDF password protection using the correct password.'
};
let groups = {}, allTools = [], imageTools = [], pdfTools = [];
function canonical(ext) { return ext === 'jpeg' ? 'jpg' : ext; }
function groupFor(ext) { return Object.keys(groups).find(key => groups[key].includes(canonical(ext))); }
function outputs(ext) { return allTools.filter(t => t.from === canonical(ext)).map(t => t.to); }
function sectionTools(id) {
  if (id === 'pdf') return allTools.filter(t => t.from === 'pdf' || t.to === 'pdf');
  return allTools.filter(t => groupFor(t.from) === id && (id !== 'image' || t.to !== 'pdf'));
}
const titleCase = s => s.charAt(0).toUpperCase() + s.slice(1);
const toolName = t => t.action === 'convert' ? `${t.from.toUpperCase()} to ${t.to.toUpperCase()}` : editNames[t.action];
const state = {files:[], tool:null, format:null, running:false, uploading:false, consumed:false,
  results:new Map(), resultVersion:0, office:false, limits:{file:10485760,batch:104857600,count:50}};
function node(tag, cls, text) {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text !== undefined) n.textContent = text;
  return n;
}
function button(label, action, cls='secondary-button') {
  const b = node('button',cls,label); b.type = 'button'; b.onclick = action; return b;
}
function bytes(n) {
  return n >= 1048576 ? (n / 1048576).toFixed(2) + ' MB' : n >= 1024 ? (n / 1024).toFixed(1) + ' KB' : n + ' B';
}
let noticeTimer;
function notice(message) {
  const box = $('#notice'); box.textContent = message; box.hidden = false;
  clearTimeout(noticeTimer); noticeTimer = setTimeout(() => { box.hidden = true; }, 8000);
}
function resetResults() {
  state.resultVersion++;
  for (const result of state.results.values()) {
    if (result.url) URL.revokeObjectURL(result.url);
  }
  state.results.clear();
  const panel = $('#job-output');
  panel.replaceChildren(); panel.hidden = true;
  clearPreview();
}
async function loadResult(result) {
  if (result.blob) return result.blob;
  if (!result.loading) {
    result.loading = (async () => {
      // The preview endpoint leaves the server's temporary file intact.
      const response = await fetch('/api/preview/' + result.id);
      if (!response.ok) throw new Error('Download unavailable.');
      const blob = await response.blob();
      if (state.results.get(result.id) !== result) throw new Error('Result was cleared.');
      result.blob = blob;
      result.url = URL.createObjectURL(blob);
      return blob;
    })().finally(() => { result.loading = null; });
  }
  return result.loading;
}
function removeResult(id) {
  const result = state.results.get(id);
  if (!result) return;
  if (result.url) URL.revokeObjectURL(result.url);
  state.results.delete(id);
  renderResults();
}
function renderResults() {
  const panel = $('#job-output');
  clearPreview(); panel.replaceChildren();
  panel.hidden = !state.results.size;
  if (!state.results.size) return;
  const heading = node('div','section-heading');
  const action = state.results.values().next().value.action;
  heading.append(node('h3','',editNames[action] ? editNames[action] + ' completed' : 'Conversion results'), button('Clear results',resetResults));
  panel.append(heading);
  for (const result of state.results.values()) {
    const row = node('div','result-row');
    const detail = node('div','file-info');
    const delta = result.originalSize - result.size;
    detail.append(node('strong','',result.name),
      node('small','',bytes(result.originalSize) + ' → ' + bytes(result.size) + ' · ' +
        bytes(Math.abs(delta)) + ' ' + (delta >= 0 ? 'saved' : 'increase') + ' · ' +
        (result.originalSize ? Math.abs(100*delta/result.originalSize).toFixed(1) : '0.0') +
        '% ' + (delta >= 0 ? 'smaller' : 'larger')));
    row.append(detail, button('Preview',async () => {
      try {
        const blob = await loadResult(result);
        if (state.results.get(result.id) !== result) return;
        await previewFile({...result,file:blob},false,result.source);
      } catch (e) { notice(e.message); }
    }), button('Download',async e => {
      const b = e.currentTarget; b.disabled = true;
      try {
        await loadResult(result);
        if (state.results.get(result.id) !== result) return;
        const a = node('a'); a.href = result.url; a.download = result.name; a.click();
      } catch (err) { notice(err.message); }
      finally { b.disabled = false; }
    },'primary-button'), button('Remove result',() => removeResult(result.id)));
    panel.append(row);
  }
  const preview = node('div','preview-box'); preview.id = 'result-preview'; preview.hidden = true;
  panel.append(preview);
}
function bindDropZone(zone) {
  let depth = 0;
  const hasFiles = e => Array.from(e.dataTransfer?.types || []).includes('Files');
  zone.addEventListener('dragenter', e => {
    if (!hasFiles(e)) return;
    e.preventDefault(); depth++; zone.classList.add('dragging');
  });
  zone.addEventListener('dragover', e => {
    if (!hasFiles(e)) return;
    e.preventDefault(); e.dataTransfer.dropEffect = 'copy';
  });
  zone.addEventListener('dragleave', e => {
    if (!depth) return;
    depth--; if (!depth) zone.classList.remove('dragging');
  });
  zone.addEventListener('drop', e => {
    if (!hasFiles(e)) return;
    e.preventDefault(); depth = 0; zone.classList.remove('dragging');
    addFiles(e.dataTransfer.files);
  });
}
function workspaceDrop(compact = false) {
  const zone = node('div','workspace-drop' + (compact ? ' compact' : ''));
  const glyph = node('span','upload-icon'); glyph.innerHTML = icon('upload');
  const copy = node('div');
  copy.append(node('h3','',compact ? 'Drop more files here' : 'Drag & Drop your files here'),
    node('p','', 'or browse files from your device'));
  const browse = button('', () => $('#file-input').click(), 'primary-button browse-files');
  browse.append(node('span','browse-label','Browse Files'));
  browse.disabled = state.uploading;
  zone.append(glyph,copy,browse); bindDropZone(zone);
  return zone;
}
function setUploading(uploading) {
  state.uploading = uploading;
  document.querySelectorAll('.browse-files, #add-files').forEach(b => { b.disabled = uploading; });
  document.querySelectorAll('.browse-label').forEach(label => { label.textContent = uploading ? 'Uploading…' : 'Browse Files'; });
}
function needsOffice(from, to) {
  return ['document','presentation'].includes(groupFor(from)) && !(from === 'txt' && to === 'pdf');
}
function available(t) { return t.action !== 'convert' || state.office || !needsOffice(t.from,t.to); }
function chooseTool(tool, scroll = true) {
  if (state.running || state.uploading) return notice('Wait for the current operation to finish.');
  state.tool = tool; state.format = tool.to;
  renderWorkspace();
  if (scroll) $('#workspace').scrollIntoView({behavior:'smooth'});
}
function renderCategories() {
  $('#category-grid').replaceChildren();
  categories.forEach(c => {
    const card = button('', () => selectCategory(c), 'category-card');
    card.dataset.category = c.id;
    const tile = node('span', 'tile-icon tone-' + c.id); tile.innerHTML = icon(c.icon);
    card.append(tile, node('h3','',c.name), node('p','',c.description));
    const tools = sectionTools(c.id);
    const input = [...new Set(tools.map(t => t.from.toUpperCase()))].join(', ');
    const output = [...new Set(tools.map(t => t.to.toUpperCase()))].join(', ');
    card.append(node('small','format-summary','Input · ' + input),
      node('small','format-summary','Output · ' + output), node('span','card-action','Open converter →'));
    $('#category-grid').append(card);
  });
}
function selectCategory(c) {
  const tools = sectionTools(c.id);
  const tool = tools.find(available) || tools[0];
  if (tool) chooseTool({...tool, section:c.id});
}
function renderEditing() {
  const grid = $('#editing-grid'); grid.replaceChildren();
  for (const [group, title, glyph, actions] of [
    ['image','Image Editing Tools','image',imageTools], ['pdf','PDF Editing Tools','pdf',pdfTools]
  ]) {
    const card = node('div','edit-card');
    const heading = node('div','edit-card-heading'); const tile = node('span','tile-icon');
    tile.innerHTML = icon(glyph); heading.append(tile,node('h3','',title)); card.append(heading);
    const list = node('div','edit-tools');
    actions.forEach(action => {
      const tool = {action,from:group === 'image' ? 'png' : 'pdf',to:null};
      if (group === 'pdf') {
        const item = button('',() => chooseTool(tool),'edit-tool pdf-edit-tool');
        const mark = node('span','pdf-tool-icon'); mark.innerHTML = icon(action,20);
        const copy = node('span','pdf-tool-copy');
        copy.append(node('strong','',editNames[action]),node('small','',pdfToolHelp[action]));
        item.append(mark,copy); list.append(item);
      } else {
        const item = button('',() => chooseTool(tool),'edit-tool image-edit-tool');
        const mark = node('span','image-tool-icon'); mark.innerHTML = icon(action,24,1.9);
        item.append(mark,node('span','image-tool-name',editNames[action])); list.append(item);
      }
    });
    card.append(list); grid.append(card);
  }
}
function loadCatalog(catalog) {
  groups = catalog.categories;
  allTools = catalog.conversions.map(t => ({...t,action:'convert'}));
  imageTools = catalog.image_actions; pdfTools = catalog.pdf_actions;
  renderCategories(); renderEditing();
  if (!state.files.length && !state.tool) renderWorkspace();
}
function renderSearch() {
  const input = $('#search'), results = $('#search-results');
  const q = input.value.trim().toLowerCase().replace(/\s+/g,' ');
  results.replaceChildren(); results.hidden = !q; input.setAttribute('aria-expanded', String(!!q));
  if (!q) return;
  const matches = allTools.filter(t => toolName(t).toLowerCase().includes(q) ||
    (t.from + ' ' + t.to).includes(q.replace(/\s+to\s+/g,' '))).slice(0,15);
  if (!matches.length) { results.append(node('p','','No matching conversions. Try PDF or PNG.')); return; }
  matches.forEach(t => {
    const b = button(toolName(t) + (available(t) ? '' : ' · LibreOffice required'), () => {
      results.hidden = true; input.value = ''; input.setAttribute('aria-expanded','false'); chooseTool(t);
    }, '');
    b.onkeydown = e => {
      if (e.key === 'ArrowDown') { e.preventDefault(); b.nextElementSibling?.focus(); }
      if (e.key === 'ArrowUp') { e.preventDefault(); (b.previousElementSibling || input).focus(); }
      if (e.key === 'Escape') { results.hidden = true; input.focus(); }
    };
    results.append(b);
  });
}
function commonOutputs() {
  return state.files.length ? state.files[0].outputs.filter(f => state.files.every(x => x.outputs.includes(f))) : [];
}
async function restoreFiles() {
  if (!state.consumed || !state.files.length) return;
  const response = await upload(state.files.map(f => f.file));
  state.files.forEach((f,i) => Object.assign(f,response.files[i])); state.consumed = false;
}
async function addFiles(files) {
  if (state.running || state.uploading) return notice('Wait for the current operation to finish.');
  const incoming = Array.from(files);
  if (!incoming.length) return;
  const exts = incoming.map(f => f.name.split('.').pop().toLowerCase());
  const group = groupFor(exts[0]);
  if (!group || exts.some(e => groupFor(e) !== group)) return notice('Choose supported files from one category.');
  if (state.tool && state.tool.action !== 'convert' && groupFor(state.tool.from) !== group)
    return notice('Choose files for the selected editing tool.');
  if (state.tool && pdfToolHelp[state.tool.action] && state.tool.action !== 'merge' &&
      state.files.length + incoming.length > 1)
    return notice('This PDF tool accepts one file at a time. Remove the current file first.');
  if (state.files.length && state.files[0].category !== group) return notice('Clear the current files before adding a different category.');
  if (incoming.some(f => f.size > state.limits.file)) return notice('A file exceeds the per-file size limit.');
  if (state.files.length + incoming.length > state.limits.count ||
      state.files.reduce((n,f) => n+f.size,0) + incoming.reduce((n,f) => n+f.size,0) > state.limits.batch)
    return notice('The batch exceeds the file count or size limit.');
  if (!state.tool || state.tool.action === 'convert') {
    const batch = [...state.files.map(f => f.ext), ...exts];
    if (!outputs(batch[0]).some(format => batch.every(ext => outputs(ext).includes(format))))
      return notice('These files have no common output format. Choose compatible files.');
  }
  setUploading(true);
  try {
    if (state.consumed) await restoreFiles();
    const response = await upload(incoming);
    response.files.forEach((record,i) => state.files.push({...record, file:incoming[i]}));
    state.consumed = false;
    if (!state.tool && state.files.length === 1 && group === 'pdf' && state.files[0].details?.encrypted) {
      state.tool = {action:'unlock',from:'pdf',to:null}; state.format = null;
    } else if (!state.tool || groupFor(state.tool.from) !== group || (state.tool.action === 'convert' && !commonOutputs().includes(state.format))) {
      state.tool = null; state.format = commonOutputs()[0] || null;
    }
    renderWorkspace(); $('#workspace').scrollIntoView({behavior:'smooth'});
  } catch (e) { notice(e.message); }
  finally {
    setUploading(false);
    $('#file-input').value = '';
  }
}
async function clearFiles(preserveTool = false) {
  if (state.running || state.uploading) return;
  const uploads = state.consumed ? [] : state.files.slice();
  state.files = []; state.consumed = false;
  if (!preserveTool) { state.tool = null; state.format = null; }
  clearPreview(); renderWorkspace();
  await Promise.all(uploads.map(f => request('/files/' + f.id,{method:'DELETE'}).catch(() => {})));
}
async function removeFile(index) {
  if (state.running || state.uploading) return;
  const f = state.files[index];
  const removeUpload = !state.consumed;
  state.files.splice(index,1);
  const choices = commonOutputs();
  if (!choices.includes(state.format)) state.format = choices[0] || null;
  if (state.tool?.action === 'convert' && !state.files.some(file => file.ext === state.tool.from)) state.tool = null;
  clearPreview(); renderWorkspace();
  if (removeUpload) await request('/files/' + f.id,{method:'DELETE'}).catch(() => {});
}
async function previewFile(record, original, source) {
  const box = $(original ? '#preview' : '#result-preview'); if (!box) return;
  const other = $(original ? '#result-preview' : '#preview');
  if (other) { other.hidden = true; other.replaceChildren(); }
  box.hidden = false;
  await showPreview(box, {file: record.file || null,
    id:record.id, ext:record.ext || record.name.split('.').pop().toLowerCase(), label:original ? 'Original preview' : 'Converted preview'});
  if (source && groupFor(source.ext) === 'image' && groupFor(record.ext) === 'image') {
    const comparison = node('div','comparison');
    const after = node('div'); after.append(...box.childNodes);
    const before = node('div'); before.append(node('strong','','Original'));
    const image = node('img'); image.alt = 'Original image';
    const url = URL.createObjectURL(source.file);
    image.onload = image.onerror = () => URL.revokeObjectURL(url);
    image.src = url; before.append(image); comparison.append(before,after); box.append(comparison);
  }
  box.scrollIntoView({behavior:'smooth',block:'nearest'});
}
function field(label, control) { const l = node('label','field-label',label); l.append(control); return l; }
const conversionGroups = [
  ['Image to PDF',['png:pdf','jpg:pdf']],
  ['PDF to Image',['pdf:jpg','pdf:png']],
  ['Image Conversion',['png:jpg','jpg:png','png:webp','webp:png','jpg:webp','webp:jpg']],
  ['Document Conversion',['docx:pdf','doc:pdf','txt:pdf','doc:docx']],
  ['Presentation Conversion',['pptx:pdf','ppt:pdf']]
];
let activeConversionPicker = null, pickerId = 0;
function closeConversionPicker() {
  activeConversionPicker?.close();
}
function conversionPicker(selected, onSelect) {
  const id = 'conversion-picker-' + (++pickerId);
  const root = node('div','conversion-picker');
  const label = node('span','picker-label','Conversion'); label.id = id + '-label';
  const trigger = node('button','picker-trigger'); trigger.type = 'button';
  trigger.setAttribute('role','combobox');
  trigger.setAttribute('aria-haspopup','listbox');
  trigger.setAttribute('aria-expanded','false');
  trigger.setAttribute('aria-controls',id + '-list');
  trigger.setAttribute('aria-labelledby',id + '-label ' + id + '-value');
  const value = node('span','picker-value'); value.id = id + '-value';
  const chevron = node('span','picker-chevron','⌄'); chevron.setAttribute('aria-hidden','true');
  trigger.append(value,chevron);
  const panel = node('div','picker-panel'); panel.id = id + '-list';
  panel.setAttribute('role','listbox'); panel.setAttribute('aria-labelledby',label.id);
  panel.setAttribute('aria-hidden','true');
  const options = [];
  const key = t => t.from + ':' + t.to;
  const glyph = t => ({image:'image',pdf:'pdf',document:'document',presentation:'slides'})[groupFor(t.from)] || 'document';
  const fileMark = tool => {
    const mark = node('span','picker-icon');
    mark.setAttribute('aria-hidden','true');
    mark.innerHTML = icon(glyph(tool),14);
    mark.append(node('small','',tool.from.toUpperCase()));
    return mark;
  };
  const setValue = tool => {
    value.replaceChildren();
    if (tool) {
      value.append(fileMark(tool),node('span','',toolName(tool)));
    } else value.append(node('span','picker-placeholder','Choose a conversion'));
  };
  setValue(selected);
  const appendGroup = (heading, tools) => {
    if (!tools.length) return;
    const group = node('div','picker-group');
    group.setAttribute('role','group');
    const title = node('div','picker-heading',heading); title.id = id + '-group-' + options.length;
    group.setAttribute('aria-labelledby',title.id); group.append(title);
    tools.forEach(tool => {
      const option = node('div','picker-option'); option.id = id + '-option-' + options.length;
      option.setAttribute('role','option');
      const isSelected = !!selected && key(tool) === key(selected);
      option.setAttribute('aria-selected',String(isSelected));
      const mark = fileMark(tool);
      const text = node('span','picker-option-text',toolName(tool));
      if (!available(tool)) text.append(node('small','','LibreOffice required'));
      const check = node('span','picker-check'); check.innerHTML = icon('check',16);
      check.setAttribute('aria-hidden','true'); option.append(mark,text,check);
      const index = options.length; options.push({element:option,tool});
      option.addEventListener('pointermove',() => { if (opened) activate(index,false); });
      option.addEventListener('pointerdown',e => e.preventDefault());
      option.addEventListener('click',() => selectOption(index));
      group.append(option);
    });
    panel.append(group);
  };
  let opened = false, active = -1;
  const selectedIndex = () => options.findIndex(o => selected && key(o.tool) === key(selected));
  function activate(index, scroll = true) {
    if (!options.length) return;
    active = Math.max(0,Math.min(index,options.length - 1));
    options.forEach((o,i) => o.element.classList.toggle('active',i === active));
    const el = options[active].element;
    trigger.setAttribute('aria-activedescendant',el.id);
    if (scroll) {
      const box = panel.getBoundingClientRect(), item = el.getBoundingClientRect();
      if (item.top < box.top) panel.scrollTop -= box.top - item.top;
      else if (item.bottom > box.bottom) panel.scrollTop += item.bottom - box.bottom;
    }
  }
  function close() {
    opened = false; root.classList.remove('open');
    trigger.setAttribute('aria-expanded','false'); panel.setAttribute('aria-hidden','true');
    trigger.removeAttribute('aria-activedescendant');
    if (activeConversionPicker?.root === root) activeConversionPicker = null;
  }
  function open() {
    closeConversionPicker();
    opened = true;
    const rect = trigger.getBoundingClientRect();
    const below = window.innerHeight - rect.bottom, above = rect.top;
    root.classList.toggle('opens-up',below < 240 && above > below);
    const room = root.classList.contains('opens-up') ? above : below;
    panel.style.maxHeight = Math.max(100,Math.min(360,room - 16)) + 'px';
    root.classList.add('open'); trigger.setAttribute('aria-expanded','true');
    panel.setAttribute('aria-hidden','false'); activeConversionPicker = {root,close};
    activate(selectedIndex() < 0 ? 0 : selectedIndex());
  }
  function selectOption(index) {
    if (!options[index]) return;
    if (state.running || state.uploading) {
      close(); notice('Wait for the current operation to finish.'); return;
    }
    const tool = options[index].tool;
    selected = tool; setValue(tool);
    options.forEach(o => o.element.setAttribute('aria-selected',String(key(o.tool) === key(tool))));
    close(); trigger.focus(); onSelect(tool);
  }
  const used = new Set();
  for (const [heading, keys] of conversionGroups) {
    const tools = keys.map(k => allTools.find(t => key(t) === k)).filter(Boolean);
    tools.forEach(t => used.add(key(t))); appendGroup(heading,tools);
  }
  appendGroup('Other conversions',allTools.filter(t => !used.has(key(t))));
  trigger.addEventListener('click',() => opened ? close() : open());
  trigger.addEventListener('keydown',e => {
    if (e.key === 'Tab') { if (opened) close(); return; }
    if (e.key === 'Escape') { if (opened) { e.preventDefault(); close(); } return; }
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      if (!opened) open();
      else activate(active + (e.key === 'ArrowDown' ? 1 : -1));
    } else if (e.key === 'Home' || e.key === 'End') {
      if (!opened) return;
      e.preventDefault(); activate(e.key === 'Home' ? 0 : options.length - 1);
    } else if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault(); opened ? selectOption(active) : open();
    }
  });
  root.append(trigger,panel);
  const field = node('div','field-label picker-field'); field.append(label,root); return field;
}
document.addEventListener('pointerdown',e => {
  if (activeConversionPicker && !activeConversionPicker.root.contains(e.target)) closeConversionPicker();
});
function select(name, values, selected) {
  const s = node('select'); s.name = name;
  values.forEach(([value,label]) => s.add(new Option(label,value))); s.value = selected; return s;
}
function input(name, type, value, placeholder='') {
  const i = node('input'); i.name = name; i.type = type; i.value = value; i.placeholder = placeholder; return i;
}
function check(name,label,checked) {
  const l = node('label','check'); const i = input(name,'checkbox',''); i.checked = checked; l.append(i,document.createTextNode(label)); return l;
}
let passwordFieldId = 0;
function passwordField(labelText, name, autocomplete, placeholder, maxLength = null) {
  const id = 'pw-field-' + (++passwordFieldId);
  const outer = node('div','field-label');
  const lbl = node('label','',labelText);
  lbl.htmlFor = id;
  const wrap = node('div','password-field');
  const fieldInput = input(name,'password','',placeholder);
  fieldInput.id = id;
  fieldInput.autocomplete = autocomplete;
  fieldInput.required = true;
  fieldInput.dataset.passwordInput = 'true';
  if (maxLength) fieldInput.maxLength = maxLength;
  const toggle = node('button','password-toggle');
  toggle.type = 'button';
  toggle.setAttribute('aria-label','Show password');
  toggle.setAttribute('aria-pressed','false');
  toggle.innerHTML = icon('eye',18);
  toggle.onclick = () => {
    const show = fieldInput.type === 'password';
    fieldInput.type = show ? 'text' : 'password';
    toggle.setAttribute('aria-label',show ? 'Hide password' : 'Show password');
    toggle.setAttribute('aria-pressed',String(show));
    toggle.innerHTML = icon(show ? 'eyeOff' : 'eye',18);
  };
  wrap.append(fieldInput,toggle);
  outer.append(lbl,wrap);
  return {field: outer, input: fieldInput};
}
function renderWorkspace() {
  closeConversionPicker();
  const fileInput = $('#file-input');
  const pdfAction = state.tool && pdfToolHelp[state.tool.action] ? state.tool.action : null;
  fileInput.accept = pdfAction ? '.pdf,application/pdf' : '';
  fileInput.multiple = !pdfAction || pdfAction === 'merge';
  const oldPreview = $('#preview');
  if (oldPreview && !oldPreview.hidden) clearPreview();
  const body = $('#workspace-body'); body.replaceChildren();
  if (!state.files.length) {
    const empty = node('div','empty-state'); const tile = node('span','empty-icon'); tile.innerHTML = icon('layers');
    if (state.tool) empty.append(tile,node('h3','',toolName(state.tool)),
      node('p','', pdfToolHelp[state.tool.action] || 'Choose files for this tool to continue.'));
    if (!state.tool || state.tool.action === 'convert') {
      empty.append(conversionPicker(state.tool,tool => {
        chooseTool(tool,false);
        $('#workspace-body .picker-trigger')?.focus({preventScroll:true});
      }));
    }
    if (state.tool && !available(state.tool)) empty.append(node('p','muted','LibreOffice is required for this conversion.'));
    empty.append(workspaceDrop());
    body.append(empty); return;
  }
  if (state.tool && (state.files.some(f => f.category !== groupFor(state.tool.from)) ||
      (state.tool.action === 'convert' && (!state.files.some(f => f.ext === state.tool.from) ||
        state.files.some(f => !outputs(f.ext).includes(state.tool.to)))))) {
    const prompt = node('div','empty-state');
    prompt.append(node('h3','',toolName(state.tool)),
      node('p','','Clear the selected files to use this tool.'),
      button('Clear selected files',() => clearFiles(true)));
    if (state.tool.action === 'convert') {
      prompt.append(conversionPicker(state.tool,tool => {
        chooseTool(tool,false);
        $('#workspace-body .picker-trigger')?.focus({preventScroll:true});
      }));
    }
    body.append(prompt); return;
  }
  const group = state.files[0].category;
  body.append(workspaceDrop(true));
  const layout = node('div','workspace-layout'); const left = node('div'); const right = node('div','settings');
  const head = node('div','section-heading'); head.append(node('h3','','Selected files (' + state.files.length + ')'), button('Clear files',() => clearFiles()));
  left.append(head);
  state.files.forEach((f,index) => {
    const row = node('div','file-row'); const tile = node('span','mini-icon tone-' + group);
    tile.innerHTML = icon(categories.find(c => c.id === group).icon);
    const info = node('div','file-info');
    const pageTag = f.category === 'pdf' && f.details?.pages ? ' · ' + f.details.pages + ' pages' : '';
    const statusTag = f.category === 'pdf' && f.details?.encrypted ? 'Protected' : 'Ready';
    info.append(node('strong','',f.name), node('small','',f.ext.toUpperCase() + ' · ' + bytes(f.size) + pageTag + ' · ' + statusTag));
    const remove = button('Remove', () => removeFile(index));
    remove.setAttribute('aria-label', 'Remove ' + f.name);
    row.append(tile,info,button('Preview', () => previewFile(f,true)),remove);
    if (group === 'pdf' && state.files.length > 1) {
      row.draggable = true;
      row.ondragstart = e => e.dataTransfer.setData('text/plain',String(index));
      row.ondragover = e => e.preventDefault();
      row.ondrop = e => { e.preventDefault(); const from = Number(e.dataTransfer.getData('text/plain'));
        if (Number.isInteger(from) && from >= 0 && from < state.files.length && !state.running) {
          state.files.splice(index,0,state.files.splice(from,1)[0]); renderWorkspace();
        }
      };
      if (index > 0) row.append(button('↑', () => { if (!state.running) {
        [state.files[index-1],state.files[index]] = [state.files[index],state.files[index-1]]; renderWorkspace();
      }}));
    }
    left.append(row);
  });
  const preview = node('div','preview-box'); preview.id = 'preview'; preview.hidden = true; left.append(preview);
  const form = node('form','settings'); form.id = 'settings-form';
  const action = state.tool?.action || 'convert';
  right.append(node('h3','',action === 'convert' ? 'Conversion settings' : editNames[action]));
  if (pdfToolHelp[action]) right.append(node('p','muted',pdfToolHelp[action]));
  form.append(input('action','hidden',action));
  let blocked = false;
  let validateForm = null;
  const hasEncrypted = state.files.some(f => f.details?.encrypted);
  const appendUnlockSwitch = () => {
    if (state.files.length === 1) {
      form.append(button('Switch to Unlock PDF', () => chooseTool({action:'unlock',from:'pdf',to:null}, false)));
    }
  };
  if (action === 'convert') {
    const choices = commonOutputs();
    if (!choices.includes(state.format)) state.format = choices[0];
    const requiresOffice = fmt => state.files.some(f => needsOffice(f.ext,fmt));
    if (requiresOffice(state.format) && !state.office) {
      const first = choices.find(x => !requiresOffice(x));
      if (first) state.format = first;
    }
    const fmt = input('format','hidden',state.format || '');
    blocked = hasEncrypted || !choices.length || (requiresOffice(state.format) && !state.office);
    const background = field('Image background',input('background','color','#ffffff'));
    background.hidden = !['jpg','pdf'].includes(state.format) || group !== 'image';
    const selected = state.tool?.action === 'convert' && state.tool.to === state.format
      ? state.tool : allTools.find(t => t.from === state.files[0].ext && t.to === state.format);
    form.append(conversionPicker(selected,tool => {
      if (state.running || state.uploading) return;
      const compatible = state.files.some(f => f.ext === tool.from) &&
        state.files.every(f => outputs(f.ext).includes(tool.to));
      state.tool = tool; state.format = tool.to;
      if (!compatible) {
        renderWorkspace();
        $('#workspace-body .picker-trigger')?.focus({preventScroll:true});
        return;
      }
      fmt.value = tool.to; convert.disabled = hasEncrypted || (!state.office && requiresOffice(tool.to));
      background.hidden = !['jpg','pdf'].includes(state.format) || group !== 'image';
    }),fmt);
    form.append(background);
    if (hasEncrypted) {
      form.append(node('p','field-error','Password-protected PDFs must be unlocked first.'));
      appendUnlockSwitch();
    } else if (blocked) {
      form.append(node('p','muted',choices.length ? 'LibreOffice is required for this conversion.' : 'These files have no common output format.'));
    }
  } else if (action === 'resize_image') {
    const pair = node('div','field-pair');
    const w = input('width','number','','Auto'); w.min = 1; w.max = 20000;
    const h = input('height','number','','Auto'); h.min = 1; h.max = 20000;
    pair.append(field('Width (px)',w),field('Height (px)',h)); form.append(pair);
    const percent = input('percent','number','','Optional'); percent.min = 1; percent.max = 500;
    form.append(field('Resize percentage',percent),check('aspect','Maintain aspect ratio',true),
      node('p','muted','Percentage takes precedence when provided.'));
  } else if (action === 'rotate_image' || action === 'rotate') {
    form.append(field('Rotation',select('rotate',[[90,'90°'],[180,'180°'],[270,'270°']],90)));
    if (action === 'rotate') form.append(field('Pages (optional, all by default)',input('pages','text','','1, 3-5')));
  } else if (action === 'quality_image' || action === 'compress_image') {
    const pngOnly = state.files.every(f => f.ext === 'png');
    if (action === 'quality_image' && state.files.some(f => f.ext === 'png')) {
      blocked = true; form.append(node('p','muted','Quality adjustment requires JPG or WEBP files.'));
    } else if (action === 'compress_image' && pngOnly) {
      form.append(node('p','muted','Lossless optimization will be applied. Size savings vary.'));
    } else {
      const quality = input('quality','number',action === 'compress_image' ? 60 : 85); quality.min = 1; quality.max = 100;
      const preset = select('quality_preset',[[30,'Low'],[60,'Medium'],[85,'High'],[100,'Best'],['custom','Custom']],quality.value);
      preset.onchange = () => { if (preset.value !== 'custom') quality.value = preset.value; };
      quality.oninput = () => { preset.value = 'custom'; };
      form.append(field('Quality preset',preset),field('Quality (%)',quality));
      if (action === 'compress_image') form.append(node('p','muted','PNG optimization is lossless. Actual savings vary by file.'));
    }
  } else if (action === 'split') {
    const ranges = input('ranges','text','','1-3; 4-6'); ranges.required = true;
    form.append(field('Ranges, separated by semicolons',ranges));
  } else if (['extract','rearrange'].includes(action)) {
    const pages = input('pages','text','',action === 'extract' ? '1, 3-5' : '3, 1, 2'); pages.required = true;
    form.append(field(action === 'extract' ? 'Pages to extract' : 'New page order',pages));
  }
  else if (action === 'compress') form.append(field('Compression level',select('level',[['low','Low'],['medium','Medium'],['high','High']],'medium')),
    node('p','muted','Compression optimizes PDF content streams. Savings vary by file.'));
  else if (action === 'merge') form.append(node('p','muted','Files merge in the displayed order. Drag rows or use the up arrow to reorder.'));
  else if (action === 'lock') {
    if (hasEncrypted) {
      blocked = true;
      form.append(node('p','field-error','This PDF is already password-protected.'));
      appendUnlockSwitch();
    } else if (state.files.length === 1) {
      const pw = passwordField('Password','password','new-password','Enter a password',40);
      const confirm = passwordField('Confirm password','confirm_password','new-password','Re-enter the password',40);
      const err = node('p','field-error'); err.hidden = true; err.setAttribute('role','alert');
      const showLiveError = () => {
        if (pw.input.value.length > 40) {
          err.textContent = 'Password must be 40 characters or fewer.'; err.hidden = false;
        } else if (confirm.input.value && pw.input.value !== confirm.input.value) {
          err.textContent = 'Passwords do not match.'; err.hidden = false;
        } else {
          err.textContent = ''; err.hidden = true;
        }
      };
      pw.input.addEventListener('input', showLiveError);
      confirm.input.addEventListener('input', showLiveError);
      validateForm = () => {
        if (!pw.input.value) {
          err.textContent = 'Enter a password.'; err.hidden = false; pw.input.focus(); return false;
        }
        if (pw.input.value.length > 40) {
          err.textContent = 'Password must be 40 characters or fewer.'; err.hidden = false; pw.input.focus(); return false;
        }
        if (pw.input.value !== confirm.input.value) {
          err.textContent = 'Passwords do not match.'; err.hidden = false; confirm.input.focus(); return false;
        }
        err.textContent = ''; err.hidden = true;
        return true;
      };
      form.append(pw.field,confirm.field,err,
        node('p','muted','Uses AES-256 encryption (up to 40 characters).'));
    }
  } else if (action === 'unlock') {
    if (state.files.length === 1 && !state.files[0].details?.encrypted) {
      blocked = true;
      form.append(node('p','field-error','This PDF is not password-protected.'),
        button('Switch to Lock PDF', () => chooseTool({action:'lock',from:'pdf',to:null}, false)));
    } else if (state.files.length === 1) {
      const pw = passwordField('Existing password','password','current-password','Enter the PDF password');
      const err = node('p','field-error'); err.hidden = true; err.setAttribute('role','alert');
      pw.input.addEventListener('input', () => { err.textContent = ''; err.hidden = true; });
      validateForm = () => {
        if (!pw.input.value) {
          err.textContent = 'Enter the existing password.'; err.hidden = false; pw.input.focus(); return false;
        }
        err.textContent = ''; err.hidden = true;
        return true;
      };
      form.append(pw.field,err);
    }
  }
  if (['split','extract','rearrange','rotate','compress'].includes(action) && hasEncrypted) {
    blocked = true;
    form.append(node('p','field-error','Password-protected PDFs must be unlocked first.'));
    appendUnlockSwitch();
  }
  if (action === 'merge' && hasEncrypted) {
    blocked = true;
    form.append(node('p','field-error','Password-protected PDFs must be unlocked first.'));
  }
  if (['split','extract','rearrange','rotate','compress','lock','unlock'].includes(action) && state.files.length !== 1) {
    blocked = true; form.append(node('p','muted','Select one PDF for this tool.'));
  }
  if (action === 'merge' && state.files.length < 2) {
    blocked = true; form.append(node('p','muted','Add at least two PDFs to merge.'));
  }
  const convert = node('button','primary-button',action === 'convert' ? 'Convert files' : pdfToolHelp[action] ? editNames[action] : 'Apply changes');
  convert.type = 'submit'; convert.id = 'run-convert'; convert.disabled = blocked; form.append(convert);
  form.onsubmit = e => { e.preventDefault(); if (!validateForm || validateForm()) runJob(form); };
  right.append(form); layout.append(left,right); body.append(layout);
}
async function runJob(form) {
  if (state.running || state.uploading) return;
  resetResults();
  const version = state.resultVersion;
  const data = new FormData(form), action = data.get('action'), fmt = data.get('format') || 'pdf';
  const settings = {};
  for (const key of ['width','height','percent','quality','rotate']) if (data.get(key)) settings[key] = Number(data.get(key));
  for (const key of ['background','level','pages','ranges']) if (data.get(key)) settings[key] = data.get(key);
  if (form.elements.password) settings.password = data.get('password') ?? '';
  if (form.elements.confirm_password) settings.confirm_password = data.get('confirm_password') ?? '';
  if (form.elements.aspect) settings.aspect = form.elements.aspect.checked;
  state.running = true; $('#run-convert').disabled = true;
  try {
    await restoreFiles();
    const job = await startJob(state.files.map(f => f.id),fmt,action,settings);
    state.consumed = true;
    if (version !== state.resultVersion) return;
    const panel = $('#job-output');
    panel.hidden = false;
    const cancel = button('Cancel conversion',async () => {
      await request('/jobs/' + job.id + '/cancel',{method:'POST'}).catch(e => notice(e.message));
      cancel.disabled = true;
    });
    const title = node('h3','',editNames[action] ? editNames[action] + ' progress' : 'Conversion progress');
    const track = node('div','progress-track');
    const fill = node('div','progress-fill'); track.append(fill);
    const status = node('p','muted'); const rows = node('div');
    panel.replaceChildren(title,track,status,cancel,rows);
    let result;
    do {
      result = await request('/jobs/' + job.id);
      if (version !== state.resultVersion) return;
      fill.style.width = result.progress + '%';
      const completed = result.items.filter(x => x.status === 'completed').length;
      const failed = result.items.filter(x => x.status === 'failed').length;
      status.textContent = titleCase(result.status) + ' · ' + result.progress + '% · ' + completed + ' completed · ' + failed + ' failed';
      rows.replaceChildren();
      result.items.forEach((item,i) => {
        const row = node('div','result-row' + (item.status === 'failed' ? ' is-error' : '')); const info = node('div','file-info');
        info.append(node('strong','',item.name),node('small','',titleCase(item.status) + (item.error ? ' · ' + item.error : ''))); row.append(info);
        rows.append(row);
      });
      if (['waiting','processing'].includes(result.status)) await new Promise(r => setTimeout(r,700));
    } while (['waiting','processing'].includes(result.status));
    cancel.hidden = true;
    if (result.status === 'failed') {
      fill.classList.add('is-error');
      const errorText = result.items.find(x => x.error)?.error || 'The operation could not be completed.';
      const alertBox = node('div','job-error',errorText);
      alertBox.setAttribute('role','alert');
      panel.append(alertBox);
    }
    if (result.status === 'completed') {
      form.querySelectorAll('[data-password-input]').forEach(el => { el.value = ''; });
      result.items.forEach((item,i) => {
        if (item.status !== 'completed') return;
        const source = state.files[action === 'merge' ? 0 : i];
        const originalSize = action === 'merge' ? state.files.reduce((sum,f) => sum + f.size,0) : source.size;
        item.results.forEach(r => {
          const entry = {...r,source,originalSize,action};
          state.results.set(r.id,entry);
        });
      });
      if (state.results.size) {
        renderResults();
        // Retain each output for this page lifetime, even after server cleanup.
        for (const entry of state.results.values()) loadResult(entry).catch(() => {});
      }
    }
  } catch (e) {
    if (version === state.resultVersion) {
      resetResults(); state.running = false;
      const b = $('#run-convert'); if (b) b.disabled = false;
      notice(e.message);
    }
  } finally {
    if (version === state.resultVersion) {
      state.running = false; const b = $('#run-convert'); if (b) b.disabled = false;
    }
  }
}

hydrate(); $('#file-input').value = ''; renderWorkspace();
const theme = $('#theme-toggle');
function updateTheme() { theme.innerHTML = icon(document.documentElement.dataset.theme === 'dark' ? 'sun' : 'moon'); }
updateTheme(); theme.onclick = () => {
  const next = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
  document.documentElement.dataset.theme = next; localStorage.setItem('converthub-theme',next); updateTheme();
};
$('#menu-toggle').onclick = () => {
  const open = $('#navigation').classList.toggle('open'); $('#menu-toggle').setAttribute('aria-expanded',String(open));
};
document.querySelectorAll('.nav-link').forEach(link => link.onclick = () => {
  document.querySelectorAll('.nav-link').forEach(x => x.classList.toggle('active',x === link));
  $('#navigation').classList.remove('open'); $('#menu-toggle').setAttribute('aria-expanded','false');
});
$('#search').oninput = renderSearch;
$('#search').onkeydown = e => {
  if (e.key === 'ArrowDown') { e.preventDefault(); $('#search-results button')?.focus(); }
  if (e.key === 'Enter') { e.preventDefault(); $('#search-results button')?.click(); }
  if (e.key === 'Escape') $('#search-results').hidden = true;
};
document.addEventListener('keydown',e => {
  if (e.key === '/' && !['INPUT','TEXTAREA','SELECT'].includes(document.activeElement.tagName)) { e.preventDefault(); $('#search').focus(); }
});
document.addEventListener('click',e => { if (!e.target.closest('.search-wrap')) $('#search-results').hidden = true; });
$('#choose-files').onclick = $('#add-files').onclick = () => $('#file-input').click();
$('#file-input').onchange = e => {
  const files = Array.from(e.target.files); e.target.value = ''; addFiles(files);
};
bindDropZone($('#drop-zone'));
document.addEventListener('paste',e => { if (e.clipboardData.files.length) addFiles(e.clipboardData.files); });
window.addEventListener('pageshow', e => {
  if (!e.persisted) return;
  if (state.running) { state.running = false; state.consumed = true; }
  resetResults();
  renderWorkspace();
});
Promise.all([request('/health'),request('/catalog')]).then(([data,catalog]) => {
  state.office = data.office; state.limits = data.limits;
  $('#upload-limit').textContent = 'Up to ' + bytes(data.limits.file) + ' per file · ' + data.limits.count + ' files per batch';
  loadCatalog(catalog);
}).catch(error => {
  console.error('ConvertHub initialization failed', error);
  notice('The conversion service could not initialize. Please refresh the page.');
});
