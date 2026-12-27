const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const script = fs.readFileSync(path.join(__dirname, '../../web/assets/m2.js'), 'utf8');
const shell = require('../../web/assets/site-shell.js');
const origin = 'http://127.0.0.1:8000';

async function loginFrom(referrer, permissions, search = '') {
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
  const window = {
    location: { origin, search, assign(target) { destination = target; } },
    SiteShell: {
      destinationAfterLogin(identity) {
        return shell.destinationAfterLogin(identity, search, referrer, origin);
      }
    }
  };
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
  assert.equal(await loginFrom(origin + '/m3/assigned', ['repair:read_assigned']), '/m3/assigned');
});

test('account without room application permission is not sent to application page', async () => {
  assert.equal(await loginFrom(origin + '/m2/apply', ['repair:start']), '/');
  assert.equal(await loginFrom(origin + '/m2/apply', ['room:apply']), '/m2/apply');
});

test('external referring page cannot set the post-login destination', async () => {
  assert.equal(await loginFrom('https://example.com/m2/apply', ['room:apply']), '/');
});

test('login only returns to an allowed same-origin page with the current permission', async () => {
  const next = encodeURIComponent('/m2/apply');
  assert.equal(await loginFrom('', ['room:apply'], '?next=' + next), '/m2/apply');
  assert.equal(await loginFrom('', ['repair:start'], '?next=' + next), '/');
  assert.equal(await loginFrom('', ['repair:read_assigned'], '?next=' + encodeURIComponent('/m3/assigned')), '/m3/assigned');
  assert.equal(await loginFrom('', ['repair:start'], '?next=' + encodeURIComponent('/m3/assigned')), '/');
  assert.equal(await loginFrom('', ['repair:report'], '?next=' + encodeURIComponent('/m1/repair?room_id=10')), '/m1/repair?room_id=10');
  assert.equal(await loginFrom('', ['repair:assign'], '?next=' + encodeURIComponent('/m3/orders/41?from=dispatch')), '/m3/orders/41?from=dispatch');
});

test('login rejects external, protocol-relative, login, API and unconfirmed destinations', async () => {
  const permissions = ['room:apply', 'repair:read_own', 'repair:assign'];
  for (const target of [
    'https://evil.example/m2/apply', '//evil.example/m2/apply', '/\\evil.example/m2/apply',
    '/m2/login', '/m2/auth/me', '/m3/work-orders', '/no-such-page',
    '/m2/apply?unexpected=1', '/m2/apply#fragment',
    '/m1/repair?room_id=abc', '/m3/orders/41?from=evil', '/m3/orders/0', '/m3/orders/41?from=dispatch&from=assigned'
  ]) {
    assert.equal(await loginFrom('', permissions, '?next=' + encodeURIComponent(target)), '/', target);
  }
  assert.equal(await loginFrom('', permissions, '?next=' + encodeURIComponent('/m2/apply') + '&next=' + encodeURIComponent('/')), '/');
  assert.equal(await loginFrom('', permissions, '?next=' + encodeURIComponent('https://evil.example/')), '/');
});

test('login failure stays on the login page and can be retried', async () => {
  let onSubmit;
  const form = { addEventListener(event, handler) { if (event === 'submit') onSubmit = handler; } };
  const feedback = { textContent: '', dataset: {} };
  const document = {
    referrer: '', body: { dataset: { page: 'login' } },
    addEventListener(event, handler) { if (event === 'DOMContentLoaded') handler(); },
    getElementById(id) { return id === 'login-form' ? form : feedback; }
  };
  let attempts = 0;
  let destination;
  const window = {
    location: { origin, search: '', assign(target) { destination = target; } },
    SiteShell: { destinationAfterLogin() { return '/'; } }
  };
  class FormData { get(name) { return name === 'username' ? 'teacher01' : 'bad'; } }
  const fetch = async () => {
    attempts += 1;
    return attempts === 1
      ? { ok: false, status: 401, json: async () => ({ message: '用户名或口令错误' }) }
      : { ok: true, status: 200, json: async () => ({ permissions: ['room:apply'] }) };
  };
  vm.runInNewContext(script, { document, window, FormData, fetch, URL });
  onSubmit({ preventDefault() {} });
  await new Promise(setImmediate);
  assert.equal(attempts, 1);
  assert.equal(feedback.textContent, '用户名或口令错误');
  onSubmit({ preventDefault() {} });
  await new Promise(setImmediate);
  assert.equal(attempts, 2);
  assert.match(feedback.textContent, /登录成功/);
  assert.equal(destination, '/');
});
