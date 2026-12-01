"""Service Layer for AnalysisPlan, PlanStep, and PlanStepDependency workflows."""

from collections import defaultdict
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from typing import Any
import uuid

from app.database.connection import DatabaseConstraintError, DatabaseError
from app.repositories.analysis_plan_repository import AnalysisPlanRepository
from app.repositories.analysis_run_repository import AnalysisRunRepository
from app.services.exceptions import (
    ConflictError,
    ResourceNotFoundError,
    ServiceError,
    ValidationError,
    require_non_empty,
)

_UNSET: Any = object()
_require_non_empty = require_non_empty


def _has_dependency_cycle(
    edges: Sequence[tuple[str, str]],
    candidate_step_id: str,
    candidate_depends_on_id: str,
) -> bool:
    """Return True if adding (candidate_step_id -> candidate_depends_on_id) introduces a cycle.

    Because ``step_id`` depends on ``depends_on_step_id``, a cycle exists if
    ``candidate_step_id`` can reach ``candidate_depends_on_id`` in the existing
    prerequisite direction (``depends_on -> dependent``) or equivalently if
    ``candidate_depends_on_id`` can already reach ``candidate_step_id`` following
    ``step -> depends_on`` edges.
    """
    adj: dict[str, list[str]] = defaultdict(list)
    for src, dst in edges:
        adj[src].append(dst)

    visited: set[str] = set()
    stack: list[str] = [candidate_depends_on_id]
    while stack:
        current = stack.pop()
        if current == candidate_step_id:
            return True
        if current in visited:
            continue
        visited.add(current)
        stack.extend(adj.get(current, ()))
    return False


