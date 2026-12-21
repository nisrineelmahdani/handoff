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

export function appendSuggestedFix(markdown: string, suggestion: FixSuggestion) {
  const section = fixSections.map(([key, title]) =>
    `### ${title}\n\n${suggestion[key].replace(/[\\`*_{}\[\]<>()#+.!|~&]/g, "\\$&")}`,
  ).join("\n\n");
  return `${markdown.trimEnd()}\n\n## Suggested fix · ${suggestion.origin}\n\n${section}\n`;
}
