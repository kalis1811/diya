const assert = require('node:assert/strict');
const test = require('node:test');
const {RequestGuard} = require('../../brain/static/request_guard.js');

test('starting a new turn aborts and invalidates the previous turn', () => {
  const guard = new RequestGuard();
  const firstController = new AbortController();
  const first = guard.start(firstController);
  const secondController = new AbortController();
  const second = guard.start(secondController);

  assert.equal(firstController.signal.aborted, true);
  assert.equal(guard.isCurrent(first), false);
  assert.equal(guard.isCurrent(second), true);
});

test('barge-in cancellation aborts playback fetch and rejects stale completion', () => {
  const guard = new RequestGuard();
  const controller = new AbortController();
  const generation = guard.start(controller);

  guard.cancel();

  assert.equal(controller.signal.aborted, true);
  assert.equal(guard.isCurrent(generation), false);
  assert.equal(guard.finish(generation), false);
});

test('only the current turn can clear its request state', () => {
  const guard = new RequestGuard();
  const controller = new AbortController();
  const generation = guard.start(controller);

  assert.equal(guard.finish(generation), true);
  const next = guard.start(new AbortController());
  assert.equal(guard.isCurrent(next), true);
  assert.equal(guard.finish(generation), false);
});
