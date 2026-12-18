import type { ReactNode } from "react";
import { GlassEngine } from "../features/ui/GlassEngine";
import "./globals.css";

export const metadata = { title: "期末练场", description: "导入课件，按考试蓝图高效复习" };

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="zh-CN">
      <body>
        <div className="cosmos" aria-hidden="true">
          <div className="aurora aurora-a" />
          <div className="aurora aurora-b" />
          <div className="aurora aurora-c" />
          <div className="stars stars-far" />
          <div className="stars stars-near" />
          <div className="grid-horizon" />
          <div className="planet" />
          <div className="grain" />
        </div>
        <GlassEngine />
        {children}
      </body>
    </html>
  );
}