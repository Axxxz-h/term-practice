const DRAFT_PREFIX = "term-practice:draft:";
const WORKSPACE_PREFIX = "term-practice:";

export function clearWorkspaceLocalState() {
  try {
    const storage = window.sessionStorage;
    const keys = Array.from({ length: storage.length }, (_, index) => storage.key(index))
      .filter((key): key is string => key !== null && key.startsWith(WORKSPACE_PREFIX));
    for (const key of keys) storage.removeItem(key);
  } catch {
    // Session storage may be disabled.
  }
  clearDrafts((key) => key.startsWith(WORKSPACE_PREFIX));
}

export function draftStorageKey(courseId: string, attemptId: string, questionId: string) {
  return `${DRAFT_PREFIX}${encodeURIComponent(courseId)}:${attemptId}:${questionId}`;
}

export function clearDraftsForCourse(courseId: string) {
  clearDrafts((key) => key.startsWith(`${DRAFT_PREFIX}${encodeURIComponent(courseId)}:`));
}

export function clearDraftsForInactiveCourses(activeCourseIds: Iterable<string>) {
  const active = new Set([...activeCourseIds].map((id) => encodeURIComponent(id)));
  clearDrafts((key) => {
    const parts = key.slice(DRAFT_PREFIX.length).split(":");
    // Remove drafts written by earlier builds, which did not record their course.
    return parts.length < 3 || !active.has(parts[0]);
  });
}

function clearDrafts(shouldRemove: (key: string) => boolean) {
  try {
    const storage = window.localStorage;
    const keys = Array.from({ length: storage.length }, (_, index) => storage.key(index))
      .filter((key): key is string => key !== null && key.startsWith(DRAFT_PREFIX));
    for (const key of keys) {
      if (shouldRemove(key)) storage.removeItem(key);
    }
  } catch {
    // Browser storage may be disabled.
  }
}
