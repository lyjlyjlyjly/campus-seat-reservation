const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const script = fs.readFileSync(path.join(__dirname, '../../web/assets/m2.js'), 'utf8');
const origin = 'http://127.0.0.1:8000';

async function loginFrom(referrer, permissions) {
  let onSubmit;
  let destination;
  const form = { addEventListener(event, handler) { if (event === 'submit') onSubmit = handler; } };
  const feedback = { textContent: '', dataset: {} };
  const document = {
    referrer,
    body: { dataset: { page: 'login' } },
    addEventListener(event, handler) { if (event === 'DOMContentLoaded') handler(); },
    getElementById(id) { return id === 'login-form' ? form : feedback; }
  };
  const window = { location: { origin, assign(target) { destination = target; } } };
  class FormData {
    get(name) { return name === 'username' ? 'maint01' : 'Maint#2026'; }
  }
  const fetch = async () => ({ ok: true, json: async () => ({ permissions }) });
  vm.runInNewContext(script, { document, window, FormData, fetch, URL });
  onSubmit({ preventDefault() {} });
  await new Promise(setImmediate);
  return destination;
}

test('home login returns maintenance account to home', async () => {
  assert.equal(await loginFrom(origin + '/', ['repair:start']), '/');
});

test('login from repair page returns to that page', async () => {
  assert.equal(await loginFrom(origin + '/m3/assigned', ['repair:start']), '/m3/assigned');
});

test('account without room application permission is not sent to application page', async () => {
  assert.equal(await loginFrom(origin + '/m2/apply', ['repair:start']), '/');
  assert.equal(await loginFrom(origin + '/m2/apply', ['room:apply']), '/m2/apply');
});

test('external referring page cannot set the post-login destination', async () => {
  assert.equal(await loginFrom('https://example.com/m2/apply', ['room:apply']), '/');
});
