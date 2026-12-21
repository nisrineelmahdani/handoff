"use client";

import { localPython } from "./local-python";
import { useEffect } from "react";
import { logEvidence } from "./log-evidence";
import { redactLogs } from "./redaction";
import { Fragment, useRef, useState } from "react";
import Image from "next/image";
import { initializeApp } from "firebase/app";
import {
  CustomProvider,
  getToken,
  initializeAppCheck,
  ReCaptchaEnterpriseProvider,
  type AppCheck,
} from "firebase/app-check";
import {
  getAI,
  getGenerativeModel,
  GoogleAIBackend,
  InferenceMode,
  InferenceSource,
} from "firebase/ai";
import { firebaseApp } from "../firebase";
import { SaveDraftButton, SavedDrafts, useOnline } from "./saved-drafts";
import { ReportDiff } from "./report-diff";
import { MarkdownEditor } from "./markdown-editor";
import { reportSections } from "./report-markdown";
import { GitHubDraftPr, type DraftPrCandidate } from "./github-draft-pr";
import type { GitHubSource } from "./github-types";
import {
  appendSuggestedFix,
  fixSections,
  fixSourceHeader,
  validFixPath,
  type FixSource,
  type FixSuggestion,
} from "./suggested-fix";
import { ReportExport } from "./report-export";
import { LogFileImport } from "./log-file-import";
import type { EvidenceLine } from "./log-evidence";
import { compareRuns, comparisonPrompt, RunComparison } from "./run-comparison";

const checkoutLogs = `POST /api/checkout → 504
POST /api/checkout → 409 ORDER_ALREADY_EXISTS
Host: payments.internal.example
Authorization: Bearer demo_fake_token_123
Customer ID: demo_customer_8427`;

const checkoutNotes = "Clicked Pay\nWaited for the timeout\nClicked Pay again";

const manualTemplate = `# Issue title

## Observed behavior

## Reproduction steps

## Expected behavior

## Open questions
`;

const csvLogs = `POST /api/imports/csv → 422
CSV import failed at row 17: INVALID_DATE (Expected YYYY-MM-DD)
Email: demo.import@example.test`;

const manualMask = "[MANUALLY_REDACTED]";
const redactionTokens = /(\[(?:MANUALLY_REDACTED|INTERNAL_HOST|REDACTED_(?:TOKEN|KEY|EMAIL|IP))\])/g;

type SourcePreview = {
  text: string;
  logsStart: number;
  logsEnd: number;
  notesStart: number | null;
  baselineRange: { start: number; end: number } | null;
  maskCount: number;
};

const testPrompt = "Reply with: Handoff is ready.";

const unknownReproduction = `## Known reproduction steps

Unknown. The supplied logs do not describe the actions that triggered the requests.`;

let cloudAppCheck: AppCheck | undefined;

function getCloudAppCheck(): AppCheck {
  if (cloudAppCheck) return cloudAppCheck;

  if (process.env.NODE_ENV === "development" && window.location.hostname === "localhost") {
    const debugGlobal = globalThis as typeof globalThis & {
      FIREBASE_APPCHECK_DEBUG_TOKEN?: boolean;
    };
    debugGlobal.FIREBASE_APPCHECK_DEBUG_TOKEN = true;

    cloudAppCheck = initializeAppCheck(firebaseApp, {
      provider: new CustomProvider({
        getToken: async () => {
          throw new Error("This provider requires localhost App Check debug mode.");
        },
      }),
    });
  } else {
    const siteKey = process.env.NEXT_PUBLIC_FIREBASE_APPCHECK_SITE_KEY?.trim();
    if (!siteKey) throw new Error("Missing reCAPTCHA Enterprise site key for Firebase App Check.");

    cloudAppCheck = initializeAppCheck(firebaseApp, {
      provider: new ReCaptchaEnterpriseProvider(siteKey),
    });
  }

  return cloudAppCheck;
}

async function getCloudModel(systemInstruction?: string, json = false) {
  await getToken(getCloudAppCheck());

  const ai = getAI(firebaseApp, { backend: new GoogleAIBackend() });
  return getGenerativeModel(ai, {
    mode: InferenceMode.ONLY_IN_CLOUD,
    inCloudParams: {
      model: "gemini-3.5-flash-lite",
      systemInstruction,
      generationConfig: json ? { responseMimeType: "application/json" } : undefined,
    },
  });
}

function getOnDeviceAI() {
  // Keep cloud AI's cached App Check binding independent of local inference.
  const app = initializeApp(firebaseApp.options, "handoff-on-device");
  return getAI(app, { backend: new GoogleAIBackend() });
}

async function testCloudAI() {
  try {
    const model = await getCloudModel();
    const result = await model.generateContent(testPrompt);

    console.log("Inference source:", result.response.inferenceSource);
    console.log("Model reply:", result.response.text());
  } catch (error) {
    console.error("Cloud AI test failed", error);
  }
}

async function testLocalAI() {
  try {
    const model = getGenerativeModel(getOnDeviceAI(), {
      mode: InferenceMode.ONLY_ON_DEVICE,
    });

    await model.initializeDeviceModel();
    const result = await model.generateContent(testPrompt);

    console.log("Inference source:", result.response.inferenceSource);
    console.log("Model reply:", result.response.text());
  } catch (error) {
    console.error("Local AI test failed", error);
  }
}

function fallbackPreview(logs: string, baseline: string, notes: string): SourcePreview {
  const redactedLogs = redactLogs(logs).replace(/\r\n?/g, "\n");
  const redactedNotes = redactLogs(notes).replace(/\r\n?/g, "\n").trim();
  const redactedBaseline = redactLogs(baseline).replace(/\r\n?/g, "\n");
  const hasBaseline = Boolean(redactedBaseline.trim());
  const heading = hasBaseline ? "Failing logs:\n" : redactedNotes ? "Developer logs:\n" : "";
  let text = heading + redactedLogs;
  let baselineRange: SourcePreview["baselineRange"] = null;
  if (hasBaseline) {
    text += "\n\nBaseline logs:\n";
    baselineRange = { start: text.length, end: text.length + redactedBaseline.length };
    text += redactedBaseline;
  }
  if (redactedNotes) text += "\n\nReproduction notes:\n";
  return {
    text: text + redactedNotes,
    logsStart: heading.length,
    logsEnd: heading.length + redactedLogs.length,
    notesStart: redactedNotes ? text.length : null,
    baselineRange,
    maskCount: 0,
  };
}

