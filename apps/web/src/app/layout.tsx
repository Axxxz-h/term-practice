import type { ReactNode } from "react";
import { GlassEngine } from "../features/ui/GlassEngine";
import "katex/dist/katex.min.css";
import "./globals.css";
import "./alpine.css";

export const metadata = { icons: { icon: "/mark.svg" }, title: "期末练场", description: "导入课件，按考试蓝图高效复习" };

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="zh-CN">
      <body>
        <div className="landscape" aria-hidden="true" />
        <GlassEngine />
        {children}
      </body>
    </html>
  );
}