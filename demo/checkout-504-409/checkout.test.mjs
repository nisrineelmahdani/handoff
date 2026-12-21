import assert from "node:assert/strict";
import test from "node:test";
import { checkout } from "./checkout.mjs";

test("timeout retry", () => {
  const orders = new Map();
  assert.equal(checkout(orders, "a", true).status, 504);
  const original = orders.get("a");
  assert.ok(original);
  const retry = checkout(orders, "a");
  assert.equal(retry.status, 200, "retry-status");
  assert.equal(retry.order, original);
  assert.equal(orders.size, 1);
});

test("distinct checkout keys", () => {
  const orders = new Map();
  checkout(orders, "a");
  assert.equal(checkout(orders, "b").status, 201);
  assert.equal(orders.size, 2);
});

test("first checkout", () => {
  const orders = new Map();
  const first = checkout(orders, "a");
  assert.equal(first.status, 201);
  assert.equal(orders.get("a"), first.order);
});
