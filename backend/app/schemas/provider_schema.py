"""DuckDB DDL schema definitions for the AI Provider Configuration domain.

Entities implemented:
    1. ProviderConfiguration

Execution order:
    Independent entity with no foreign-key dependencies on other tables.
    Can be executed in any order relative to other schema modules.
"""

import duckdb

# Independent entity per ERD and approved design decisions (no FKs or secret columns).
PROVIDER_CONFIGURATION_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS ProviderConfiguration (
    ProviderConfigID VARCHAR   PRIMARY KEY CHECK (length(trim(ProviderConfigID)) > 0),
    DisplayName      VARCHAR   NOT NULL CHECK (length(trim(DisplayName)) > 0),
    ProviderType     VARCHAR   NOT NULL CHECK (length(trim(ProviderType)) > 0),
    IsEnabled        BOOLEAN   NOT NULL DEFAULT TRUE,
    CreatedAt        TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UpdatedAt        TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
""".strip()

PROVIDER_CONFIGURATION_INDEXES_SQL: tuple[str, ...] = (
    "CREATE INDEX IF NOT EXISTS idx_provider_config_type_enabled ON ProviderConfiguration (ProviderType, IsEnabled);",
)

PROVIDER_SCHEMA_STATEMENTS: tuple[str, ...] = (
    PROVIDER_CONFIGURATION_TABLE_SQL,
    *PROVIDER_CONFIGURATION_INDEXES_SQL,
)


def create_provider_schema(conn: duckdb.DuckDBPyConnection) -> None:
    """Create ProviderConfiguration table and indexes in DuckDB."""
    for statement in PROVIDER_SCHEMA_STATEMENTS:
        conn.execute(statement)
