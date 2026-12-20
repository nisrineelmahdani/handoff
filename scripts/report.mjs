// Only emit the test runner's structured results, never parse human-readable logs.
export default async function* report(events) {
  for await (const { type, data } of events) {
    if (type === "test:diagnostic" && /^records=\d+$/.test(data.message)) {
      yield JSON.stringify({ records: Number(data.message.slice(8)) }) + "\n";
    }
    if (type !== "test:pass" && type !== "test:fail") continue;
    const error = data.details.error?.cause;
    yield JSON.stringify({
      name: data.name, pass: type === "test:pass", skipped: !!(data.skip || data.todo),
      assertion: error?.code === "ERR_ASSERTION", label: error?.message?.split("\n")[0],
      actual: error?.actual, expected: error?.expected, operator: error?.operator,
    }) + "\n";
  }
}
