import { Fragment } from "react";

type MarkdownPreviewProps = {
  markdown: string;
};

function renderInline(text: string) {
  const parts = text.split(/(`[^`]+`|\*\*[^*]+\*\*)/g);
  return parts.map((part, idx) => {
    if (part.startsWith("`") && part.endsWith("`") && part.length >= 2) {
      return <code key={idx} className="md-inline-code">{part.slice(1, -1)}</code>;
    }
    if (part.startsWith("**") && part.endsWith("**") && part.length >= 4) {
      return <strong key={idx}>{part.slice(2, -2)}</strong>;
    }
    return <Fragment key={idx}>{part}</Fragment>;
  });
}

export function MarkdownPreview({ markdown }: MarkdownPreviewProps) {
  const lines = markdown.split(/\r?\n/);
  const blocks: Array<{ type: "h1" | "h2" | "h3" | "ul" | "code" | "p"; content: string[] }> = [];
  let inCode = false;
  let codeLines: string[] = [];

  for (const line of lines) {
    if (line.trim().startsWith("```")) {
      if (inCode) {
        blocks.push({ type: "code", content: codeLines });
        codeLines = [];
        inCode = false;
      } else {
        inCode = true;
      }
      continue;
    }
    if (inCode) {
      codeLines.push(line);
      continue;
    }
    if (line.startsWith("### ")) {
      blocks.push({ type: "h3", content: [line.slice(4)] });
    } else if (line.startsWith("## ")) {
      blocks.push({ type: "h2", content: [line.slice(3)] });
    } else if (line.startsWith("# ")) {
      blocks.push({ type: "h1", content: [line.slice(2)] });
    } else if (/^\s*[-*]\s+/.test(line)) {
      const item = line.replace(/^\s*[-*]\s+/, "");
      const prev = blocks[blocks.length - 1];
      if (prev && prev.type === "ul") {
        prev.content.push(item);
      } else {
        blocks.push({ type: "ul", content: [item] });
      }
    } else if (line.trim()) {
      blocks.push({ type: "p", content: [line] });
    }
  }
  if (inCode && codeLines.length > 0) {
    blocks.push({ type: "code", content: codeLines });
  }

  return (
    <div className="md-preview">
      {blocks.map((block, index) => {
        if (block.type === "h1") return <h1 key={index}>{renderInline(block.content[0])}</h1>;
        if (block.type === "h2") return <h2 key={index}>{renderInline(block.content[0])}</h2>;
        if (block.type === "h3") return <h3 key={index}>{renderInline(block.content[0])}</h3>;
        if (block.type === "code") {
          return (
            <pre key={index} className="code-block">
              {block.content.join("\n")}
            </pre>
          );
        }
        if (block.type === "ul") {
          return (
            <ul key={index}>
              {block.content.map((item, i) => (
                <li key={i}>{renderInline(item)}</li>
              ))}
            </ul>
          );
        }
        return <p key={index}>{renderInline(block.content[0])}</p>;
      })}
    </div>
  );
}
