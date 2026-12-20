export function checkout(orders, key, timeout = false) {
  if (orders.has(key)) return { status: 200, order: orders.get(key) };
  const order = { id: "order-1" };
  orders.set(key, order);
  return timeout ? { status: 504 } : { status: 201, order };
}
