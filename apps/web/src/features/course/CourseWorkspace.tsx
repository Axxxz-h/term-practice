"use client";

import { useCallback, useEffect, useState } from "react";
import { CourseCreateForm } from "./CourseCreateForm";
import { CourseDeleteDialog } from "./CourseDeleteDialog";
import { CourseList, type Course } from "./CourseList";
import { MaterialWorkspace } from "../materials/MaterialWorkspace";
import { BlueprintEditor } from "../blueprint/BlueprintEditor";
import { FocusReview } from "../focus/FocusReview";
import { ExamSetup } from "../exam/ExamSetup";
import { clearDraftsForCourse, clearDraftsForInactiveCourses } from "../attempt/draftStorage";

const apiBase = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

export function CourseWorkspace() {
  const [courses, setCourses] = useState<Course[]>([]);
  const [loadError, setLoadError] = useState("");
  const [loading, setLoading] = useState(true);
  const [selected, setSelected] = useState<Course | null>(null);
  const [selectedCourse, setSelectedCourse] = useState<Course | null>(null);
  const [courseTab, setCourseTab] = useState<"materials" | "blueprint" | "focus" | "exam">("materials");
  const [deletionNotice, setDeletionNotice] = useState("");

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
  }, [loadCourses]);

  useEffect(() => {
    const refreshAfterReconnect = () => void loadCourses();
    window.addEventListener("online", refreshAfterReconnect);
    return () => window.removeEventListener("online", refreshAfterReconnect);
  }, [loadCourses]);

  if (loading && courses.length === 0 && !loadError) {
    return <div className="loading-screen"><p role="status" className="loading-pill">正在加载课程…</p></div>;
  }
  if (loadError && courses.length === 0) {
    return <div className="loading-screen"><p role="alert" className="loading-pill is-error">{loadError}</p></div>;
  }

  return (
    <section aria-labelledby="courses-heading" className="workspace">
      {deletionNotice && <p role="status" className="notice-toast">删除请求已受理（{deletionNotice}）。</p>}
      {!selectedCourse ? (
        <div className="home-view">
          <div className="home-grid">
            <section className="panel courses-panel">
              <header className="section-head">
                <div>
                  <p className="section-kicker">COURSE LIBRARY</p>
                  <h2 id="courses-heading">我的课程</h2>
                </div>
                <span className="count-badge" aria-hidden="true">{courses.length} 门</span>
              </header>
              {loadError && <p role="alert">{loadError}</p>}
              <CourseList courses={courses} onDelete={setSelected} onSelect={setSelectedCourse} />
            </section>
            <aside className="panel create-panel" aria-label="创建课程">
              <CourseCreateForm onCreated={(course) => setCourses((current) => [course, ...current])} />
            </aside>
          </div>
        </div>
      ) : (
        <div className="course-view">
          <h2 id="courses-heading" className="sr-only">我的课程</h2>
          <div className="workspace-bar panel">
            <button type="button" className="btn-ghost" onClick={() => setSelectedCourse(null)}>返回课程</button>
            <div className="course-title">
              <p className="section-kicker">ACTIVE COURSE</p>
              <h2>{selectedCourse.name}</h2>
            </div>
            <nav className="tabs" aria-label="课程工作区">
              <button
                type="button"
                className="glass-tab"
                aria-pressed={courseTab === "materials"}
                onClick={() => setCourseTab("materials")}
              >
                材料管理
              </button>
              <button
                type="button"
                className="glass-tab"
                aria-pressed={courseTab === "blueprint"}
                onClick={() => setCourseTab("blueprint")}
              >
                考试蓝图
              </button>
              <button
                type="button"
                className="glass-tab"
                aria-pressed={courseTab === "focus"}
                onClick={() => setCourseTab("focus")}
              >
                重点确认
              </button>
              <button
                type="button"
                className="glass-tab"
                aria-pressed={courseTab === "exam"}
                onClick={() => setCourseTab("exam")}
              >
                生成模拟卷
              </button>
            </nav>
          </div>
          <div className="tab-content">
            {courseTab === "materials" ? (
              <MaterialWorkspace course={selectedCourse} />
            ) : courseTab === "blueprint" ? (
              <BlueprintEditor course={selectedCourse} />
            ) : courseTab === "focus" ? (
              <FocusReview course={selectedCourse} />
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