import { useEffect, useState } from "react";
import { localPython } from "./local-python";

const titlePattern = /^ {0,3}#[ \t]+(.+)$/m;

export function reportTitle(markdown: string) {
  const title = markdown.match(titlePattern)?.[1];
  return (title ?? markdown.split(/\r?\n/).find((line) => line.trim()))?.trim() || "Untitled draft";
}

export function reportBody(markdown: string) {
  return markdown.replace(titlePattern, "").trim();
}

export type Section = { label:string; present:boolean; range:{start:number; end:number} | null };

export function useSections(markdown?: string | null) {
  const [result, setResult] = useState<{markdown:string; sections:Section[]}>();
  useEffect(() => {
    if (!markdown) return;
    let current = true;
    const timer = window.setTimeout(() => {
      localPython<Section[]>("sections", {markdown}).catch(() => [])
        .then(sections => { if (current) setResult({markdown, sections}); });
    }, 250);
    return () => {current = false; window.clearTimeout(timer);};
  }, [markdown]);
  return markdown && result?.markdown === markdown ? result.sections : undefined;
}
