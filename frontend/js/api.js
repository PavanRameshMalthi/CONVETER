export async function request(path, options = {}) {
  const response = await fetch('/api' + path, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || 'The request could not be completed.');
  return data;
}
export function upload(files) {
  const body = new FormData();
  files.forEach(file => body.append('files', file));
  return request('/upload', {method: 'POST', body});
}
export function startJob(files, format, action, settings) {
  return request('/jobs', {method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({files, format, action, settings})});
}
