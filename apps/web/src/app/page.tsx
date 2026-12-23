import { CourseWorkspace } from "../features/course/CourseWorkspace";
import { ApiStatus } from "../features/ui/ApiStatus";
import { BookOpen, HardDrive } from "lucide-react";

export default function Home() {
  return (
    <main className="desk">
      <nav className="topline" aria-label="全局导航">
        <a className="logotype" href="/" aria-label="期末练场首页">
          <span className="app-icon"><BookOpen strokeWidth={2.2} /></span>
          期末练场
        </a>
        <ApiStatus />
      </nav>
      <CourseWorkspace />
      <footer className="desk-footer"><HardDrive size={15}/>个人本地空间<span>·</span>课程与作答记录保存在本机</footer>
    </main>
  );
}