function knownReproductionSection(redactedNotes: string): string {
  if (!redactedNotes) return unknownReproduction;

  const actions = redactedNotes.split(/\r?\n/).map((line) => line.trim()).filter(Boolean);
  const steps = actions.map((line) => `- ${line.replace(/[\\`*_{}\[\]<>()#+.!|~&]/g, "\\$&")}`);
  return ["## Known reproduction steps", "", ...steps].join("\n");
}

function cleanModelDraft(markdown: string, source: string, hasReproductionNotes: boolean): string {
  const responseLine = /^\s*(?:[-*+]\s+|\d+[.)]\s+)?(?:\*\*|__)?Response(?:\s+body)?(?:\*\*|__)?\s*:\s*(?:\*\*|__)?\s*(.*?)\s*$/i;
  const standaloneRedaction = /^\s*(?:[-*+]\s+|\d+[.)]\s+)?\[Redacted\]\s*$/i;
  const genericQuestion = /^\s*(?:[-*+]\s+|\d+[.)]\s+)?What user actions triggered the logged requests\?\s*$/i;
  const sourceBodies = new Set(
    source.split(/\r?\n/).flatMap((line) => {
      const body = line.match(responseLine)?.[1];
      return body ? [body] : [];
    }),
  );

  return markdown.split("\n").filter((line) => {
    if (standaloneRedaction.test(line) || (hasReproductionNotes && genericQuestion.test(line))) {
      return false;
    }

    const response = line.match(responseLine);
    return response === null || sourceBodies.has(response[1]);
  }).join("\n");
}

const workflow = [
  ["logs", "Add logs"],
  ["mask", "Review & mask"],
  ["draft", "Draft report"],
] as const;
type Stage = typeof workflow[number][0];

