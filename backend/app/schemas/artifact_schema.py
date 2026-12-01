"""DuckDB DDL schema definitions for the Analysis Artifacts domain.

Entities implemented:
    1. AnalysisArtifact

Execution order:
    Depends on ``analysis_run_schema`` (AnalysisRun). Execute after ``analysis_run_schema``.
"""

import duckdb

ANALYSIS_ARTIFACT_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS AnalysisArtifact (
    ArtifactID   VARCHAR   PRIMARY KEY CHECK (length(trim(ArtifactID)) > 0),
    RunID        VARCHAR   NOT NULL REFERENCES AnalysisRun (RunID),
    ArtifactType VARCHAR   NOT NULL CHECK (length(trim(ArtifactType)) > 0),
    StorageRef   VARCHAR   NOT NULL CHECK (length(trim(StorageRef)) > 0),
    Description  VARCHAR,
    CreatedAt    TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
""".strip()

ANALYSIS_ARTIFACT_INDEXES_SQL: tuple[str, ...] = (
    "CREATE INDEX IF NOT EXISTS idx_analysis_artifact_run_id ON AnalysisArtifact (RunID);",
    "CREATE INDEX IF NOT EXISTS idx_analysis_artifact_type ON AnalysisArtifact (ArtifactType);",
)

ANALYSIS_ARTIFACT_SCHEMA_STATEMENTS: tuple[str, ...] = (
    ANALYSIS_ARTIFACT_TABLE_SQL,
    *ANALYSIS_ARTIFACT_INDEXES_SQL,
)


def create_artifact_schema(conn: duckdb.DuckDBPyConnection) -> None:
    """Create AnalysisArtifact table and indexes in DuckDB."""
    for statement in ANALYSIS_ARTIFACT_SCHEMA_STATEMENTS:
        conn.execute(statement)
