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
  if (courses.length === 0) return <p>还没有课程，先创建一门课程。</p>;

  return (
    <ul aria-label="我的课程">
      {courses.map((course) => (
        <li key={course.id}>
          <span>{course.name}</span>
          {onSelect && (
            <button type="button" onClick={() => onSelect(course)}>
              打开材料
            </button>
          )}
          <button type="button" onClick={() => onDelete(course)}>
            删除
          </button>
        </li>
      ))}
    </ul>
  );
}
