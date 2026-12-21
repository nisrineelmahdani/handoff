// Node.js module. Tests can use the built-in node:test runner.
export function handleWebhook(records, event) {
  const existing = records.find(r => r.eventId === event.id);
  if (existing) {
    return existing;
  }
  const record = { id: `record-${records.length + 1}`, eventId: event.id };
  records.push(record);
  return record;
}
