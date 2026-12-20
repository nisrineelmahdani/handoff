import { diffLineArrays } from "../../line-diff";

const placeholder = /\[(?:INTERNAL_HOST|REDACTED_(?:TOKEN|KEY|EMAIL|IP)|MANUALLY_REDACTED)\]/g;

function matchesContext(context: string, original: string) {
  if (context === original) return true;
  const chunks = context.split(placeholder);
  if (chunks.length < 2 || !original.startsWith(chunks[0]) || !original.endsWith(chunks.at(-1)!)) return false;
  let cursor = chunks[0].length;
  const end = original.length - chunks.at(-1)!.length;
  for (const chunk of chunks.slice(1, -1)) {
    const index = original.indexOf(chunk, cursor + 1);
    if (index === -1 || index + chunk.length >= end) return false;
    cursor = index + chunk.length;
  }
  return cursor < end;
}

export function validateFilePatch(path: string, original: string, patch: string) {
  const reject = () => new Error("The patch must match the fetched file and change only the selected path. Regenerate if a changed line contains a redaction.");
  const [from, to, hunk, ...lines] = patch.replace(/\n$/, "").split("\n");
  if (from?.replace(/\t$/, "") !== `--- a/${path}` || to?.replace(/\t$/, "") !== `+++ b/${path}`) throw reject();
  const range = /^@@ -1,(\d+) \+1,(\d+) @@$/.exec(hunk ?? "");
  if (!range) throw reject();
  const normalized = original.replace(/\r\n/g, "\n");
  const hasNewline = normalized.endsWith("\n");
  const before = normalized.replace(/\n$/, "").split("\n");
  if (Number(range[1]) !== before.length) throw reject();
  const after: string[] = [];
  let cursor = 0;
  for (let index = 0; index < lines.length; index++) {
    const line = lines[index];
    const mark = line[0];
    const text = line.slice(1);
    if (mark === " ") {
      if (cursor === before.length || !matchesContext(text, before[cursor])) throw reject();
      after.push(before[cursor++]);
    } else if (mark === "-") {
      if (cursor === before.length || text !== before[cursor++]) throw reject();
    } else if (mark === "+") {
      if (text.match(placeholder) || text.includes("\r") || text.includes("\0")) {
        throw new Error("Added lines cannot contain redaction placeholders or control characters.");
      }
      after.push(text);
    } else {
      throw reject();
    }
    const needsMarker = !hasNewline && ((mark !== "+" && cursor === before.length) ||
      (mark !== "-" && after.length === Number(range[2])));
    const hasMarker = lines[index + 1] === "\\ No newline at end of file";
    if (needsMarker !== hasMarker) throw reject();
    if (hasMarker) index++;
  }
  if (cursor !== before.length || after.length !== Number(range[2]) || !after.length ||
      before.join("\n") === after.join("\n")) throw reject();

  // Build an exact, zero-context diff so unchanged sensitive lines stay out of the PR review.
  const terminated = (values: string[]) => values.map((value, index) =>
    hasNewline || index !== values.length - 1 ? value + "\n" : value,
  );
  const changes = diffLineArrays(terminated(before), terminated(after));
  const headerSuffix = path.includes(" ") ? "\t" : "";
  const output = [`--- a/${path}${headerSuffix}`, `+++ b/${path}${headerSuffix}`];
  let oldIndex = 0;
  let newIndex = 0;
  for (let index = 0; index < changes.length;) {
    if (changes[index].kind === "unchanged") {
      oldIndex++;
      newIndex++;
      index++;
      continue;
    }
    const oldStart = oldIndex;
    const newStart = newIndex;
    const block = [];
    while (index < changes.length && changes[index].kind !== "unchanged") {
      const { kind, text } = changes[index++];
      const removed = kind === "removed";
      block.push((removed ? "-" : "+") + text.replace(/\n$/, ""));
      if (removed) oldIndex++;
      else newIndex++;
      if (!text.endsWith("\n")) {
        block.push("\\ No newline at end of file");
      }
    }
    const oldLength = oldIndex - oldStart;
    const newLength = newIndex - newStart;
    output.push(`@@ -${oldStart + (oldLength ? 1 : 0)},${oldLength} +${newStart + (newLength ? 1 : 0)},${newLength} @@`, ...block);
  }
  const eol = original.includes("\r\n") ? "\r\n" : "\n";
  return { content: after.join(eol) + (hasNewline ? eol : ""), diff: output.join("\n") + "\n" };
}
