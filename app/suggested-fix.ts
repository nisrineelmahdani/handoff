export type FixSource = { path: string; excerpt: string };
export type FixSuggestion = {
  origin: string;
  verify: string;
  change: string;
  test: string;
  needed?: string;
  patch?: string;
  contract?: string;
};

export function validFixPath(path: string) {
  return !path || (
    /^[\w@.+()/ -]+$/.test(path) &&
    path.split("/").every((part) => part.trim() && part !== "." && part !== "..")
  );
}

export function fixSourceHeader(path: string) {
  return `\n\n${path ? `Source file: ${path}\n` : ""}Source excerpt:\n`;
}

export const fixSections = [
  ["verify", "What to verify"],
  ["change", "Suggested change"],
  ["test", "Regression test"],
] as const;
