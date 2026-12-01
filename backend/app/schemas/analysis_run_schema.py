"""DuckDB DDL schema definitions for the Analysis Execution domain.

Entities implemented:
    1. AnalysisRun
    2. AnalysisRunInput

Execution order:
    Depends on ``analysis_plan_schema`` (AnalysisPlan) and ``dataset_schema`` (Dataset).
    Execute after both, and before ``artifact_schema``.
"""

import duckdb

# One AnalysisPlan can have zero or multiple AnalysisRuns via PlanID (FK).
ANALYSIS_RUN_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS AnalysisRun (
    RunID        VARCHAR   PRIMARY KEY CHECK (length(trim(RunID)) > 0),
    PlanID       VARCHAR   NOT NULL REFERENCES AnalysisPlan (PlanID),
    Status       VARCHAR   NOT NULL CHECK (length(trim(Status)) > 0),
    ErrorSummary VARCHAR,
    StartedAt    TIMESTAMP,
    CompletedAt  TIMESTAMP,
    CHECK (CompletedAt IS NULL OR StartedAt IS NULL OR CompletedAt >= StartedAt)
);
""".strip()

# Note: Mutable parent columns (Status, StartedAt) are intentionally not secondarily
# indexed because DuckDB's ART index updates trigger foreign-key constraint violations
# when AnalysisRunInput or AnalysisArtifact rows reference the run.
ANALYSIS_RUN_INDEXES_SQL: tuple[str, ...] = (
    "CREATE INDEX IF NOT EXISTS idx_analysis_run_plan_id ON AnalysisRun (PlanID);",
)

# Associative entity connecting AnalysisRun and Dataset.
# Composite PK (RunID, DatasetID) enforces one role per Dataset within a single AnalysisRun.
ANALYSIS_RUN_INPUT_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS AnalysisRunInput (
    RunID     VARCHAR NOT NULL REFERENCES AnalysisRun (RunID),
    DatasetID VARCHAR NOT NULL REFERENCES Dataset (DatasetID),
    Role      VARCHAR NOT NULL CHECK (length(trim(Role)) > 0),
    PRIMARY KEY (RunID, DatasetID)
);
""".strip()

ANALYSIS_RUN_INPUT_INDEXES_SQL: tuple[str, ...] = (
    "CREATE INDEX IF NOT EXISTS idx_analysis_run_input_dataset_id ON AnalysisRunInput (DatasetID);",
)

ANALYSIS_RUN_SCHEMA_STATEMENTS: tuple[str, ...] = (
    ANALYSIS_RUN_TABLE_SQL,
    *ANALYSIS_RUN_INDEXES_SQL,
    ANALYSIS_RUN_INPUT_TABLE_SQL,
    *ANALYSIS_RUN_INPUT_INDEXES_SQL,
)


def create_analysis_run_schema(conn: duckdb.DuckDBPyConnection) -> None:
    """Create AnalysisRun and AnalysisRunInput tables and indexes in DuckDB."""
    for statement in ANALYSIS_RUN_SCHEMA_STATEMENTS:
        conn.execute(statement)
