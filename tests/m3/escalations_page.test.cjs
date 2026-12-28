const {test} = require('node:test');
const assert = require('node:assert/strict');
const {mountEscalations} = require('../../web/assets/m3/escalations.js');

class Element {
  constructor(tag = '') { this.tag = tag; this.children = []; this.dataset = {}; this.listeners = {}; this.hidden = true; }
  set innerHTML(_) { throw new Error('Unsafe HTML rendering'); }
  setAttribute(name, value) { this[name] = value; }
  addEventListener(name, listener) { this.listeners[name] = listener; }
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.children = nodes; }
}
const response = (status, body) => ({status, ok: status >= 200 && status < 300, json: async () => body});
const event = (id, orderId, stage = 'ASSIGNMENT_TIMEOUT') => ({
  id, repair_order_id: orderId, stage, threshold_hours: 24, status: 'REPORTED',
  stage_started_at: '2026-12-05T12:00:00Z', deadline_at: '2026-12-06T12:00:00Z',
  escalated_at: '2026-12-06T12:01:00Z',
});
function fixture(fetcher) {
  const ids = ['escalations-page', 'escalations-message', 'escalations-login', 'escalations-stage',
    'reload-escalations', 'more-escalations', 'escalations-content'];
  const elements = Object.fromEntries(ids.map(id => [id, new Element()]));
  elements['escalations-page'].dataset = {loginAvailable: 'true'};
  const page = mountEscalations({
    getElementById: id => elements[id], createElement: tag => new Element(tag),
  }, fetcher, {whenAuthorized: () => Promise.resolve({username: 'test-dispatcher'})});
  return {elements, page};
}
const descendants = node => [node, ...node.children.flatMap(descendants)];

test('escalation events render safely in Beijing time and use a stable cursor', async () => {
  const requests = [];
  const f = fixture(async (url, options) => {
    requests.push({url, options});
    if (requests.length === 1) return response(200, {items: [event(12, 41)], next_before_id: 12});
    return response(200, {items: [event(11, 42, 'REPAIR_TIMEOUT')], next_before_id: null});
  });
  await f.page.ready;
  assert.deepEqual(requests[0], {
    url: '/m3/work-orders/escalations?limit=100',
    options: {credentials: 'same-origin', cache: 'no-store'},
  });
  const first = descendants(f.elements['escalations-content']);
  assert.ok(first.some(node => node.textContent === '#41 · 派单超时'));
  assert.ok(first.some(node => typeof node.textContent === 'string'
    && node.textContent.includes('2026-12-06 20:00:00（北京时间）')));
  assert.equal(first.find(node => node.tag === 'a').href, '/m3/orders/41?from=escalations');
  assert.equal(f.elements['more-escalations'].hidden, false);

  await f.elements['more-escalations'].listeners.click();
  const query = new URL(requests[1].url, 'http://localhost');
  assert.equal(query.searchParams.get('before_id'), '12');
  assert.ok(descendants(f.elements['escalations-content']).some(node => node.textContent === '#42 · 维修超时'));
  assert.equal(f.elements['more-escalations'].hidden, true);
});

test('stage changes restart from the first page and access denial clears private rows', async () => {
  let call = 0;
  const f = fixture(async () => {
    call++;
    return call === 1
      ? response(200, {items: [event(12, 41)], next_before_id: 12})
      : response(403, {message: '当前账号没有 repair:assign 权限'});
  });
  await f.page.ready;
  f.elements['escalations-stage'].value = 'REPAIR_TIMEOUT';
  await f.elements['escalations-stage'].listeners.change();
  assert.equal(f.elements['escalations-content'].children.length, 0);
  assert.match(f.elements['escalations-message'].textContent, /repair:assign/);
  assert.equal(f.elements['escalations-login'].hidden, true);
});
