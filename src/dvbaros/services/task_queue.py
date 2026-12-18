"""Durable, deterministic task selection over the persisted task table."""

from __future__ import annotations

from dvbaros.domain.enums import TaskPriority, TaskStatus
from dvbaros.domain.models import Task
from dvbaros.persistence.repositories import TaskRepository
from dvbaros.services.task_dependencies import TaskDependencyService

_PRIORITY_RANK = {
    TaskPriority.LOW: 0,
    TaskPriority.NORMAL: 1,
    TaskPriority.HIGH: 2,
    TaskPriority.URGENT: 3,
}


class TaskQueue:
    """Select ready tasks without keeping a volatile in-memory queue.

    Ordering is priority (descending), then creation time (ascending), then ID
    (ascending). This is stable across process restarts because the task table
    is the queue.
    """

    def __init__(
        self, tasks: TaskRepository, dependencies: TaskDependencyService
    ) -> None:
        self._tasks = tasks
        self._dependencies = dependencies

    def candidates(self, *, limit: int = 10) -> list[Task]:
        if limit < 0:
            raise ValueError("limit must not be negative")
        ready = [
            task
            for task in self._tasks.list(limit=1000)
            if task.status is TaskStatus.READY
            and self._dependencies.is_ready(task.id)
        ]
        ready.sort(
            key=lambda task: (
                -_PRIORITY_RANK[task.priority],
                task.created_at,
                task.id,
            )
        )
        return ready[:limit]
