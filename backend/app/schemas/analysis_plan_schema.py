"""DuckDB DDL schema definitions for the Analysis Planning domain.

Entities implemented:
    1. AnalysisPlan
    2. PlanStep
    3. PlanStepDependency

Execution order:
    Root domain module (no external table dependencies). Execute before
    ``analysis_run_schema``.
"""

import duckdb

# Approved relationship direction: AnalysisPlan does NOT contain RunID.
# Multiple AnalysisRun records reference AnalysisPlan.PlanID instead.
ANALYSIS_PLAN_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS AnalysisPlan (
    PlanID     VARCHAR   PRIMARY KEY CHECK (length(trim(PlanID)) > 0),
    Status     VARCHAR   NOT NULL CHECK (length(trim(Status)) > 0),
    ApprovedAt TIMESTAMP,
    CreatedAt  TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
""".strip()

# Note: Mutable parent columns (AnalysisPlan.Status, PlanStep.ExecutionOrder) are
# intentionally not secondarily indexed because DuckDB's ART index updates trigger
# foreign-key constraint violations when child rows reference the parent PK.
ANALYSIS_PLAN_INDEXES_SQL: tuple[str, ...] = (
    "CREATE INDEX IF NOT EXISTS idx_analysis_plan_created_at ON AnalysisPlan (CreatedAt);",
)

PLAN_STEP_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS PlanStep (
    StepID         VARCHAR PRIMARY KEY CHECK (length(trim(StepID)) > 0),
    PlanID         VARCHAR NOT NULL REFERENCES AnalysisPlan (PlanID),
    ExecutionOrder INTEGER NOT NULL CHECK (ExecutionOrder >= 0),
    Status         VARCHAR NOT NULL CHECK (length(trim(Status)) > 0),
    Description    VARCHAR,
    StepType       VARCHAR NOT NULL CHECK (length(trim(StepType)) > 0)
);
""".strip()

PLAN_STEP_INDEXES_SQL: tuple[str, ...] = (
    "CREATE INDEX IF NOT EXISTS idx_plan_step_plan_id ON PlanStep (PlanID);",
)

# Composite PK prevents duplicate dependency pairs; CHECK prevents direct self-dependencies.
# Note: Multi-hop cycle detection (e.g., A -> B -> A) and cross-plan step checks
# require application-layer validation and cannot be enforced by table constraints alone.
PLAN_STEP_DEPENDENCY_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS PlanStepDependency (
    StepID          VARCHAR NOT NULL REFERENCES PlanStep (StepID),
    DependsOnStepID VARCHAR NOT NULL REFERENCES PlanStep (StepID),
    PRIMARY KEY (StepID, DependsOnStepID),
    CHECK (StepID <> DependsOnStepID)
);
""".strip()

PLAN_STEP_DEPENDENCY_INDEXES_SQL: tuple[str, ...] = (
    "CREATE INDEX IF NOT EXISTS idx_plan_step_dep_depends_on ON PlanStepDependency (DependsOnStepID);",
)

ANALYSIS_PLAN_SCHEMA_STATEMENTS: tuple[str, ...] = (
    ANALYSIS_PLAN_TABLE_SQL,
    *ANALYSIS_PLAN_INDEXES_SQL,
    PLAN_STEP_TABLE_SQL,
    *PLAN_STEP_INDEXES_SQL,
    PLAN_STEP_DEPENDENCY_TABLE_SQL,
    *PLAN_STEP_DEPENDENCY_INDEXES_SQL,
)


def create_analysis_plan_schema(conn: duckdb.DuckDBPyConnection) -> None:
    """Create AnalysisPlan, PlanStep, and PlanStepDependency tables and indexes in DuckDB."""
    for statement in ANALYSIS_PLAN_SCHEMA_STATEMENTS:
        conn.execute(statement)
