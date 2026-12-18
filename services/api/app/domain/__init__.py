"""SQLAlchemy domain models.

Importing this package registers every table on ``Base.metadata`` so foreign keys
between modules (for example ``users`` referenced by ``materials``) always resolve,
no matter which entry point (API, worker, scripts, tests) imports a model first.
"""

from app.domain import (  # noqa: F401
    attempt,
    auth,
    blueprint,
    course,
    deletion,
    exam,
    focus,
    material,
    question,
    review_item,
    source_chunk,
)