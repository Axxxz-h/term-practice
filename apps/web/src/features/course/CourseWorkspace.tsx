"use client";

import { useCallback, useEffect, useState } from "react";
import { AuthPanel } from "./AuthPanel";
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
  const [signedIn, setSignedIn] = useState<boolean | null>(null);
  const [loading, setLoading] = useState(true);
  const [refresh, setRefresh] = useState(0);
  const [selected, setSelected] = useState<Course | null>(null);
  const [selectedCourse, setSelectedCourse] = useState<Course | null>(null);
  const [courseTab, setCourseTab] = useState<"materials" | "blueprint" | "focus" | "exam">("materials");
  const [deletionNotice, setDeletionNotice] = useState("");

  const loadCourses = useCallback(async () => {
    setLoading(true);
    try {
      const response = await fetch(`${apiBase}/api/courses`, { credentials: "include", cache: "no-store" });
      if (response.status === 401) {
        setSignedIn(false);
        setCourses([]);
      } else if (response.ok) {
        const nextCourses = await response.json() as Course[];
        clearDraftsForInactiveCourses(nextCourses.map((course) => course.id));
        setCourses(nextCourses);
        setSignedIn(true);
      }
    } catch {
      setSignedIn(false);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadCourses();
  }, [loadCourses, refresh]);

  useEffect(() => {
    const refreshAfterReconnect = () => void loadCourses();
    window.addEventListener("online", refreshAfterReconnect);
    return () => window.removeEventListener("online", refreshAfterReconnect);
  }, [loadCourses]);

  async function logout() {
    await fetch(`${apiBase}/api/auth/logout`, { method: "POST", credentials: "include" });
    setCourses([]);
    setSignedIn(false);
  }

  if (loading && signedIn === null) return <p role="status">正在加载课程…</p>;
  if (!signedIn) return <AuthPanel onSignedIn={() => setRefresh((value) => value + 1)} />;

  return (
    <section aria-labelledby="courses-heading">
      <header>
        <h2 id="courses-heading">我的课程</h2>
        <button type="button" onClick={logout}>退出登录</button>
      </header>
      <CourseCreateForm onCreated={(course) => setCourses((current) => [course, ...current])} />
      <CourseList courses={courses} onDelete={setSelected} onSelect={setSelectedCourse} />
      {selectedCourse && (
        <div>
          <button type="button" onClick={() => setSelectedCourse(null)}>返回课程</button>
          <nav aria-label="课程工作区">
            <button
              type="button"
              aria-pressed={courseTab === "materials"}
              onClick={() => setCourseTab("materials")}
            >
              材料管理
            </button>
            <button
              type="button"
              aria-pressed={courseTab === "blueprint"}
              onClick={() => setCourseTab("blueprint")}
            >
              考试蓝图
            </button>
            <button
              type="button"
              aria-pressed={courseTab === "focus"}
              onClick={() => setCourseTab("focus")}
            >
              重点确认
            </button>
            <button
              type="button"
              aria-pressed={courseTab === "exam"}
              onClick={() => setCourseTab("exam")}
            >
              生成模拟卷
            </button>
          </nav>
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
      )}
      {deletionNotice && <p role="status">删除请求已受理（{deletionNotice}）。</p>}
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
