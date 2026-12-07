const { test } = require('node:test');
const assert = require('node:assert/strict');
const { returnDestination, mountDetailNavigation } = require('../../web/assets/m3/detail-navigation.js');

test('详情页按固定进入来源返回对应列表', () => {
  const cases = [
    ['?from=dispatch', '/m3/dispatch', '← 返回管理派单'],
    ['?from=assigned', '/m3/assigned', '← 返回我受理的工单'],
    ['?from=escalations', '/m3/escalations', '← 返回超时升级记录'],
    ['?from=report', '/m3/report', '← 返回新建报修'],
    ['', '/m3/my-orders', '← 返回我的工单'],
  ];
  for (const [search, href, text] of cases) {
    const link = {href: '/m3/my-orders', textContent: '← 返回我的工单'};
    mountDetailNavigation({ getElementById: () => link }, search);
    assert.equal(link.href, href);
    assert.equal(link.textContent, text);
  }
});

test('未知或任意地址来源不能控制返回链接', () => {
  for (const search of ['?from=https%3A%2F%2Fevil.example', '?from=javascript%3Aalert(1)', '?from=unknown']) {
    assert.deepEqual(returnDestination(search), { href: '/m3/my-orders', label: '我的工单' });
  }
});

test('旧详情链接可从同源来源页恢复返回目标', () => {
  const link = {href: '/m3/my-orders', textContent: '← 返回我的工单'};
  const doc = {getElementById: () => link};
  mountDetailNavigation(doc, '', 'http://127.0.0.1:8000/m3/dispatch', 'http://127.0.0.1:8000');
  assert.equal(link.href, '/m3/dispatch');
  assert.equal(link.textContent, '← 返回管理派单');
  mountDetailNavigation(doc, '', 'https://evil.example/m3/assigned', 'http://127.0.0.1:8000');
  assert.equal(link.href, '/m3/dispatch'); // 未知来源不会覆盖服务端给出的站内目标。
});
