import test from 'node:test';
import assert from 'node:assert/strict';
import { handleWebhook } from './webhook.mjs';

test('duplicate webhook delivery creates only one record', () => {
  const records = [];
  const event = { id: 'evt_demo_042', data: 'test' };
  
  const first = handleWebhook(records, event);
  const second = handleWebhook(records, event);
  
  assert.equal(first.id, second.id);
  assert.equal(records.length, 1);
});
