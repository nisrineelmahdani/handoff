// Node.js module. Tests can use the built-in node:test runner.
export function handleWebhook(records, event) {
  const record = { id: `record-${records.length + 1}`, eventId: event.id };
  records.push(record);
  return record;
}
