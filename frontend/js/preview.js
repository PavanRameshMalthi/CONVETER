let generation = 0;
let objectURL;
let pdfLibrary;

export function clearPreview() {
  generation++;
  if (objectURL) URL.revokeObjectURL(objectURL);
  objectURL = null;
}
function button(label, action) {
  const b = document.createElement('button');
  b.className = 'secondary-button'; b.textContent = label; b.onclick = action;
  return b;
}
export async function showPreview(container, {file, id, ext, label}) {
  clearPreview();
  const current = generation;
  container.replaceChildren();
  container.hidden = false;
  const title = document.createElement('strong');
  title.textContent = label || 'Preview';
  container.append(title);
  const area = document.createElement('div');
  area.style.marginTop = '10px';
  container.append(area);
  try {
    if (ext === 'pdf') {
      pdfLibrary ||= import('../vendor/pdf.min.mjs');
      const pdfjs = await pdfLibrary;
      pdfjs.GlobalWorkerOptions.workerSrc = '/assets/vendor/pdf.worker.min.mjs';
      const data = file ? await file.arrayBuffer() : await (await fetch('/api/preview/' + id)).arrayBuffer();
      const doc = await pdfjs.getDocument({data: new Uint8Array(data)}).promise;
      if (current !== generation) { await doc.destroy(); return; }
      let page = 1, zoom = 1, serial = 0;
      const canvas = document.createElement('canvas');
      const controls = document.createElement('div'); controls.className = 'preview-controls';
      const count = document.createElement('small');
      async function draw() {
        const token = ++serial;
        const pdfPage = await doc.getPage(page);
        if (token !== serial || current !== generation) return;
        const viewport = pdfPage.getViewport({scale: zoom * 1.2});
        const next = document.createElement('canvas');
        next.width = viewport.width; next.height = viewport.height;
        await pdfPage.render({canvasContext: next.getContext('2d'), viewport, canvas: next}).promise;
        if (token !== serial || current !== generation) return;
        canvas.width = next.width; canvas.height = next.height;
        canvas.getContext('2d').drawImage(next, 0, 0);
        count.textContent = `Page ${page} of ${doc.numPages}`;
        prev.disabled = page <= 1; nextButton.disabled = page >= doc.numPages;
      }
      const prev = button('‹', () => { if (page > 1) { page--; draw(); } });
      const nextButton = button('›', () => { if (page < doc.numPages) { page++; draw(); } });
      controls.append(prev, count, nextButton, button('−', () => { zoom = Math.max(.6, zoom - .2); draw(); }),
        button('+', () => { zoom = Math.min(2.5, zoom + .2); draw(); }));
      area.append(canvas, controls);
      await draw();
    } else if (['png','jpg','jpeg','webp'].includes(ext)) {
      const image = document.createElement('img');
      image.alt = 'File preview';
      image.src = file ? (objectURL = URL.createObjectURL(file)) : '/api/preview/' + id;
      area.append(image);
    } else {
      area.textContent = 'A browser preview is unavailable for this format. Download the converted file to open it.';
    }
  } catch (error) {
    if (current === generation) {
      area.textContent = error?.name === 'PasswordException'
        ? 'Preview unavailable for password-protected PDFs.'
        : 'Preview unavailable for this file.';
    }
  }
}