class AnalysisPlanService:
    """Business workflows for AnalysisPlans, PlanSteps, and PlanStepDependencies."""

    def __init__(
        self,
        plan_repo: AnalysisPlanRepository | None = None,
        run_repo: AnalysisRunRepository | None = None,
    ) -> None:
        self._plan_repo = plan_repo if plan_repo is not None else AnalysisPlanRepository()
        self._run_repo = run_repo if run_repo is not None else AnalysisRunRepository()

    # ------------------------------------------------------------------
    # AnalysisPlan workflows
    # ------------------------------------------------------------------

    def create_plan(
        self,
        status: str = "draft",
        *,
        plan_id: str | None = None,
        approved_at: datetime | None = None,
    ) -> dict[str, Any]:
        """Create a new AnalysisPlan."""
        clean_status = _require_non_empty(status, "Status")
        resolved_plan_id = _require_non_empty(plan_id, "PlanID") if plan_id is not None else str(uuid.uuid4())
        try:
            return self._plan_repo.create_plan(
                resolved_plan_id,
                clean_status,
                approved_at=approved_at,
            )
        except DatabaseConstraintError as exc:
            raise ConflictError(f"AnalysisPlan '{resolved_plan_id}' already exists.") from exc
        except DatabaseError as exc:
            raise ServiceError("Failed to create analysis plan.") from exc

    def create_plan_with_steps(
        self,
        steps: Sequence[Mapping[str, Any]],
        dependencies: Sequence[tuple[str, str]] = (),
        *,
        plan_id: str | None = None,
        status: str = "draft",
        approved_at: datetime | None = None,
    ) -> dict[str, Any]:
        """Atomically create an AnalysisPlan, its PlanSteps, and validated dependencies."""
        clean_status = _require_non_empty(status, "Status")
        resolved_plan_id = _require_non_empty(plan_id, "PlanID") if plan_id is not None else str(uuid.uuid4())

        normalized_steps: list[dict[str, Any]] = []
        step_ids: set[str] = set()
        for idx, raw_step in enumerate(steps):
            raw_id = raw_step.get("step_id")
            sid = _require_non_empty(raw_id, f"steps[{idx}].step_id") if raw_id is not None else str(uuid.uuid4())
            if sid in step_ids:
                raise ConflictError(f"Duplicate StepID '{sid}' in plan steps.")
            step_ids.add(sid)

            execution_order = raw_step.get("execution_order")
            if execution_order is None or not isinstance(execution_order, int) or execution_order < 0:
                raise ValidationError(f"steps[{idx}].execution_order must be a non-negative integer.")

            step_status = _require_non_empty(raw_step.get("status", "pending"), f"steps[{idx}].status")
            step_type = _require_non_empty(raw_step.get("step_type"), f"steps[{idx}].step_type")
            normalized_steps.append(
                {
                    "step_id": sid,
                    "execution_order": execution_order,
                    "status": step_status,
                    "step_type": step_type,
                    "description": raw_step.get("description"),
                }
            )

        normalized_deps: list[tuple[str, str]] = []
        seen_pairs: set[tuple[str, str]] = set()
        for raw_step_id, raw_depends_on_id in dependencies:
            sid = _require_non_empty(raw_step_id, "StepID")
            dep_id = _require_non_empty(raw_depends_on_id, "DependsOnStepID")
            if sid == dep_id:
                raise ValidationError("A PlanStep cannot depend on itself.")
            if sid not in step_ids or dep_id not in step_ids:
                raise ValidationError(
                    "All PlanStepDependency references must belong to the created plan's steps."
                )
            pair = (sid, dep_id)
            if pair in seen_pairs:
                raise ConflictError(f"Duplicate dependency pair ({sid}, {dep_id}).")
            if _has_dependency_cycle(normalized_deps, sid, dep_id):
                raise ValidationError(
                    f"Adding dependency ({sid} -> {dep_id}) introduces a dependency cycle."
                )
            seen_pairs.add(pair)
            normalized_deps.append(pair)

        try:
            return self._plan_repo.create_plan_with_steps(
                resolved_plan_id,
                clean_status,
                normalized_steps,
                normalized_deps,
                approved_at=approved_at,
            )
        except DatabaseConstraintError as exc:
            raise ConflictError(f"AnalysisPlan '{resolved_plan_id}' conflicts with existing records.") from exc
        except DatabaseError as exc:
            raise ServiceError("Failed to create analysis plan with steps.") from exc

    def get_plan(self, plan_id: str) -> dict[str, Any]:
        """Retrieve an AnalysisPlan by PlanID or raise ResourceNotFoundError."""
        clean_id = _require_non_empty(plan_id, "PlanID")
        plan = self._plan_repo.get_plan_by_id(clean_id)
        if plan is None:
            raise ResourceNotFoundError(f"AnalysisPlan '{clean_id}' was not found.")
        return plan

    def get_plan_details(self, plan_id: str) -> dict[str, Any]:
        """Retrieve an AnalysisPlan along with its steps and step dependencies."""
        plan = self.get_plan(plan_id)
        clean_id = plan["PlanID"]
        return {
            "plan": plan,
            "steps": self._plan_repo.list_steps_by_plan(clean_id),
            "dependencies": self._plan_repo.list_dependencies_by_plan(clean_id),
        }

    def list_plans(
        self,
        *,
        status: str | None = None,
        limit: int | None = None,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """List AnalysisPlans with optional Status filter and pagination."""
        clean_status = _require_non_empty(status, "Status") if status is not None else None
        if limit is not None and limit < 1:
            raise ValidationError("limit must be at least 1.")
        if offset < 0:
            raise ValidationError("offset must be non-negative.")
        return self._plan_repo.list_plans(status=clean_status, limit=limit, offset=offset)

    def update_plan(
        self,
        plan_id: str,
        *,
        status: str | None = None,
        approved_at: Any = _UNSET,
    ) -> dict[str, Any]:
        """Update persisted attributes of an existing AnalysisPlan."""
        clean_id = _require_non_empty(plan_id, "PlanID")
        clean_status = _require_non_empty(status, "Status") if status is not None else None
        update_kwargs: dict[str, Any] = {"status": clean_status}
        if approved_at is not _UNSET:
            update_kwargs["approved_at"] = approved_at
        updated = self._plan_repo.update_plan(clean_id, **update_kwargs)
        if updated is None:
            raise ResourceNotFoundError(f"AnalysisPlan '{clean_id}' was not found.")
        return updated

    def approve_plan(
        self,
        plan_id: str,
        *,
        approved_at: datetime | None = None,
    ) -> dict[str, Any]:
        """Mark an AnalysisPlan as approved with an approval timestamp."""
        timestamp = approved_at or datetime.now(timezone.utc).replace(tzinfo=None)
        return self.update_plan(plan_id, status="approved", approved_at=timestamp)

    def delete_plan(self, plan_id: str) -> None:
        """Delete an AnalysisPlan only when no PlanSteps or AnalysisRuns reference it."""
        clean_id = _require_non_empty(plan_id, "PlanID")
        self.get_plan(clean_id)

        if self._plan_repo.list_steps_by_plan(clean_id):
            raise ConflictError(
                f"AnalysisPlan '{clean_id}' cannot be deleted while PlanStep records exist."
            )
        if self._run_repo.list_runs_by_plan(clean_id):
            raise ConflictError(
                f"AnalysisPlan '{clean_id}' cannot be deleted while AnalysisRun records exist."
            )

        try:
            deleted = self._plan_repo.delete_plan(clean_id)
        except DatabaseConstraintError as exc:
            raise ConflictError(
                f"AnalysisPlan '{clean_id}' cannot be deleted because it is still referenced."
            ) from exc
        if not deleted:
            raise ResourceNotFoundError(f"AnalysisPlan '{clean_id}' was not found.")

    # ------------------------------------------------------------------
    # PlanStep workflows
    # ------------------------------------------------------------------

    def add_step(
        self,
        plan_id: str,
        execution_order: int,
        status: str,
        step_type: str,
        description: str | None = None,
        *,
        step_id: str | None = None,
    ) -> dict[str, Any]:
        """Add a PlanStep to an existing AnalysisPlan."""
        clean_plan_id = _require_non_empty(plan_id, "PlanID")
        self.get_plan(clean_plan_id)

        if not isinstance(execution_order, int) or execution_order < 0:
            raise ValidationError("ExecutionOrder must be a non-negative integer.")
        clean_status = _require_non_empty(status, "Status")
        clean_step_type = _require_non_empty(step_type, "StepType")
        resolved_step_id = _require_non_empty(step_id, "StepID") if step_id is not None else str(uuid.uuid4())

        try:
            return self._plan_repo.create_step(
                resolved_step_id,
                clean_plan_id,
                execution_order,
                clean_status,
                clean_step_type,
                description=description,
            )
        except DatabaseConstraintError as exc:
            raise ConflictError(f"PlanStep '{resolved_step_id}' already exists.") from exc
        except DatabaseError as exc:
            raise ServiceError("Failed to create plan step.") from exc

    def get_step(self, step_id: str) -> dict[str, Any]:
        """Retrieve a PlanStep by StepID or raise ResourceNotFoundError."""
        clean_id = _require_non_empty(step_id, "StepID")
        step = self._plan_repo.get_step_by_id(clean_id)
        if step is None:
            raise ResourceNotFoundError(f"PlanStep '{clean_id}' was not found.")
        return step

    def list_steps(self, plan_id: str) -> list[dict[str, Any]]:
        """List all PlanSteps belonging to an existing AnalysisPlan."""
        clean_plan_id = _require_non_empty(plan_id, "PlanID")
        self.get_plan(clean_plan_id)
        return self._plan_repo.list_steps_by_plan(clean_plan_id)

    def update_step(
        self,
        step_id: str,
        *,
        execution_order: int | None = None,
        status: str | None = None,
        description: Any = _UNSET,
        step_type: str | None = None,
    ) -> dict[str, Any]:
        """Update mutable attributes of an existing PlanStep."""
        clean_id = _require_non_empty(step_id, "StepID")
        if execution_order is not None and (not isinstance(execution_order, int) or execution_order < 0):
            raise ValidationError("ExecutionOrder must be a non-negative integer.")
        clean_status = _require_non_empty(status, "Status") if status is not None else None
        clean_type = _require_non_empty(step_type, "StepType") if step_type is not None else None

        update_kwargs: dict[str, Any] = {
            "execution_order": execution_order,
            "status": clean_status,
            "step_type": clean_type,
        }
        if description is not _UNSET:
            update_kwargs["description"] = description
        updated = self._plan_repo.update_step(clean_id, **update_kwargs)
        if updated is None:
            raise ResourceNotFoundError(f"PlanStep '{clean_id}' was not found.")
        return updated

    def delete_step(self, step_id: str) -> None:
        """Delete a PlanStep only when no PlanStepDependency records reference it."""
        clean_id = _require_non_empty(step_id, "StepID")
        self.get_step(clean_id)

        if self._plan_repo.list_dependencies_for_step(clean_id) or self._plan_repo.list_dependents_of_step(clean_id):
            raise ConflictError(
                f"PlanStep '{clean_id}' cannot be deleted while PlanStepDependency edges reference it."
            )

        try:
            deleted = self._plan_repo.delete_step(clean_id)
        except DatabaseConstraintError as exc:
            raise ConflictError(
                f"PlanStep '{clean_id}' cannot be deleted because it is still referenced."
            ) from exc
        if not deleted:
            raise ResourceNotFoundError(f"PlanStep '{clean_id}' was not found.")

    # ------------------------------------------------------------------
    # PlanStepDependency workflows
    # ------------------------------------------------------------------

    def add_step_dependency(self, step_id: str, depends_on_step_id: str) -> dict[str, Any]:
        """Validate and create a prerequisite dependency between two steps of the same plan."""
        clean_step_id = _require_non_empty(step_id, "StepID")
        clean_depends_on_id = _require_non_empty(depends_on_step_id, "DependsOnStepID")

        if clean_step_id == clean_depends_on_id:
            raise ValidationError("A PlanStep cannot depend on itself.")

        step = self.get_step(clean_step_id)
        prerequisite = self.get_step(clean_depends_on_id)

        if step["PlanID"] != prerequisite["PlanID"]:
            raise ValidationError(
                "PlanStepDependency cannot link steps belonging to different AnalysisPlans."
            )

        if self._plan_repo.get_step_dependency(clean_step_id, clean_depends_on_id) is not None:
            raise ConflictError(
                f"Dependency ({clean_step_id}, {clean_depends_on_id}) already exists."
            )

        existing_edges = [
            (edge["StepID"], edge["DependsOnStepID"])
            for edge in self._plan_repo.list_dependencies_by_plan(step["PlanID"])
        ]
        if _has_dependency_cycle(existing_edges, clean_step_id, clean_depends_on_id):
            raise ValidationError(
                f"Adding dependency ({clean_step_id} -> {clean_depends_on_id}) introduces a dependency cycle."
            )

        try:
            return self._plan_repo.add_step_dependency(clean_step_id, clean_depends_on_id)
        except DatabaseConstraintError as exc:
            raise ConflictError(
                f"Dependency ({clean_step_id}, {clean_depends_on_id}) violates schema constraints."
            ) from exc
        except DatabaseError as exc:
            raise ServiceError("Failed to add plan step dependency.") from exc

    def list_step_dependencies(self, step_id: str) -> list[dict[str, Any]]:
        """List all prerequisite dependencies for an existing PlanStep."""
        clean_id = _require_non_empty(step_id, "StepID")
        self.get_step(clean_id)
        return self._plan_repo.list_dependencies_for_step(clean_id)

    def list_step_dependents(self, depends_on_step_id: str) -> list[dict[str, Any]]:
        """List all PlanStepDependency edges where the given step is a prerequisite."""
        clean_id = _require_non_empty(depends_on_step_id, "DependsOnStepID")
        self.get_step(clean_id)
        return self._plan_repo.list_dependents_of_step(clean_id)

    def list_plan_dependencies(self, plan_id: str) -> list[dict[str, Any]]:
        """List all PlanStepDependency edges for an existing AnalysisPlan."""
        clean_plan_id = _require_non_empty(plan_id, "PlanID")
        self.get_plan(clean_plan_id)
        return self._plan_repo.list_dependencies_by_plan(clean_plan_id)

    def remove_step_dependency(self, step_id: str, depends_on_step_id: str) -> None:
        """Remove an existing prerequisite dependency edge between two steps."""
        clean_step_id = _require_non_empty(step_id, "StepID")
        clean_depends_on_id = _require_non_empty(depends_on_step_id, "DependsOnStepID")
        removed = self._plan_repo.remove_step_dependency(clean_step_id, clean_depends_on_id)
        if not removed:
            raise ResourceNotFoundError(
                f"Dependency ({clean_step_id}, {clean_depends_on_id}) was not found."
            )
