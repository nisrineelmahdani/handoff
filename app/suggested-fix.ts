export type FixSource = { path: string; excerpt: string };
export type FixSuggestion = {
  origin: string;
  verify: string;
  change: string;
  test: string;
  needed?: string;
  patch?: string;
  contract?: string;
  candidate?: import("./github-draft-pr").DraftPrCandidate;
};

export function validFixPath(path: string) {
  return !path || (
    /^[\w@.+()/ -]+$/.test(path) &&
    path.split("/").every((part) => part.trim() && part !== "." && part !== "..")
  );
}

export const fixSections = [
  ["verify", "What to verify"],
  ["change", "Suggested change"],
  ["test", "Regression test"],
] as const;
