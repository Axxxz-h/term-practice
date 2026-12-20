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
  if (courses.length === 0) {
    return (
      <div className="empty-state course-empty">
        <strong>还没有课程</strong>
        <p>在右侧创建第一门课程，然后导入这一学期用到的多份课件。</p>
      </div>
    );
  }

  return (
    <ul aria-label="我的课程" className="course-grid">
      {courses.map((course, index) => (
        <li key={course.id} className="course-card">
          <span className="course-orb" aria-hidden="true">{String(index + 1).padStart(2, "0")}</span>
          <div className="course-main">
            <span className="course-name">{course.name}</span>
            <span className="course-sub">独立复习空间 · 支持多份 PPT / PDF / Word 组合</span>
          </div>
          <div className="course-actions">
            {onSelect && (
              <button type="button" className="btn-primary btn-sm" onClick={() => onSelect(course)}>
                打开材料
              </button>
            )}
            <button type="button" className="btn-danger-ghost btn-sm" onClick={() => onDelete(course)}>
              删除
            </button>
          </div>
        </li>
      ))}
    </ul>
  );
}