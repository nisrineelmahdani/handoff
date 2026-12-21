import { useEffect, useState } from "react";
import { localPython } from "./local-python";

export type Report = { title:string; body:string; filename:string; sections:Section[]; canSuggest:boolean };
export type Section = { label:string; present:boolean; updated?:string; range:{start:number; end:number} };

export function useReport(markdown?: string | null) {
  const [result, setResult] = useState<{markdown:string; report?:Report}>();
  useEffect(() => {
    if (!markdown) return;
    let current = true;
    const timer = window.setTimeout(() => {
      localPython<Report>("document", {markdown}).catch(() => ({title:"", body:"", filename:"issue-draft.md", sections:[], canSuggest:false}))
        .then(report => { if (current) setResult({markdown, report}); });
    }, 250);
    return () => {current = false; window.clearTimeout(timer);};
  }, [markdown]);
  return markdown && result?.markdown === markdown ? result.report : undefined;
}
