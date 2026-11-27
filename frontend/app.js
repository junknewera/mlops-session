const form = document.querySelector('#score');
const payload = document.querySelector('#payload');
const result = document.querySelector('#result');
fetch('/example.json').then(r => r.json()).then(d => { payload.value = JSON.stringify(d, null, 2); });
form.addEventListener('submit', async e => {
  e.preventDefault();
  const token = document.querySelector('#token').value;
  const headers = {'Content-Type': 'application/json'};
  if (token) headers.Authorization = `Bearer ${token}`;
  try {
    const body = JSON.stringify(JSON.parse(payload.value));
    const r = await fetch('/api/predict', {method: 'POST', headers, body});
    result.textContent = `${r.status}\n${JSON.stringify(await r.json(), null, 2)}`;
  } catch (err) { result.textContent = String(err); }
});
