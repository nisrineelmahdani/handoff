export function checkout(orders, key, timeout = false) {
  if (orders.has(key)) {
    const existing = orders.get(key);
    return timeout ? { status: 409, message: "Order already exists" } : { status: 200, order: existing };
  }
  const order = { id: "order-1" };
  orders.set(key, order);
  return timeout ? { status: 504 } : { status: 201, order };
}
