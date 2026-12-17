export interface FocusEvidence {
  id: string;
  material_name?: string;
  unit_key?: string;
  location?: Record<string, string | number | string[]>;
  text?: string;
  available: boolean;
}

function locationLabel(location: FocusEvidence["location"]): string {
  if (!location) return "位置待确认";
  if (typeof location.page === "number") return `第 ${location.page} 页`;
  if (typeof location.slide === "number") return `第 ${location.slide} 张幻灯片`;
  if (typeof location.paragraph === "number") return `第 ${location.paragraph} 段`;
  if (Array.isArray(location.heading_path) && location.heading_path.length > 0) {
    return location.heading_path.join(" / ");
  }
  return "文档片段";
}

export function EvidencePanel({ evidence }: { evidence: FocusEvidence[] }) {
  if (evidence.length === 0) {
    return <p role="status">没有可核对的材料出处，该重点保持待确认。</p>;
  }

  return (
    <section aria-label="材料出处">
      <h5>材料出处</h5>
      <ul>
        {evidence.map((item) => (
          <li key={item.id}>
            <strong>
              {item.material_name ?? "课程材料"} · {item.unit_key ?? "未标章节"} · {locationLabel(item.location)}
            </strong>
            {!item.available && (
              <p role="alert">这条出处当前不可用于新卷；历史重点仍保留确认时的材料片段。</p>
            )}
            {item.text ? (
              <details>
                <summary>{item.available ? "查看材料原文" : "查看历史材料片段"}</summary>
                <blockquote>{item.text}</blockquote>
              </details>
            ) : (
              <p>材料片段为空，需重新解析后确认。</p>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}
