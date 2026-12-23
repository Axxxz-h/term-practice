import katex from "katex";

const delimiters = /(\$\$[\s\S]+?\$\$|\\\[[\s\S]+?\\\]|\\\(.+?\\\)|\$[^\n$]+\$)/g;

export function Formula({ text }: { text: string }) {
  return <>{text.split(delimiters).map((part, index) => {
    if (index % 2 === 0 || part.length > 3000) return part;
    const width = part.startsWith("$$") || part.startsWith("\\") ? 2 : 1;
    try {
      const html = katex.renderToString(part.slice(width, -width), {
        displayMode: part.startsWith("$$") || part.startsWith("\\["),
        trust: false, maxExpand: 300, maxSize: 12, throwOnError: true,
      });
      return <span key={index} className="formula" dangerouslySetInnerHTML={{ __html: html }}/>;
    } catch { return part; }
  })}</>;
}
