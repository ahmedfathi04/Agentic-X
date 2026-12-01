"""DuckDB DDL schema definitions for the Dataset domain.

Entities implemented:
    1. Dataset
    2. DatasetFile
    3. DatasetProfile

Execution order:
    Root domain module (no external table dependencies). Execute before
    ``analysis_run_schema``.
"""

import duckdb

DATASET_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS Dataset (
    DatasetID   VARCHAR   PRIMARY KEY CHECK (length(trim(DatasetID)) > 0),
    Name        VARCHAR   NOT NULL CHECK (length(trim(Name)) > 0),
    Description VARCHAR,
    CreatedAt   TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UpdatedAt   TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
""".strip()

DATASET_INDEXES_SQL: tuple[str, ...] = (
    "CREATE INDEX IF NOT EXISTS idx_dataset_created_at ON Dataset (CreatedAt);",
)

DATASET_FILE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS DatasetFile (
    DatasetFileID VARCHAR   PRIMARY KEY CHECK (length(trim(DatasetFileID)) > 0),
    DatasetID     VARCHAR   NOT NULL REFERENCES Dataset (DatasetID),
    FileName      VARCHAR   NOT NULL CHECK (length(trim(FileName)) > 0),
    FileFormat    VARCHAR   NOT NULL CHECK (length(trim(FileFormat)) > 0),
    StorageRef    VARCHAR   NOT NULL CHECK (length(trim(StorageRef)) > 0),
    UploadedAt    TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
""".strip()

DATASET_FILE_INDEXES_SQL: tuple[str, ...] = (
    "CREATE INDEX IF NOT EXISTS idx_dataset_file_dataset_id ON DatasetFile (DatasetID);",
    "CREATE INDEX IF NOT EXISTS idx_dataset_file_uploaded_at ON DatasetFile (DatasetID, UploadedAt);",
)

# Historical profile retention: a Dataset may have zero or multiple DatasetProfile
# records. Do NOT enforce uniqueness on DatasetID alone.
DATASET_PROFILE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS DatasetProfile (
    ProfileID     VARCHAR   PRIMARY KEY CHECK (length(trim(ProfileID)) > 0),
    DatasetID     VARCHAR   NOT NULL REFERENCES Dataset (DatasetID),
    SchemaSummary VARCHAR   NOT NULL,
    RowCount      BIGINT    NOT NULL CHECK (RowCount >= 0),
    ColumnCount   INTEGER   NOT NULL CHECK (ColumnCount >= 0),
    ProfiledAt    TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
""".strip()

DATASET_PROFILE_INDEXES_SQL: tuple[str, ...] = (
    "CREATE INDEX IF NOT EXISTS idx_dataset_profile_dataset_id ON DatasetProfile (DatasetID);",
    "CREATE INDEX IF NOT EXISTS idx_dataset_profile_dataset_profiled_at ON DatasetProfile (DatasetID, ProfiledAt);",
)

DATASET_SCHEMA_STATEMENTS: tuple[str, ...] = (
    DATASET_TABLE_SQL,
    *DATASET_INDEXES_SQL,
    DATASET_FILE_TABLE_SQL,
    *DATASET_FILE_INDEXES_SQL,
    DATASET_PROFILE_TABLE_SQL,
    *DATASET_PROFILE_INDEXES_SQL,
)


def create_dataset_schema(conn: duckdb.DuckDBPyConnection) -> None:
    """Create Dataset, DatasetFile, and DatasetProfile tables and indexes in DuckDB."""
    for statement in DATASET_SCHEMA_STATEMENTS:
        conn.execute(statement)
