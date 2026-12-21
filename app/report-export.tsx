"use client";

import { useState } from "react";
import type { Report } from "./report-markdown";

export function ReportExport({ markdown, report }: { markdown: string; report?: Report }) {
  const [feedback, setFeedback] = useState<{ markdown: string; message: string; error?: boolean }>();
  const current = feedback?.markdown === markdown ? feedback : undefined;

  async function copy(text: string, message: string) {
    try {
      await navigator.clipboard.writeText(text);
      setFeedback({ markdown, message });
    } catch {
      setFeedback({ markdown, message: "Clipboard access failed. Select the text and copy it manually.", error: true });
    }
  }

  function download() {
    const url = URL.createObjectURL(new Blob([markdown], { type: "text/markdown;charset=utf-8" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = report?.filename ?? "issue-draft.md";
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  return (
    <div className="actions">
      <details className="disclosure export-menu">
        <summary className="button">Export</summary>
        <div className="disclosure-options">
          <button type="button" disabled={!markdown.trim()} onClick={() => copy(markdown, "Copied Markdown.")}>Copy Markdown</button>
          <button type="button" disabled={!report?.title} onClick={() => report && copy(report.title, "Copied title.")}>Copy title</button>
          <button type="button" disabled={!report?.body} onClick={() => report && copy(report.body, "Copied issue body.")}>Copy issue body</button>
          <button type="button" disabled={!markdown.trim()} onClick={download}>Download Markdown</button>
        </div>
      </details>
      {current && <p role={current.error ? "alert" : "status"}>{current.message}</p>}
    </div>
  );
}
