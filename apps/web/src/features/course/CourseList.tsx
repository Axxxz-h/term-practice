"use client";

import { Layers, Trash2 } from "lucide-react";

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
        <Layers size={32} strokeWidth={1.5}/><strong>还没有课程</strong>
        <p>创建第一门课程，开始整理课件吧。</p>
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
            <span className="course-sub">{new Date(course.created_at * 1000).toLocaleDateString("zh-CN")} 创建</span>
          </div>
          <div className="course-actions">
            {onSelect && (
              <button type="button" className="btn-primary btn-sm" onClick={() => onSelect(course)}>
                打开材料
              </button>
            )}
            <button type="button" className="btn-danger-ghost btn-sm" aria-label="删除" title="删除课程" onClick={() => onDelete(course)}>
              <Trash2 size={16}/>
            </button>
          </div>
        </li>
      ))}
    </ul>
  );
}