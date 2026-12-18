class VectorRepository:
    """Deletion adapter for the optional vector index.

    The current MVP keeps searchable material chunks in PostgreSQL and writes no external
    vectors. This adapter is a no-op until an external vector backend is configured.
    """

    def delete_course(self, course_id: str) -> int:
        del course_id
        return 0
