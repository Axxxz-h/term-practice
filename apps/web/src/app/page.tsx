import { CourseWorkspace } from "../features/course/CourseWorkspace";

export default async function Home() {
  let connected = false;
  try {
    const response = await fetch(`${process.env.API_BASE_URL ?? "http://localhost:8000"}/health`, { cache: "no-store" });
    connected = response.ok && (await response.json()).status === "ok";
  } catch {
    connected = false;
  }
  return (
    <main>
      <h1>期末练场</h1>
      <p>导入课件，按考试蓝图高效复习。</p>
      <p>{connected ? "API 已连接" : "API 暂不可用"}</p>
      <CourseWorkspace />
    </main>
  );
}
