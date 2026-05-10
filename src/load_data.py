"""Load and clean the Online Retail II CSV into an in-memory DuckDB table."""

import logging
from pathlib import Path

import duckdb

logger = logging.getLogger(__name__)

_CREATE_TABLE_SQL = """
CREATE OR REPLACE TABLE transactions AS
SELECT
    Invoice,
    StockCode,
    Description,
    TRY_CAST(Quantity AS INTEGER)              AS Quantity,
    TRY_CAST(InvoiceDate AS TIMESTAMP)         AS InvoiceDate,
    TRY_CAST(Price AS DOUBLE)                  AS Price,
    TRY_CAST("Customer ID" AS VARCHAR)         AS CustomerID,
    Country,
    TRY_CAST(Quantity AS DOUBLE) * TRY_CAST(Price AS DOUBLE) AS revenue
FROM raw_transactions
WHERE
    "Customer ID" IS NOT NULL
    AND TRY_CAST("Customer ID" AS VARCHAR) NOT IN ('', 'nan')
    AND TRY_CAST(Quantity AS INTEGER) > 0
    AND TRY_CAST(Price AS DOUBLE) > 0;
"""

_CREATE_RAW_SQL = """
CREATE OR REPLACE TABLE raw_transactions AS
SELECT * FROM read_csv_auto('{csv_path}', header=true, ignore_errors=true);
"""


def load_to_duckdb(csv_path: str | Path) -> duckdb.DuckDBPyConnection:
    """Load the Online Retail II CSV into DuckDB and return the connection.

    Args:
        csv_path: Absolute or relative path to `online_retail_II.csv`.

    Returns:
        An in-memory DuckDB connection containing a cleaned `transactions`
        table with an added `revenue` column.

    Raises:
        FileNotFoundError: If the CSV file does not exist at `csv_path`.
        duckdb.IOException: If DuckDB cannot parse the file.
    """
    csv_path = Path(csv_path).resolve()
    if not csv_path.exists():
        raise FileNotFoundError(
            f"Dataset not found at {csv_path}. "
            "Download 'Online Retail II' from Kaggle and place it in data/."
        )

    logger.info("Connecting to DuckDB (in-memory)…")
    conn = duckdb.connect(database=":memory:")

    logger.info("Reading CSV: %s", csv_path)
    conn.execute(_CREATE_RAW_SQL.format(csv_path=str(csv_path).replace("\\", "/")))

    logger.info("Cleaning data and building transactions table…")
    conn.execute(_CREATE_TABLE_SQL)

    row_count = conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
    logger.info("Loaded %d clean transactions into DuckDB.", row_count)
    return conn
