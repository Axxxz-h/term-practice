import type { ReactNode } from "react";

export const metadata = { title: "期末练场", description: "导入课件，按考试蓝图高效复习" };

export default function RootLayout({ children }: { children: ReactNode }) {
  return <html lang="zh-CN"><body>{children}</body></html>;
}
