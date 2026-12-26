"use client";

import { createElement, Fragment, useEffect, useLayoutEffect, useRef, useState,
  type ComponentProps, type ReactNode, type ChangeEvent, type MouseEvent } from "react";
import Image from "next/image";
import { infer, testCloudAI, testLocalAI, type Request } from "./model-adapter";
import { LogFileImport } from "./log-file-import";
import { loadDrafts, saveDraft, updatedAtFormat, useOnline } from "./firebase-adapter";
import { MarkdownEditor } from "./markdown-editor";
import { ReportExport } from "./report-export";
import { ReportDiff } from "./report-diff";
import { RunComparison } from "./run-comparison";
import type { Report } from "./report-markdown";
import { redactLogs } from "./redaction";

type Node = string | null | {tag:string; props:Record<string,unknown>; children:Node[]};
type Effect = Request & {path:string; form?:Record<string,string>; delay:number; body:object; identifier:string; record:{title:string;markdown:string}; token:number; id:string; start?:number; end?:number; message:string; contract:string};
type Frame = {selected?:{markdown:string;report:Report}; tree:Node; effects:Effect[]; revision:number; version:number; draft:string; report:Report; token?:number};
type Send = (action:string, value?:unknown) => void;
type Field = HTMLTextAreaElement | HTMLInputElement;

function Transcript({text,lines,revision}: {text:string; lines:number[]; revision:number}) {
  const marked = new Set(lines);
  const tokens = /(\[(?:MANUALLY_REDACTED|INTERNAL_HOST|REDACTED_(?:TOKEN|KEY|EMAIL|IP))\])/g;
  const overlay = useRef<HTMLPreElement>(null);
  const rows = text.split("\n");
  return <div className="highlighted-preview">
    <pre ref={overlay} aria-hidden="true">{rows.map((line,index) => {
      const parts = line.split(tokens).map((part,i) => i%2 ? <mark key={i}>{part}</mark> : part);
      return <Fragment key={index}>{index > 0 && "\n"}{marked.has(index)
        ? <span key={revision} className="masked-line">{parts}</span> : parts}</Fragment>;
    })}</pre>
    <textarea id="redaction-preview" rows={Math.min(9,rows.length)} readOnly wrap="off" value={text}
      aria-describedby="mask-help" onScroll={e => overlay.current?.scrollTo(e.currentTarget.scrollLeft,e.currentTarget.scrollTop)} />
  </div>;
}

function focus(effect:Effect) {
  const node = document.getElementById(effect.id);
  node?.scrollIntoView({block:"nearest"});
  node?.focus({preventScroll:true});
  if (node instanceof HTMLTextAreaElement && effect.start !== undefined) {
    node.setSelectionRange(effect.start,effect.end ?? effect.start);
    node.scrollTop = (node.value.slice(0,effect.start).split("\n").length-1)*parseFloat(getComputedStyle(node).lineHeight);
  }
}

async function execute(effect:Effect, send:Send, current:()=>boolean) {
  const {operation,token,contract} = effect;
  if (operation === "recheck") {
    window.setTimeout(()=>send("recheck",token),effect.delay);
    return;
  }
  if (operation === "remember") {
    try {
      if (effect.identifier) sessionStorage.setItem("handoff.run",effect.identifier);
      else sessionStorage.removeItem("handoff.run");
    } catch { /* Storage may be disabled. Incidents still lists saved runs. */ }
    return;
  }
  if (operation === "pipeline") {
    await new Promise(resolve=>setTimeout(resolve,effect.delay));
    const result = await fetch("/pipeline/"+effect.path, {
      headers:{Accept:"application/json"},cache:"no-store",referrerPolicy:"no-referrer",
      method:effect.form ? "POST" : "GET", signal:AbortSignal.timeout(10000),
      body:effect.form ? new URLSearchParams(effect.form) : undefined
    }).then(r=>r.ok ? r.json() : null).catch(()=>null);
    send("pipeline",{token,result});
    return;
  }
  if (operation === "fixture") {
    const value = await fetch("/pipeline/"+effect.path, {cache:"no-store", signal:AbortSignal.timeout(10000)})
      .then(r=>r.ok ? r.json() : null).catch(()=>null);
    if (current()) send("complete",{token,value});
    return;
  }
  if (operation === "contracts") {
    const data = await fetch("/pipeline/contracts",{cache:"no-store",referrerPolicy:"no-referrer"})
      .then(r=>r.ok ? r.json() : {}).catch(()=>({}));
    return send("contracts",{contract,data});
  }
  if (operation === "load") {
    const items = await loadDrafts().catch(()=>null);
    return send("library-loaded",{token,items});
  }
  if (operation === "save") {
    const {identifier,record} = effect;
    const ok = await saveDraft(identifier,record).then(()=>true,()=>false);
    return send("library-saved",{token,identifier,ok});
  }
  if (!current()) return;
  if (operation === "github") {
    const value = await fetch("/api/github",{method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify(effect.body)}).then(async response=>{
      const data = await response.json();
      return response.ok ? {data} : {status:response.status,error:data.error};
    }).catch(()=>null);
    if (current()) send("complete",{token,value});
    return;
  }
  if (!["confirm","device","cloud"].includes(operation)) return;
  const result = operation === "confirm" ? {value:window.confirm(effect.message)}
    : await infer(effect,current,value=>send("progress",{token,value}));
  if (current()) send("complete",{token,...result});
}

