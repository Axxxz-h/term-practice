"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Sample } from "./Sample";
import { StudyDeck } from "./StudyDeck";
import { Library } from "lucide-react";
import { CourseCreateForm } from "./CourseCreateForm";
import { CourseDeleteDialog } from "./CourseDeleteDialog";
import { CourseList, type Course } from "./CourseList";
import { MaterialWorkspace } from "../materials/MaterialWorkspace";
import { BlueprintEditor } from "../blueprint/BlueprintEditor";
import { FocusReview } from "../focus/FocusReview";
import { ExamSetup } from "../exam/ExamSetup";
import { clearDraftsForCourse, clearDraftsForInactiveCourses } from "../attempt/draftStorage";

const apiBase = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

type CourseTab = "materials" | "blueprint" | "focus" | "exam" | "review" | "recall";

const courseTabs: Array<{ id: CourseTab; index: string; label: string }> = [
  { id: "materials", index: "01", label: "材料管理" },
  { id: "blueprint", index: "02", label: "考试蓝图" },
  { id: "focus", index: "03", label: "重点确认" },
  { id: "exam", index: "04", label: "生成模拟卷" },
  { id: "recall", index: "", label: "快速练习" },
  { id: "review", index: "", label: "错题本" },
];

export function CourseWorkspace() {
  const [courses, setCourses] = useState<Course[]>([]);
  const [loadError, setLoadError] = useState("");
  const [loading, setLoading] = useState(true);
  const [selected, setSelected] = useState<Course | null>(null);
  const [selectedCourse, setSelectedCourse] = useState<Course | null>(null);
  const [courseTab, setCourseTab] = useState<CourseTab>("materials");
  const [deletionNotice, setDeletionNotice] = useState("");
  const [reloadTick, setReloadTick] = useState(0);

  const tabs = useRef<HTMLElement>(null);
  useEffect(() => {
    const nav = tabs.current;
    const tab = nav?.querySelector<HTMLElement>('[aria-current="step"]');
    if (!nav || !tab || typeof ResizeObserver === "undefined") return;
    const place = () => {
      nav.style.setProperty("--tx", tab.offsetLeft + "px");
      nav.style.setProperty("--ty", tab.offsetTop + "px");
      nav.style.setProperty("--tw", tab.offsetWidth + "px");
      nav.style.setProperty("--th", tab.offsetHeight + "px");
    };
    place();
    const observer = new ResizeObserver(place);
    observer.observe(nav);
    observer.observe(tab);
    return () => observer.disconnect();
  }, [courseTab, selectedCourse]);
  const loadCourses = useCallback(async () => {
    setLoading(true);
    try {
      const response = await fetch(`${apiBase}/api/courses`, { credentials: "include", cache: "no-store" });
      if (!response.ok) throw new Error("课程列表读取失败");
      const nextCourses = await response.json() as Course[];
      clearDraftsForInactiveCourses(nextCourses.map((course) => course.id));
      setCourses(nextCourses);
      setLoadError("");
    } catch {
      setLoadError("暂时无法读取课程，请确认后端服务已启动后重试。");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadCourses();
  }, [loadCourses, reloadTick]);

  useEffect(() => {
    const refreshAfterReconnect = () => {
      setReloadTick((value) => value + 1);
    };
    window.addEventListener("online", refreshAfterReconnect);
    return () => window.removeEventListener("online", refreshAfterReconnect);
  }, []);

  function openCourse(course: Course) {
    setSelectedCourse(course);
    window.scrollTo?.(0, 0);
    setCourseTab("materials");
    setDeletionNotice("");
  }

  if (loading && courses.length === 0 && !loadError) {
    return (
      <div className="workspace-skeleton" aria-label="正在加载课程">
        <div className="skeleton-panel" />
        <div className="skeleton-panel is-short" />
        <p role="status" className="sr-only">正在加载课程…</p>
      </div>
    );
  }
  if (loadError && courses.length === 0) {
    return (
      <div className="loading-screen">
        <p role="alert" className="loading-pill is-error">{loadError}</p>
        <button type="button" className="btn-ghost btn-sm" onClick={() => setReloadTick((value) => value + 1)}>
          重新加载
        </button>
      </div>
    );
  }

  return (
    <section aria-labelledby="courses-heading" className="workspace">
      {deletionNotice && (
        <p role="status" className="notice-toast">删除请求已受理（{deletionNotice}），后台会完成清理。</p>
      )}
      {!selectedCourse ? (
        <div className="home-view">
          <Sample />
          <div className="home-grid" id="courses">
            <section className="panel courses-panel lens">
              <header className="section-head">
                <div>
                  <h2 id="courses-heading"><Library size={21}/>我的课程</h2>
                </div>
                <span className="count-badge" aria-label={`共 ${courses.length} 门课程`}>{courses.length} 门</span>
              </header>
              {loadError && <p role="alert" className="inline-error">{loadError}</p>}
              <CourseList courses={courses} onDelete={setSelected} onSelect={openCourse} />
            </section>
            <aside className="panel create-panel lens" aria-label="创建课程">
              <CourseCreateForm onCreated={(course) => setCourses((current) => [course, ...current])} />
            </aside>
          </div>
        </div>
      ) : (
        <div className="course-view">
          <h2 id="courses-heading" className="sr-only">我的课程</h2>
          <div className="workspace-bar panel">
            <button type="button" className="btn-ghost btn-back" onClick={() => setSelectedCourse(null)}>
              <span aria-hidden="true">←</span> 返回课程
            </button>
            <div className="course-title">
              <p className="section-kicker">ACTIVE COURSE</p>
              <h2>{selectedCourse.name}</h2>
            </div>
            <nav ref={tabs} className="tabs" aria-label="课程工作区">
              <span aria-hidden="true" className="tab-lens" />
              {courseTabs.map((tab) => (
                <button
                  key={tab.id}
                  type="button"
                  className="glass-tab"
                  aria-pressed={courseTab === tab.id}
                  aria-current={courseTab === tab.id ? "step" : undefined}
                  onClick={() => { setCourseTab(tab.id); window.scrollTo(0, 0); }}
                >
                  {tab.index && <span className="tab-index" aria-hidden="true">{tab.index}</span>}
                  {tab.label}
                </button>
              ))}
            </nav>
          </div>
          <div className="tab-content" key={`${selectedCourse.id}-${courseTab}`}>
            {courseTab === "materials" ? (
              <MaterialWorkspace course={selectedCourse} />
            ) : courseTab === "blueprint" ? (
              <BlueprintEditor course={selectedCourse} />
            ) : courseTab === "focus" ? (
              <FocusReview course={selectedCourse} />
            ) : courseTab === "review" || courseTab === "recall" ? (
              <StudyDeck course={selectedCourse} mode={courseTab} onMaterials={() => setCourseTab("materials")} />
            ) : (
              <ExamSetup key={selectedCourse.id} course={selectedCourse} />
            )}
          </div>
        </div>
      )}
      {selected && (
        <CourseDeleteDialog
          course={selected}
          onClose={() => setSelected(null)}
          onDeleted={(deletionId) => {
            clearDraftsForCourse(selected.id);
            setCourses((current) => current.filter((course) => course.id !== selected.id));
            if (selectedCourse?.id === selected.id) setSelectedCourse(null);
            setDeletionNotice(deletionId);
          }}
        />
      )}
    </section>
  );
}