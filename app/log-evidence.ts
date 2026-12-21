import type { Element, Root } from "hast";

export type EvidenceLine = { number: number; start: number; text: string };

export function linkLogEvidence(evidence: Map<string, EvidenceLine[]>) {
  return () => (tree: Root) => {
    function visit(parent: Root | Element) {
      parent.children = parent.children.flatMap((node): typeof parent.children => {
        if (node.type === "element" && !["a", "button", "pre"].includes(node.tagName)) visit(node);
        if (node.type !== "text") return [node];

        const result: typeof parent.children = [];
        let end = 0;
        for (const match of node.value.matchAll(/\bLine \d+\b|\/[a-zA-Z0-9_~%][a-zA-Z0-9_~%/.:?&=+@#-]*|\b[1-5]\d{2}\b/g)) {
          const token = evidence.has(match[0]) ? match[0] : match[0].replace(/[.?:]+$/, "");
          if (!evidence.has(token)) continue;
          if (match.index && match.index > end) result.push({ type: "text", value: node.value.slice(end, match.index) });
          result.push({
            type: "element",
            tagName: "button",
            properties: { type: "button", dataEvidence: token },
            children: [{ type: "text", value: token }],
          });
          end = (match.index ?? 0) + token.length;
        }
        if (end < node.value.length) result.push({ type: "text", value: node.value.slice(end) });
        return result;
      });
    }

    visit(tree);
  };
}