function EmergencyPreview() {
  const [logs,setLogs] = useState("");
  return <main className="workspace"><h1>Handoff</h1>
    <p role="alert">Local Python unavailable. Reload to restore the desk. Basic masking only. Review all sensitive data.</p>
    <label htmlFor="logs">Developer logs</label>
    <textarea id="logs" value={logs} onChange={event=>setLogs(event.target.value)} />
    <textarea readOnly aria-label="Basic redaction preview" value={redactLogs(logs)} />
  </main>;
}

export default function Home() {
  const online = useOnline();
  const worker = useRef<Worker|null>(null);
  const sequence = useRef(0);
  const revision = useRef(0);
  const active = useRef<number|undefined>(undefined);
  const [frame,setFrame] = useState<Frame>();
  const [failed,setFailed] = useState(false);
  const [selection,setSelection] = useState({id:"",start:0,end:0});
  // Echo typing synchronously until the ordered worker acknowledges that edit.
  const [typing,setTyping] = useState<Record<string,{value:string; sequence:number}>>({});
  function send(action:string,value?:unknown) {
    const id = ++sequence.current;
    worker.current?.postMessage({action,value,sequence:id});
    if (["link-number","logs","notes","baseline","path","excerpt","edit","context","comparison","repo-base","repo-path","repo-issue","repo-number","library-filter","library-edit"].includes(action)) {
      setTyping(previous=>({...previous,[action]:{value:String(value),sequence:id}}));
    }
  }

  useEffect(()=>{
    const channel = new Worker("/incident-worker.mjs",{type:"module"});
    worker.current = channel;
    const timer = window.setTimeout(()=>setFailed(true),45000);
    channel.onerror = ()=>setFailed(true);
    channel.onmessage = ({data})=>{
      window.clearTimeout(timer);
      if (!data) return setFailed(true);
      const result:Frame = data.value;
      revision.current = result.revision;
      active.current = result.token;
      setTyping(old=>Object.fromEntries(Object.entries(old).filter(([,entry])=>entry.sequence>data.sequence)));
      setFrame(result);
      for (const effect of result.effects) {
        if (effect.operation === "focus" || effect.operation === "top" || effect.operation === "reveal") continue;
        void execute(effect,send,()=>worker.current === channel && active.current === effect.token);
      }
    };
    let resume;
    try { resume = sessionStorage.getItem("handoff.run"); } catch { /* Private mode */ }
    send("ready",{resume,browserOnly:process.env.NEXT_PUBLIC_BROWSER_ONLY==="1",cloudReady:Boolean(process.env.NEXT_PUBLIC_FIREBASE_APPCHECK_SITE_KEY?.trim())
      || (process.env.NODE_ENV==="development" && location.hostname==="localhost"),online:navigator.onLine,device:"LanguageModel" in globalThis,
      development:process.env.NODE_ENV === "development"});
    function readSelection() {
      const field = document.activeElement;
      if (field instanceof HTMLTextAreaElement && field.readOnly) {
        setSelection({id:field.id,start:field.selectionStart,end:field.selectionEnd});
      }
    }
    document.addEventListener("selectionchange",readSelection);
    return ()=>{
      window.clearTimeout(timer);
      document.removeEventListener("selectionchange",readSelection);
      channel.terminate();
      worker.current = null;
    };
  },[]);
  useEffect(()=>{send("online",online);},[online]);
  useLayoutEffect(()=>{
    const modal = document.querySelector<HTMLDialogElement>("dialog.cloud-review");
    if (modal && !modal.open) modal.showModal();
    for (const effect of frame?.effects ?? []) {
      if (effect.operation === "reveal" && !document.querySelector(".run details[open]")) {
        document.getElementById(effect.id)?.scrollIntoView({block:"center"});
      }
      if (effect.operation === "focus") focus(effect);
      if (effect.operation === "top") window.scrollTo(0,0);
    }
  },[frame]);

  if (failed) return <EmergencyPreview/>;
  if (!frame) return <main className="workspace"><h1>Handoff</h1><p role="status">Preparing local Python…</p></main>;
  const snapshot = frame;
  const markdown = typing.edit?.value ?? frame.draft;
  function draw(node:Node,index=0):ReactNode {
    if (node === null || typeof node === "string") return node;
    const {tag,props,children} = node;
    const {key=index,bind,action,argument,selection:target,boundary,cancel,...attrs} = props;
    const id = String(key);
    switch (tag) {
      case "brand": return <Image key={id} src="/icon.svg" alt="" width={38} height={38} unoptimized/>;
      case "transcript": return <Transcript key={id} {...attrs as ComponentProps<typeof Transcript>}/>;
      case "file": return <LogFileImport key={id} sourceVersion={revision} onImport={(text,filename)=>send("import",{text,filename})}/>;
      case "comparison": return <RunComparison key={id} {...attrs as ComponentProps<typeof RunComparison>}/>;
      case "changes": return <ReportDiff key={id} {...attrs as ComponentProps<typeof ReportDiff>}/>;
      case "timestamp": {
        const date = new Date(Number(attrs.value));
        return <time key={id} dateTime={date.toISOString()}>Updated {updatedAtFormat.format(date)}</time>;
      }
      case "editor":
      case "export": {
        const name = attrs.saved ? "library-edit" : "edit";
        const text = attrs.saved ? typing[name]?.value ?? snapshot.selected!.markdown : markdown;
        const report = typing[name] ? undefined : attrs.saved ? snapshot.selected!.report : snapshot.report;
        if (tag === "export") return <ReportExport key={id} markdown={text} report={report}/>;
        return <MarkdownEditor key={id} id={attrs.saved ? "saved-draft-markdown" : "issue-draft"}
          label={attrs.saved ? "Edit saved draft" : "Issue draft"} markdown={text} sections={report?.sections}
          evidenceIndex={attrs.evidenceIndex as ComponentProps<typeof MarkdownEditor>["evidenceIndex"]}
          onChange={value=>send(name,value)} onJumpToEvidence={line=>send("jump",line)} actions={draw(children[0])}/>;
      }
      case "diagnostics": return <details key={id} className="diagnostics"><summary>Development diagnostics</summary>
        <div className="actions"><button onClick={testCloudAI}>Test cloud AI</button>
        <button onClick={testLocalAI}>Test local AI</button></div></details>;
    }
    if (tag === "dialog") attrs.onCancel=(e:React.SyntheticEvent)=>{e.preventDefault();send(String(cancel ?? "dismiss"));};
    if (tag === "details") attrs.onKeyDown=(e:React.KeyboardEvent<HTMLDetailsElement>)=>{
      if (e.key === "Escape") {
        e.currentTarget.open=false;
        e.currentTarget.querySelector("summary")?.focus();
      }
    };
    if (typeof bind === "string") {
      if (typing[bind]) {
        if (attrs.type === "radio") attrs.checked=typing[bind].value === attrs.value;
        else if (attrs.type === "checkbox") attrs.checked=typing[bind].value === "true";
        else attrs.value=typing[bind].value;
      }
      attrs.onChange=({currentTarget:field}:ChangeEvent<Field>)=>send(bind,field.type==="checkbox"
        ? (field as HTMLInputElement).checked : field.value);
    }
    if (typeof action === "string") {
      if (target && (selection.id !== target || selection.start === selection.end || selection.start < Number(boundary ?? 0))) {
        if (boundary === undefined) return null;
        attrs.disabled=true;
      }
      if (action === "library-open") attrs.onFocus=(e:React.FocusEvent<HTMLButtonElement>)=>e.currentTarget.scrollIntoView({block:"nearest"});
      attrs.onClick=(event:MouseEvent<HTMLButtonElement>)=>{
        const menu = event.currentTarget.closest<HTMLDetailsElement>("details.disclosure");
        if (menu) menu.open=false;
        if (action === "copy") {
          void navigator.clipboard.writeText(String(argument)).then(()=>send("copied",true),()=>send("copied",false));
        } else if (target) {
          send(action,{...argument as object,start:selection.start,end:selection.end});
          setSelection({id:"",start:0,end:0});
        } else send(action,argument);
      };
    }
    return createElement(tag,{...attrs,key:id},...children.map(draw));
  }
  return draw(frame.tree);
}