export default function Home() {
  const online = useOnline();
  const [stage, setStage] = useState<Stage>("logs");
  const [reviewedSource, setReviewedSource] = useState<number>();
  const [draftSourceVersion, setDraftSourceVersion] = useState<number>();
  const [showSaved, setShowSaved] = useState(false);
  const [fixOpen, setFixOpen] = useState(false);
  const [fixContext, setFixContext] = useState<"logs" | "paste" | "github">("logs");
  const moreActions = useRef<HTMLDetailsElement>(null);
  const [logs, setLogs] = useState("");
  const [baseline, setBaseline] = useState("");
  const [includeComparison, setIncludeComparison] = useState(false);
  const [notes, setNotes] = useState("");
  const [inputStatus, setInputStatus] = useState("");
  const [previewHistory, setPreviewHistory] = useState<SourcePreview[]>([]);
  const preview = previewHistory.at(-1);
  const [maskedLines, setMaskedLines] = useState<Set<number>>();
  const previewLogs = preview?.text.slice(preview.logsStart, preview.logsEnd);
  const previewBaseline = preview?.baselineRange
    ? preview.text.slice(preview.baselineRange.start, preview.baselineRange.end)
    : undefined;
  const previewNotes = preview && preview.notesStart !== null ? preview.text.slice(preview.notesStart).trim() : "";
  const [lab, setLab] = useState<string>();
  type Analysis = { scenario?: string; analysis?: string; evidence: Record<string, EvidenceLine[]>; comparison: ReturnType<typeof compareRuns> };
  const [analysis, setAnalysis] = useState<{ source: SourcePreview; data: Analysis }>();
  useEffect(() => {
    if (!preview || previewLogs === undefined) return;
    let current = true;
    const timer = window.setTimeout(() => {
      localPython<Analysis>("analyze", { logs: previewLogs, baseline: previewBaseline })
        .catch(() => ({
          evidence: Object.fromEntries(logEvidence(previewLogs)),
          comparison: previewBaseline === undefined ? null : compareRuns(previewBaseline, previewLogs),
        }))
        .then(data => { if (current) setAnalysis({ source: preview, data }); });
    }, 50);
    return () => { current = false; window.clearTimeout(timer); };
  }, [preview, previewLogs, previewBaseline]);
  const active = analysis && analysis.source === preview ? analysis.data : undefined;
  const comparison = active?.comparison ?? null;
  const previewButton = useRef<HTMLButtonElement>(null);
  const candidateHeading = useRef<HTMLHeadingElement>(null);
  const previewField = useRef<HTMLTextAreaElement>(null);
  const previewHighlights = useRef<HTMLPreElement>(null);
  const exampleMenu = useRef<HTMLDetailsElement>(null);
  const cloudTrigger = useRef<HTMLButtonElement>(null);
  const fixTrigger = useRef<HTMLButtonElement>(null);
  const reviewTrigger = useRef<HTMLButtonElement | null>(null);
  const fixHeading = useRef<HTMLHeadingElement>(null);
  const fixReviewField = useRef<HTMLTextAreaElement>(null);
  const [hasSelection, setHasSelection] = useState(false);
  const [draft, setDraft] = useState<string | null>(null);
  const [localStage, setLocalStage] = useState<"checking" | "preparing" | "generating" | null>(null);
  const [downloadProgress, setDownloadProgress] = useState<number>();
  const isGenerating = localStage !== null;
  const [draftError, setDraftError] = useState<string | null>(null);
  const [cloudReview, setCloudReview] = useState<{
    kind: "polish" | "fix"; text: string; version: number; source?: FixSource; github?: GitHubSource;
  } | null>(null);
  const [githubSource, setGithubSource] = useState<GitHubSource | null>(null);
  const [prCandidate, setPrCandidate] = useState<DraftPrCandidate | null>(null);
  const [fixPath, setFixPath] = useState("");
  const [fixExcerpt, setFixExcerpt] = useState("");
  const [fixSelection, setFixSelection] = useState(false);
  const [fixMaskHistory, setFixMaskHistory] = useState<string[]>([]);
  const [fixResult, setFixResult] = useState<FixSuggestion | null>(null);
  const repairRequest = useRef(0);
  const [inspection, setInspection] = useState("");
  const [fixFeedback, setFixFeedback] = useState("");
  const canSuggestFix = draft !== null && reportSections(draft)[0].present;
  const outgoing = cloudReview
    ? cloudReview.text + (cloudReview.source
      ? fixSourceHeader(cloudReview.source.path) + cloudReview.source.excerpt
      : "")
    : "";
  const [candidate, setCandidate] = useState<{ approved: string; markdown: string; version: number } | null>(null);
  const [draftSource, setDraftSource] = useState<"Generated on-device" | "Written manually" | "Polished in cloud">("Generated on-device");
  const reviewDialog = useRef<HTMLDialogElement>(null);
  const [cloudTask, setCloudTask] = useState<"polish" | "fix" | null>(null);
  const isPolishing = cloudTask !== null;
  const [polishError, setPolishError] = useState<string | null>(null);
  const [savedDraftsVersion, setSavedDraftsVersion] = useState(0);
  const [localDraftGeneration, setLocalDraftGeneration] = useState(0);
  const inputVersion = useRef(0);
  const generationInProgress = useRef<symbol | null>(null);
  const draftVersion = useRef(0);
  const activeMarkdown = useRef<string | null>(null);
  const savedMarkdown = useRef<{ source: number; text: string } | null>(null);
  const polishInProgress = useRef(false);
  const [sourceVersion, setSourceVersion] = useState(0);
  const currentStage = workflow.findIndex(([key]) => key === stage);
  const draftOutdated = draft !== null && draftSourceVersion !== sourceVersion;
  const sourceReviewed = reviewedSource === sourceVersion;

  function refreshSavedDrafts() {
    setSavedDraftsVersion((version) => version + 1);
  }

  function updateDraft(text: string | null) {
    draftVersion.current += 1;
    activeMarkdown.current = text;
    setDraft(text);
    reviewDialog.current?.close();
    setCloudReview(null);
    setCandidate(null);
    setFixResult(null);
    setPrCandidate(null);
    setFixFeedback("");
    setPolishError(null);
  }

  function clearLocalGeneration() {
    generationInProgress.current = null;
    setLocalStage(null);
  }

  function invalidateReport(message: string) {
    repairRequest.current++; setInspection("");
    inputVersion.current += 1;
    setSourceVersion(inputVersion.current);
    clearLocalGeneration();
    updateDraft(activeMarkdown.current);
    setDraftError(null);
    setInputStatus(message);
  }

  function invalidateInputs(message: string) {
    setPreviewHistory([]);
    setFixPath("");
    setFixExcerpt("");
    setGithubSource(null);
    setMaskedLines(undefined);
    setIncludeComparison(false);
    setHasSelection(false);
    invalidateReport(message);
  }

  function hasUnsavedDraft() {
    return activeMarkdown.current !== null && (
      savedMarkdown.current?.source !== inputVersion.current ||
      savedMarkdown.current.text !== activeMarkdown.current
    );
  }

  function confirmSourceReplacement() {
    return !logs.trim() || window.confirm("Replace the current logs? Your draft edits will be kept.");
  }

  function goTo(next: Stage, focusId?: string) {
    if (next !== "draft") {
      clearLocalGeneration();
      reviewDialog.current?.close();
      setCloudReview(null);
    }
    setHasSelection(false);
    setStage(next);
    requestAnimationFrame(() => {
      const target = document.getElementById(focusId ?? `${next}-stage-heading`);
      target?.scrollIntoView({ block: "nearest" });
      target?.focus({ preventScroll: true });
    });
  }

  const [preparing, setPreparing] = useState(false);
  async function previewRedaction() {
    if (!logs.trim()) return;
    if (!preview) {
      const version = inputVersion.current;
      setPreparing(true);
      setInputStatus("Preparing local redaction…");
      try {
        const result = await localPython<SourcePreview>("preview", { logs, baseline, notes });
        if (version !== inputVersion.current) return;
        setPreviewHistory([result]);
        setInputStatus("Redaction preview ready.");
      } catch {
        if (version !== inputVersion.current) return;
        setPreviewHistory([fallbackPreview(logs, baseline, notes)]);
        setInputStatus("Used the local browser fallback. Review masks before continuing.");
      } finally {
        setPreparing(false);
      }
    }
    goTo("mask", "redaction-preview");
  }

  function finishMasking() {
    if (!preview) return;
    setReviewedSource(inputVersion.current);
    goTo("draft");
  }

  function focusPreviewButton() {
    requestAnimationFrame(() => {
      previewButton.current?.scrollIntoView({ block: "nearest" });
      previewButton.current?.focus({ preventScroll: true });
    });
  }

  function loadSample(sample: string, label: string, sampleNotes = "") {
    if (!confirmSourceReplacement()) return;
    if (exampleMenu.current) exampleMenu.current.open = false;
    setLogs(sample);
    setBaseline("");
    setNotes(sampleNotes);
    invalidateInputs(`${label} example loaded. Preview redaction to review the masked logs.`);
    focusPreviewButton();
  }

  function writeManually() {
    if (draft !== null || stage !== "draft" || !sourceReviewed) return;
    clearLocalGeneration();
    setDraftError(null);
    updateDraft(manualTemplate);
    setDraftSourceVersion(inputVersion.current);
    setDraftSource("Written manually");
    requestAnimationFrame(() => document.getElementById("issue-draft")?.focus());
  }

  function maskSelection(allMatches: boolean) {
    if (!preview || !previewField.current) return;
    const { selectionStart, selectionEnd } = previewField.current;
    if (selectionStart === selectionEnd) return;

    const selectedText = preview.text.slice(selectionStart, selectionEnd);
    const starts = [selectionStart];
    if (allMatches) {
      starts.length = 0;
      for (let start = preview.text.indexOf(selectedText); start !== -1;
        start = preview.text.indexOf(selectedText, start + selectedText.length)) {
        starts.push(start);
      }
    }

    let cursor = 0;
    function moveOffset(offset: number) {
      let updated = offset;
      for (const start of starts) {
        if (start >= offset) break;
        updated += manualMask.length - Math.min(selectedText.length, offset - start);
      }
      return updated;
    }

    const parts: string[] = [];
    const affectedLines = new Set<number>();
    let line = 0;
    for (const start of starts) {
      const unchanged = preview.text.slice(cursor, start);
      line += unchanged.split("\n").length - 1;
      affectedLines.add(line);
      parts.push(unchanged, manualMask);
      cursor = start + selectedText.length;
    }
    parts.push(preview.text.slice(cursor));

    setMaskedLines(affectedLines);
    setPreviewHistory([...previewHistory, {
      text: parts.join(""),
      logsStart: moveOffset(preview.logsStart),
      logsEnd: moveOffset(preview.logsEnd),
      notesStart: preview.notesStart === null ? null : moveOffset(preview.notesStart),
      baselineRange: preview.baselineRange && {
        start: moveOffset(preview.baselineRange.start),
        end: moveOffset(preview.baselineRange.end),
      },
      maskCount: preview.maskCount + starts.length,
    }]);
    previewField.current.focus({ preventScroll: true });
    previewField.current.setSelectionRange(selectionStart, selectionStart);
    setHasSelection(false);
    invalidateReport(`${starts.length} ${starts.length === 1 ? "match" : "matches"} masked. ${preview.maskCount + starts.length} total.`);
  }

  function undoMask() {
    if (previewHistory.length < 2) return;
    setPreviewHistory(previewHistory.slice(0, -1));
    setMaskedLines(undefined);
    previewField.current?.focus({ preventScroll: true });
    previewField.current?.setSelectionRange(0, 0);
    setHasSelection(false);
    invalidateReport("Last masking action undone.");
  }

  function updateSelection({ currentTarget }: { currentTarget: HTMLTextAreaElement }) {
    setHasSelection(currentTarget.selectionStart !== currentTarget.selectionEnd);
  }

  function jumpToEvidence(line: EvidenceLine) {
    if (!preview) return;
    const start = preview.logsStart + line.start;
    goTo("mask", "redaction-preview");
    requestAnimationFrame(() => {
      const field = previewField.current;
      if (!field) return;
      field.setSelectionRange(start, start + line.text.length);
      setHasSelection(Boolean(line.text));
      field.scrollTop = (preview.text.slice(0, start).split("\n").length - 1) * parseFloat(getComputedStyle(field).lineHeight);
    });
  }

  function markDraftReviewed() {
    if (!sourceReviewed) return;
    setDraftSourceVersion(inputVersion.current);
    requestAnimationFrame(() => moreActions.current?.querySelector("summary")?.focus());
  }

  function chooseFixContext(context: typeof fixContext) {
    setInspection("");
    repairRequest.current++; setFixContext(context);
    setFixResult(null);
    setPrCandidate(null);
    setFixFeedback("");
  }

  async function inspectSource() {
    const source = fixContext === "github" ? githubSource : {path:fixPath.trim(), excerpt:fixExcerpt};
    if (!source) return;
    const request = ++repairRequest.current;
    const result = await localPython<string>("inspect", {logs:previewLogs ?? "", path:source.path, source:source.excerpt})
      .catch(() => "Local source inspection unavailable.");
    if (request === repairRequest.current) setInspection(result);
  }

  async function suggestLocally() {
    const source = fixContext === "github" ? githubSource : { path: fixPath.trim(), excerpt: fixExcerpt };
    if (!draft || !source || !sourceReviewed || draftOutdated || isPolishing) return;
    const version = draftVersion.current;
    const request = ++repairRequest.current;
    setFixFeedback("Checking local evidence and source…");
    setFixResult(null);
    setPrCandidate(null);
    try {
      const suggestion = await localPython<FixSuggestion>("repair", {
        logs: previewLogs ?? "", path: source.path, source: source.excerpt,
      });
      if (version !== draftVersion.current || request !== repairRequest.current) return;
      setFixResult(suggestion);
      if (fixContext === "github" && githubSource && suggestion.patch) {
        setPrCandidate({repository: githubSource.repository, base: githubSource.base, sha: githubSource.sha,
          path: githubSource.path, report: redactLogs(draft), test: suggestion.test, patch: suggestion.patch});
      }
      setFixFeedback("");
    } catch {
      if (version === draftVersion.current && request === repairRequest.current) setFixFeedback("No supported local repair. Review the code context or request model guidance.");
    }
  }

  function openCloudReview(kind: "polish" | "fix", guidance = "") {
    if (stage !== "draft" || !sourceReviewed || draftOutdated ||
        !online || !draft?.trim() || isGenerating || polishInProgress.current) return;
    const github = kind === "fix" && fixContext === "github" ? githubSource ?? undefined : undefined;
    const path = github?.path ?? (fixContext === "paste" ? fixPath.trim() : "");
    if (kind === "fix" && (!canSuggestFix || !validFixPath(path) || (fixContext === "github" && !github))) return;

    const excerpt = github?.excerpt ?? (fixContext === "paste" ? fixExcerpt : "");
    const source = kind === "fix" && excerpt.trim()
      ? { path, excerpt: redactLogs(excerpt).replace(/\r\n?/g, "\n") }
      : undefined;
    reviewTrigger.current = kind === "fix" ? fixTrigger.current : cloudTrigger.current;
    setFixSelection(false);
    setFixMaskHistory([]);
    setCloudReview({
      kind, text: redactLogs(draft + (guidance ? "\n\n" + guidance : "")).replace(/\r\n?/g, "\n"),
      version: draftVersion.current, source, github,
    });
    reviewDialog.current?.showModal();
  }

  function updateFixSelection({ currentTarget }: { currentTarget: HTMLTextAreaElement }) {
    const excerptLength = cloudReview?.source?.excerpt.length ?? 0;
    const { selectionStart, selectionEnd } = currentTarget;
    setFixSelection(selectionStart >= outgoing.length - excerptLength && selectionEnd > selectionStart);
  }

  function maskFixExcerpt(all: boolean) {
    const field = fixReviewField.current;
    const source = cloudReview?.source;
    if (!field || !source) return;
    const offset = outgoing.length - source.excerpt.length;
    const start = field.selectionStart - offset;
    const end = field.selectionEnd - offset;
    if (start < 0 || start === end) return;
    const excerpt = all
      ? source.excerpt.replaceAll(source.excerpt.slice(start, end), () => manualMask)
      : source.excerpt.slice(0, start) + manualMask + source.excerpt.slice(end);
    setFixMaskHistory([...fixMaskHistory, source.excerpt]);
    setCloudReview({ ...cloudReview, source: { ...source, excerpt } });
    setFixSelection(false);
    field.focus();
    field.setSelectionRange(offset + start, offset + start);
  }

  function undoFixMask() {
    const excerpt = fixMaskHistory.at(-1);
    if (!cloudReview?.source || excerpt === undefined) return;
    setCloudReview({ ...cloudReview, source: { ...cloudReview.source, excerpt } });
    setFixMaskHistory(fixMaskHistory.slice(0, -1));
    setFixSelection(false);
    fixReviewField.current?.focus();
    fixReviewField.current?.setSelectionRange(0, 0);
  }

  async function copyFixPatch(patch: string) {
    try {
      await navigator.clipboard.writeText(patch);
      setFixFeedback("Copied patch.");
    } catch {
      setFixFeedback("Clipboard access failed. Select the patch and copy it manually.");
    }
  }

  async function sendCloudReview() {
    if (
      stage !== "draft" || !sourceReviewed || draftOutdated || !navigator.onLine ||
      cloudReview === null ||
      !cloudReview.text.trim() ||
      cloudReview.version !== draftVersion.current ||
      polishInProgress.current
    ) {
      return;
    }

    const { text, version, kind, source, github } = cloudReview;
    const payload = outgoing;
    setCandidate(null);
    polishInProgress.current = true;
    reviewDialog.current?.close();
    setCloudReview(null);
    repairRequest.current++; setCloudTask(kind);
    setFixResult(null);
    setPrCandidate(null);
    setFixFeedback("");
    setPolishError(null);

    try {
      const approval = await localPython<{payload: string; json: boolean; instructions: string} | null>("cloud", {
        kind, approved: payload, version, current: draftVersion.current,
      }).catch(() => null);
      if (!approval || approval.payload !== payload || version !== draftVersion.current) {
        setPolishError("Review and mask the outgoing content again.");
        return;
      }
      const model = await getCloudModel(approval.instructions, approval.json);
      if (version !== draftVersion.current) {
        return;
      }

      const result = await model.generateContent(payload);
      if (version !== draftVersion.current) {
        return;
      }

      if (result.response.inferenceSource !== InferenceSource.IN_CLOUD) {
        setPolishError("The response could not be verified as cloud inference. Your draft is unchanged.");
        return;
      }

      if (kind === "fix") {
        try {
          const textResult = result.response.text();
          const suggestion = await localPython<FixSuggestion>("suggestion", { text: textResult, source });
          if (version !== draftVersion.current) return;
          setFixResult(suggestion);
          if (github && suggestion.patch) {
            setPrCandidate({
              repository: github.repository, base: github.base, sha: github.sha, path: github.path,
              report: text, test: suggestion.test, patch: suggestion.patch,
            });
          }
          requestAnimationFrame(() => fixHeading.current?.focus());
        } catch {
          setPolishError("Gemini returned incomplete fix guidance. Your draft is unchanged. Try again.");
        }
        return;
      }

      const raw = result.response.text();
      const markdown = await localPython<string>("clean", { markdown: raw, source: text, has_notes: Boolean(previewNotes) })
        .catch(() => cleanModelDraft(raw, text, Boolean(previewNotes)));
      if (version !== draftVersion.current) return;
      if (!markdown.trim()) {
        setPolishError("The cloud model returned an empty draft. Review the draft and try again.");
        return;
      }

      setCandidate({ approved: text, markdown, version });
      requestAnimationFrame(() => {
        candidateHeading.current?.scrollIntoView({ block: "start" });
        candidateHeading.current?.focus({ preventScroll: true });
      });
    } catch {
      if (version === draftVersion.current) {
        const failure = kind === "fix" ? "Could not suggest a fix." : "Cloud polishing failed.";
        setPolishError(
          process.env.NODE_ENV === "development" && window.location.hostname === "localhost"
            ? `${failure} Check your connection and the Firebase App Check debug token registered for this browser, then try again.`
            : `${failure} Check your connection and allow reCAPTCHA Enterprise to load, then try again. If the problem persists, check the hosted Firebase App Check configuration.`,
        );
      }
    } finally {
      polishInProgress.current = false;
      setCloudTask(null);
    }
  }

  function publishLocalDraft(markdown: string) {
    if (!/^##[ \t]+Open questions[ \t]*\r?$/im.test(markdown)) {
      setDraftError("The on-device model omitted the Open questions section. Try generating the draft again.");
      return;
    }
    updateDraft(markdown);
    setDraftSourceVersion(inputVersion.current);
    setDraftSource("Generated on-device");
    setLocalDraftGeneration((generation) => generation + 1);
    requestAnimationFrame(() => {
      if (document.activeElement === document.body) document.getElementById("draft-stage-heading")?.focus();
    });
  }

  async function generateDraft() {
    if (stage !== "draft" || !sourceReviewed || !preview || generationInProgress.current || polishInProgress.current) return;
    if (hasUnsavedDraft() && !window.confirm("Generate a new local draft and replace the unsaved report?")) return;

    const run = Symbol();
    const originalDraftVersion = draftVersion.current;
    const isCurrent = () => generationInProgress.current === run && originalDraftVersion === draftVersion.current;
    generationInProgress.current = run;
    setDownloadProgress(undefined);
    setLocalStage("checking");
    setDraftError(null);

    let fallbackDraft: string | undefined;
    let deviceReady = false;
    try {
      const logs = previewLogs ?? "";
      const plan = await localPython<{report?: string; source?: string; instructions?: string; fallback?: string}>("plan", {
        logs, notes: previewNotes, baseline: previewBaseline, include: includeComparison,
      }).catch(() => null);
      if (!isCurrent()) return;
      fallbackDraft = plan?.fallback;
      if (plan?.report) {
        publishLocalDraft(plan.report);
        return;
      }
      if (!("LanguageModel" in globalThis) && plan?.fallback) {
        publishLocalDraft(plan.fallback);
        return;
      }
      if (!("LanguageModel" in globalThis)) {
        setDraftError("Chrome’s on-device model is unavailable in this browser. Write the report manually or try a supported desktop Chrome.");
        return;
      }
      setLocalStage("preparing");
      const model = getGenerativeModel(getOnDeviceAI(), {
        mode: InferenceMode.ONLY_ON_DEVICE,
        onDeviceParams: {
          createOptions: {
            initialPrompts: [
              {
                role: "system",
                content: [{ type: "text", value: plan?.instructions ?? "Use only supplied facts. Return Markdown with a title, ## Observed behavior and ## Open questions." }],
              },
            ],
          },
        },
      });

      await model.initializeDeviceModel((progress) => {
        if (isCurrent()) setDownloadProgress(progress);
      });
      deviceReady = true;
      if (!isCurrent()) {
        return;
      }

      setLocalStage("generating");
      const failingLogs = previewLogs ?? "";
      const source = plan?.source ?? (preview.baselineRange
        ? [
          `Failing logs:\n${failingLogs}`,
          previewNotes && `Reproduction notes:\n${previewNotes}`,
          includeComparison && comparisonPrompt(active ? comparison : compareRuns(previewBaseline ?? "", failingLogs)),
        ].filter(Boolean).join("\n\n")
        : preview.text);
      const result = await model.generateContent(source);
      if (!isCurrent()) {
        return;
      }

      if (result.response.inferenceSource !== InferenceSource.ON_DEVICE) {
        setDraftError("The response could not be verified as on-device inference.");
        return;
      }

      const raw = result.response.text();
      const markdown = await localPython<string | null>("finish", { markdown: raw, logs, notes: previewNotes })
        .catch(() => fallbackDraft ?? cleanModelDraft(raw, logs, Boolean(previewNotes)).trim().replace(
          /^##[ \t]+Open questions[ \t]*\r?$/im, heading => knownReproductionSection(previewNotes) + "\n\n" + heading));
      if (!isCurrent()) return;
      if (!markdown && fallbackDraft) { publishLocalDraft(fallbackDraft); return; }
      if (!markdown) {
        setDraftError("The on-device model returned an empty draft. Try generating it again.");
        return;
      }

      publishLocalDraft(markdown);
    } catch {
      if (isCurrent() && fallbackDraft) { publishLocalDraft(fallbackDraft); return; }
      if (isCurrent()) {
        setDraftError(
          deviceReady
            ? "The on-device model couldn’t generate a draft. Try again or write the report manually."
            : "Chrome’s on-device model is unavailable or couldn’t finish preparing. Use a supported desktop Chrome and connect to Wi-Fi if the model still needs to download.",
        );
      }
    } finally {
      if (generationInProgress.current === run) clearLocalGeneration();
    }
  }

  return (
    <main className="workspace">
      <header className="workspace-header">
        <div className="brand-block">
          <div className="brand">
            <Image src="/icon.svg" alt="" width={38} height={38} unoptimized />
            <h1>Handoff</h1>
          </div>
          <p className="tagline"><strong>The Issue Desk</strong> <span>From raw logs to a shareable issue.</span></p>
        </div>
        <div className="header-tools">
          <button type="button" aria-expanded={!!lab} onClick={() => setLab(lab ? undefined : "/pipeline")}>Resolution lab</button>
          <span className="demo-tag">#BuildHybridAI</span>
          {!online && <span className="offline-label" role="status">Offline</span>}
          <button type="button" aria-expanded={showSaved} aria-controls="workspace-saved-drafts" onClick={() => {
            setShowSaved(!showSaved);
            if (!showSaved) requestAnimationFrame(() => document.getElementById("saved-drafts-heading")?.focus());
          }}>Saved drafts</button>
        </div>
      </header>

      {lab && <section className="flow compact" aria-label="Local verification">
        <p>Reference fixtures only · your logs and patches stay in the desk. GitHub and Greptile are simulated here.</p>
        <iframe key={lab} title="Resolution lab" src={lab} referrerPolicy="no-referrer"
          style={{width:"100%", height:"65vh", border:"1px solid #e1ddd5", borderRadius:14}} />
      </section>}
      <nav className="workflow" aria-label="Report workflow">
        <ol>
          {workflow.map(([key, label], index) => {
            const allowed = key === "logs" || (key === "mask" && preview) || (key === "draft" && sourceReviewed);
            return (
              <li key={key} aria-current={key === stage ? "step" : undefined}>
                <button type="button" disabled={!allowed || key === stage} onClick={() => goTo(key)}>
                  <span className="step-number" aria-hidden="true">{index < currentStage ? "✓" : index + 1}</span>
                  {label}
                </button>
              </li>
            );
          })}
        </ol>
      </nav>

      <section className="panel stage-card" hidden={stage !== "logs"} aria-labelledby="logs-stage-heading">
        <div className="stage-heading">
          <span className="stage-icon" aria-hidden="true">›_</span>
          <div><h2 id="logs-stage-heading" tabIndex={-1}>Add logs</h2>
            <p>Turn a failing run into a clear issue report.</p></div>
        </div>
        <div className="panel-body flow stage-body">
          <div className="input-heading">
            <label htmlFor="logs">Developer logs</label>
            <details ref={exampleMenu} className="disclosure example-menu" onKeyDown={(event) => {
              if (event.key === "Escape" && event.currentTarget.open) {
                event.currentTarget.open = false;
                event.currentTarget.querySelector("summary")?.focus();
              }
            }}>
              <summary className="text-action">Try an example</summary>
              <div className="disclosure-options">
                <button type="button" onClick={() => loadSample(checkoutLogs, "Checkout", checkoutNotes)}>Checkout</button>
                <button type="button" onClick={() => loadSample(csvLogs, "CSV import")}>CSV import</button>
              </div>
            </details>
          </div>
          <textarea id="logs" className="log-input" rows={8} placeholder="Paste request logs here…" value={logs}
            onChange={(event) => {
              setLogs(event.target.value);
              invalidateInputs(preview ? "Logs changed. Preview redaction again." : "");
            }} />
          <LogFileImport sourceVersion={inputVersion} onImport={(text, filename) => {
            if (!confirmSourceReplacement()) return;
            setLogs(text);
            invalidateInputs(`${filename} loaded. Preview redaction before drafting.`);
            goTo("logs", "preview-redaction-action");
          }} />
          <details className="context-panel">
            <summary>Add context</summary>
            <div className="field">
              <label htmlFor="notes">Reproduction notes</label>
              <textarea id="notes" rows={3} placeholder="Enter one action per line." value={notes}
                onChange={(event) => {
                  setNotes(event.target.value);
                  invalidateInputs(preview ? "Notes changed. Preview redaction again." : "");
                }} />
              <label htmlFor="baseline-logs">Baseline logs</label>
              <textarea id="baseline-logs" rows={3} placeholder="Paste logs from a working run." value={baseline}
                onChange={(event) => {
                  setBaseline(event.target.value);
                  invalidateInputs(preview ? "Baseline changed. Preview redaction again." : "");
                }} />
            </div>
          </details>
          <div className="stage-footer">
            <p role="status" className="muted status">{inputStatus}</p>
            <button id="preview-redaction-action" ref={previewButton} className="primary" type="button" disabled={preparing || !logs.trim()} onClick={previewRedaction}>Preview redaction <span aria-hidden="true">→</span></button>
          </div>
        </div>
      </section>

      <section className="panel stage-card" hidden={stage !== "mask"} aria-labelledby="mask-stage-heading">
        <div className="stage-heading">
          <span className="stage-icon amber" aria-hidden="true">▧</span>
          <div><h2 id="mask-stage-heading" tabIndex={-1}>Review &amp; mask</h2>
            <p>Check what will go into your draft.</p></div>
        </div>
        <div className="panel-body flow stage-body">
            {preview && (
              <section className="flow compact" aria-labelledby="preview-heading">
                <div className="preview-heading">
                  <h3 id="preview-heading"><label htmlFor="redaction-preview">Redaction preview</label></h3>
                  <span className="mask-count">Manual masks: {preview.maskCount}</span>
                </div>
                <p id="mask-help" className="muted">Select sensitive text to mask it here or across all exact matches.</p>
                <div className="highlighted-preview">
                  <pre ref={previewHighlights} aria-hidden="true">{preview.text.split("\n").map((line, index) => {
                    const content = line.split(redactionTokens).map((part, token) =>
                      token % 2 ? <mark key={token}>{part}</mark> : part,
                    );
                    return (
                      <Fragment key={index}>
                        {index > 0 && "\n"}
                        {maskedLines?.has(index)
                          ? <span key={previewHistory.length} className="masked-line">{content}</span>
                          : content}
                      </Fragment>
                    );
                  })}</pre>
                  <textarea id="redaction-preview" ref={previewField} rows={Math.min(9, preview.text.split("\n").length)}
                    readOnly wrap="off" value={preview.text} aria-describedby="mask-help"
                    onSelect={updateSelection} onKeyUp={updateSelection} onPointerUp={updateSelection}
                    onScroll={(event) => {
                      if (previewHighlights.current) {
                        previewHighlights.current.scrollTop = event.currentTarget.scrollTop;
                        previewHighlights.current.scrollLeft = event.currentTarget.scrollLeft;
                      }
                    }} />
                </div>
                {(hasSelection || previewHistory.length > 1) && (
                  <div className="actions">
                    {hasSelection && <>
                      <button type="button" onClick={() => maskSelection(false)}>Mask selection</button>
                      <button type="button" onClick={() => maskSelection(true)}>Mask all matches</button>
                    </>}
                    {previewHistory.length > 1 && <button type="button" onClick={undoMask}>Undo</button>}
                  </div>
                )}
                <p role="status" className="muted status">{inputStatus}</p>
                {preview.baselineRange && (
                  <section className="flow baseline-comparison" aria-labelledby="comparison-heading">
                    <h3 id="comparison-heading">Baseline vs. failing logs</h3>
                    {active ? <RunComparison comparison={comparison} /> : <p role="status">Comparing runs locally…</p>}
                    <label className="comparison-option">
                      <input type="checkbox" checked={includeComparison} onChange={(event) => {
                        setIncludeComparison(event.target.checked);
                        invalidateReport(event.target.checked
                          ? "The redacted comparison will be included in the next local draft."
                          : "The comparison will be omitted from the next local draft.");
                      }} />
                      Include comparison in local draft
                    </label>
                  </section>
                )}
              </section>
            )}
          <div className="stage-footer">
            <button type="button" className="text-action" onClick={() => goTo("logs")}>← Back to logs</button>
            <button type="button" className="primary" onClick={finishMasking}>Done masking <span aria-hidden="true">→</span></button>
          </div>
        </div>
      </section>

      <div className="workspace-grid draft-workspace" hidden={stage !== "draft"}>
        <aside className="panel source-summary" aria-labelledby="source-summary-heading">
          <div className="panel-body flow compact">
            <h2 id="source-summary-heading">Redacted source</h2>
            {active?.scenario && <button type="button" onClick={() => {
              setLab("/pipeline?case=" + active.scenario);
              window.scrollTo(0, 0);
            }}>Check {active.scenario} reference regression</button>}
            {active?.analysis && <details><summary>Local incident analysis</summary>
              <pre className="source-preview">{active.analysis}</pre>
            </details>}
            <p className="source-label">✓ Masks reviewed</p>
            <p className="muted">{previewLogs?.split("\n").length ?? 0} log lines · {preview?.maskCount ?? 0} manual {preview?.maskCount === 1 ? "mask" : "masks"}</p>
            <details>
              <summary>View redacted transcript</summary>
              <pre className="source-preview" tabIndex={0}>{preview?.text}</pre>
            </details>
            <button type="button" className="text-action" onClick={() => goTo("mask")}>← Back to masking</button>
          </div>
        </aside>
        <section className="panel issue-panel" aria-labelledby="draft-stage-heading">
          <div className="panel-header">
            <h2 id="draft-stage-heading" tabIndex={-1}>Draft report</h2>
            {draft !== null && <span className="source-label" role="status">{draftSource}</span>}
          </div>
          <div className="panel-body flow">
            {candidate && (
              <section className="flow cloud-candidate cloud-review" aria-labelledby="candidate-heading">
                <h3 id="candidate-heading" ref={candidateHeading} className="cloud-heading" tabIndex={-1}>Cloud suggested edits</h3>
                <div className="actions review-footer">
                  <button type="button" onClick={() => {
                    setCandidate(null);
                    requestAnimationFrame(() => cloudTrigger.current?.focus());
                  }}>{draftSource === "Generated on-device" ? "Keep local draft" : "Keep current draft"}</button>
                  <button className="primary" type="button" onClick={() => {
                    if (candidate.version !== draftVersion.current) return;
                    updateDraft(candidate.markdown);
                    setDraftSource("Polished in cloud");
                    requestAnimationFrame(() => cloudTrigger.current?.focus());
                  }}>Accept polished draft</button>
                </div>
                <ReportDiff approved={candidate.approved} candidate={candidate.markdown} />
              </section>
            )}
            {draft === null && (
              <div className="draft-start flow">
                <div className="desk-illustration" aria-hidden="true">
                  <span className="desk-log-lines" /><span className="desk-arrow" /><span className="desk-issue-page" />
                </div>
                <div><h3>Make an issue from your logs</h3><p className="muted">Generate a draft on this device, then edit it before sharing.</p></div>
                <div className="actions">
                  <button className="primary" type="button" disabled={!sourceReviewed || isGenerating || isPolishing}
                    onClick={generateDraft}>Generate draft locally</button>
                  <button className="text-action" type="button" onClick={writeManually}>Write manually</button>
                </div>
              </div>
            )}
            {draftOutdated && (
              <div className="outdated-notice flow compact" role="status">
                <strong>Draft needs review</strong>
                <p>Your edits are intact. Compare the draft with the updated source and remove sensitive or outdated details before continuing.</p>
                <div className="actions">
                  <button type="button" onClick={markDraftReviewed}>Mark draft reviewed</button>
                  <button type="button" disabled={isGenerating || isPolishing} onClick={generateDraft}>Regenerate locally</button>
                </div>
              </div>
            )}
            {localStage === "checking" && <p className="muted" role="status">Checking incident evidence on this device…</p>}
            {localStage === "preparing" && (
              <div className="flow compact">
                <p className="muted" role="status">
                  Preparing Chrome’s on-device model{downloadProgress === undefined ? "…" : `… ${Math.round(downloadProgress * 100)}%`}
                </p>
                {downloadProgress !== undefined && <progress aria-label="Model download" max={1} value={downloadProgress} />}
              </div>
            )}
            {localStage === "generating" && <p className="muted" role="status">Generating an issue draft on this device…</p>}
            {draftError && <p role="alert">{draftError}</p>}
            {cloudTask && <p className="muted" role="status">{cloudTask === "fix"
              ? "Preparing fix guidance in the cloud…"
              : "Polishing the approved draft in the cloud…"}</p>}
            {polishError && <p role="alert">{polishError}</p>}
            {draft !== null && (
              <div key={localDraftGeneration} className={draftSource === "Generated on-device" ? "report-reveal" : undefined}>
                <MarkdownEditor id="issue-draft" label="Issue draft" markdown={draft} onChange={updateDraft}
                  evidenceIndex={active?.evidence} onJumpToEvidence={jumpToEvidence} actions={(
                    <div className="actions editor-actions">
                      <SaveDraftButton primary reviewRequired={draftOutdated} markdown={draft} onSaved={(text) => {
                        if (sourceVersion === inputVersion.current) savedMarkdown.current = { source: sourceVersion, text };
                        refreshSavedDrafts();
                      }} />
                      <ReportExport markdown={draft} />
                      <details className="disclosure more-actions" ref={moreActions}>
                        <summary className="button">More actions</summary>
                        <div className="disclosure-options">
                          <button type="button" ref={cloudTrigger} disabled={!online || !draft.trim() || isPolishing || isGenerating || draftOutdated}
                            aria-haspopup="dialog" onClick={() => openCloudReview("polish")}>Polish in cloud</button>
                          <button type="button" disabled={!canSuggestFix || draftOutdated} onClick={() => {
                            setFixOpen(true);
                            if (moreActions.current) moreActions.current.open = false;
                            requestAnimationFrame(() => document.getElementById("suggested-fix-heading")?.focus());
                          }}>Suggest a fix</button>
                          <button type="button" disabled={isPolishing || isGenerating} onClick={generateDraft}>Regenerate locally</button>
                        </div>
                      </details>
                    </div>
                  )} />
              </div>
            )}
            {draft !== null && canSuggestFix && fixOpen && !draftOutdated && (
              <section className="flow fix-panel" aria-labelledby="suggested-fix-heading">
                <h3 id="suggested-fix-heading" tabIndex={-1}>Suggest a fix</h3>
                <fieldset className="flow compact fix-context">
                  <legend>Code context</legend>
                  <label><input type="radio" name="fix-context" checked={fixContext === "logs"} disabled={isPolishing} onChange={() => chooseFixContext("logs")} /> Logs only</label>
                  <label><input type="radio" name="fix-context" checked={fixContext === "paste"} disabled={isPolishing} onChange={() => chooseFixContext("paste")} /> Paste a code excerpt</label>
                  <label><input type="radio" name="fix-context" checked={fixContext === "github"} disabled={isPolishing} onChange={() => chooseFixContext("github")} /> GitHub file</label>
                </fieldset>
                <div hidden={fixContext !== "github"}>
                  <GitHubDraftPr logs={previewLogs ?? ""} candidate={prCandidate} source={githubSource} busy={!online || isPolishing || isGenerating}
                    onCorrection={guidance => openCloudReview("fix", guidance)}
                    onSource={(source) => {
                      updateDraft(activeMarkdown.current);
                      repairRequest.current++; setInspection(""); setGithubSource(source);
                    }} />
                </div>
                {fixContext === "paste" && (
                  <div className="field">
                    <label htmlFor="fix-path">Repository-relative file path</label>
                    <input id="fix-path" type="text" value={fixPath} disabled={isPolishing} maxLength={240}
                      aria-invalid={!validFixPath(fixPath.trim())}
                      onChange={(event) => {
                        setInspection(""); repairRequest.current++; setFixPath(event.target.value);
                        setFixResult(null);
                      }} />
                    {!validFixPath(fixPath.trim()) && <p role="alert">Enter a repository-relative path such as src/checkout.ts.</p>}
                    <label htmlFor="fix-excerpt">Source excerpt</label>
                    <textarea id="fix-excerpt" rows={5} value={fixExcerpt} disabled={isPolishing}
                      onChange={(event) => {
                        setInspection(""); repairRequest.current++; setFixExcerpt(event.target.value);
                        setFixResult(null);
                      }} />
                  </div>
                )}
                {fixContext !== "logs" && <button type="button" disabled={isPolishing ||
                  (fixContext === "github" ? !githubSource : !fixExcerpt)} onClick={inspectSource}>Identify affected functions</button>}
                {inspection && <pre className="source-preview">{inspection}</pre>}
                {fixContext !== "logs" && <button type="button" disabled={isGenerating || isPolishing}
                  onClick={suggestLocally}>Check for a local repair</button>}
                {fixFeedback && !fixResult && <p role="status">{fixFeedback}</p>}
                <button type="button" ref={fixTrigger} aria-haspopup="dialog"
                  disabled={!online || isGenerating || isPolishing ||
                    (fixContext === "github" && !githubSource) ||
                    (fixContext === "paste" && (!fixExcerpt.trim() || !validFixPath(fixPath.trim())))}
                  onClick={() => openCloudReview("fix")}>Review fix request</button>
                {fixResult && (
                  <section className="flow compact" aria-labelledby="fix-result-heading">
                    <h4 id="fix-result-heading" ref={fixHeading} tabIndex={-1}>{fixResult.origin} · review required</h4>
                    <dl className="flow compact">
                      {fixSections.map(([key, label]) => (
                        <div key={key}><dt>{label}</dt><dd>{fixResult[key]}</dd></div>
                      ))}
                    </dl>
                    {fixResult.needed && <p className="fix-needed">{fixResult.needed}</p>}
                    {fixResult.patch && (
                      <>
                        <h4 id="fix-patch-heading">Suggested patch against the reviewed excerpt</h4>
                        <pre className="source-preview" tabIndex={0} aria-labelledby="fix-patch-heading">{fixResult.patch}</pre>
                      </>
                    )}
                    <div className="actions">
                      <button type="button" onClick={() => {
                        updateDraft(appendSuggestedFix(draft, fixResult));
                        requestAnimationFrame(() => fixTrigger.current?.focus());
                      }}>Add to report</button>
                      {fixResult.patch && <button type="button" onClick={() => {
                        if (fixResult.patch) void copyFixPatch(fixResult.patch);
                      }}>Copy patch</button>}
                    </div>
                    {fixFeedback && <p role="status">{fixFeedback}</p>}
                  </section>
                )}
              </section>
            )}
          </div>
        </section>
      </div>

      <div id="workspace-saved-drafts" hidden={!showSaved}>
        <SavedDrafts refreshVersion={savedDraftsVersion} onSaved={refreshSavedDrafts} />
      </div>

      {process.env.NODE_ENV === "development" && (
        <details className="diagnostics">
          <summary>Development diagnostics</summary>
          <div className="actions">
            <button type="button" onClick={testCloudAI}>Test cloud AI</button>
            <button type="button" onClick={testLocalAI}>Test local AI</button>
          </div>
        </details>
      )}

      <dialog className="cloud-review" ref={reviewDialog} aria-labelledby="cloud-review-heading" aria-describedby="cloud-review-description"
        onCancel={() => setCloudReview(null)}
        onClose={() => reviewTrigger.current?.focus({ preventScroll: true })}>
        <div className="panel-header">
          <h2 id="cloud-review-heading">Review Markdown before sending</h2>
        </div>
        <div className="panel-body flow review-content">
          <p id="cloud-review-description" className="cloud-heading">To: Gemini in the cloud</p>
          <h3 id="outgoing-markdown">What will be sent</h3>
          {cloudReview?.source ? (
            <textarea ref={fixReviewField} className="source-preview fix-review-field" readOnly rows={12}
              aria-labelledby="outgoing-markdown" value={outgoing}
              onSelect={updateFixSelection} onKeyUp={updateFixSelection} onPointerUp={updateFixSelection} />
          ) : (
            <pre className="source-preview" tabIndex={0} aria-labelledby="outgoing-markdown">{outgoing}</pre>
          )}
        </div>
        <div className="actions review-footer">
          {cloudReview?.source && (
            <>
              <button type="button" disabled={!fixSelection} onClick={() => maskFixExcerpt(false)}>Mask excerpt selection</button>
              <button type="button" disabled={!fixSelection} onClick={() => maskFixExcerpt(true)}>Mask all excerpt matches</button>
              <button type="button" disabled={!fixMaskHistory.length} onClick={undoFixMask}>Undo excerpt mask</button>
            </>
          )}
          <button type="button" autoFocus onClick={() => {
            reviewDialog.current?.close();
            setCloudReview(null);
          }}>Cancel</button>
          <button className="primary" type="button" disabled={!online || !cloudReview?.text.trim()} onClick={sendCloudReview}>Send to cloud</button>
        </div>
      </dialog>
    </main>
  );
}
