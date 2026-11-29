export type GitHubSource = { repository: string; base: string; sha: string; path: string; excerpt: string };
export type PullReview = {
  repository: string;
  base: string;
  sha: string;
  path: string;
  title: string;
  description: string;
  diff: string;
  proof: string;
};
