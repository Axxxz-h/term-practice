"use client";

export interface Course {
  id: string;
  name: string;
  created_at: number;
}

interface CourseListProps {
  courses: Course[];
  onDelete: (course: Course) => void;
  onSelect?: (course: Course) => void;
}

export function CourseList({ courses, onDelete, onSelect }: CourseListProps) {
  if (courses.length === 0) return <p className="empty-state">还没有课程，先创建一门课程。</p>;

  return (
    <ul aria-label="我的课程" className="course-grid">
      {courses.map((course, index) => (
        <li key={course.id} className="course-card">
          <span className="course-orb" aria-hidden="true">{String(index + 1).padStart(2, "0")}</span>
          <div className="course-main">
            <span className="course-name">{course.name}</span>
            <span className="course-sub">本地课程 · 导入课件后按蓝图整理</span>
          </div>
          <div className="course-actions">
            {onSelect && (
              <button type="button" className="btn-primary btn-sm" onClick={() => onSelect(course)}>
                打开材料
              </button>
            )}
            <button type="button" className="btn-danger-ghost" onClick={() => onDelete(course)}>
              删除
            </button>
          </div>
        </li>
      ))}
    </ul>
  );
}