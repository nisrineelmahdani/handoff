import assert from "node:assert/strict";
import { test } from "node:test";
import { checkout } from "./checkout.mjs";

test("a checkout retry after 504 returns the existing order", () => {
  const orders = new Map();
  const key = "checkout-fixture";
  assert.equal(checkout(orders, key, true).status, 504);
  const firstOrder = orders.get(key);
  assert.ok(firstOrder);
  assert.deepEqual(checkout(orders, key), { status: 200, order: firstOrder });
  assert.equal(orders.size, 1);
});
