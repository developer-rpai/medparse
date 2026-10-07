# SPDX-License-Identifier: Apache-2.0
"""Optional Spark / Databricks batch helper.

Importing this module does not import pyspark. Install the extra only on the
cluster image that will run the job::

    pip install 'medparse[spark]'

Workers also need Tesseract and Poppler if you parse scans. The function below
is a pandas function you can pass to ``DataFrame.mapInPandas``. One bad file
is recorded on the ``error`` column and does not fail the batch.

.. code-block:: python

    from pyspark.sql import SparkSession
    from medparse.spark import SPARK_DDL, parse_paths_pandas

    spark = SparkSession.builder.getOrCreate()
    paths = spark.createDataFrame([("/mnt/charts/a.pdf",)], ["path"])
    parsed = paths.mapInPandas(parse_paths_pandas, schema=SPARK_DDL)
    parsed.write.mode("overwrite").parquet("/mnt/parsed/charts")
"""

from __future__ import annotations

import json

import pandas as pd

SPARK_DDL = (
    "path string, document_id string, document_type string, mrn string, "
    "n_observations int, n_medications int, n_conditions int, "
    "flat_json string, error string"
)


def parse_paths_pandas(frame: pd.DataFrame) -> pd.DataFrame:
    """Parse a batch of paths. Column required: ``path``."""

    from medparse.parse import parse

    rows: list[dict] = []
    for raw_path in frame["path"].tolist():
        path = "" if raw_path is None else str(raw_path)
        try:
            document = parse(path)
            rows.append(
                {
                    "path": path,
                    "document_id": document.document_id,
                    "document_type": document.document_type,
                    "mrn": document.patient.mrn,
                    "n_observations": len(document.observations),
                    "n_medications": len(document.medications),
                    "n_conditions": len(document.conditions),
                    "flat_json": json.dumps(document.to_json()),
                    "error": "",
                }
            )
        except Exception as exc:  # a batch should survive one bad file
            rows.append(
                {
                    "path": path,
                    "document_id": "",
                    "document_type": "",
                    "mrn": "",
                    "n_observations": 0,
                    "n_medications": 0,
                    "n_conditions": 0,
                    "flat_json": "",
                    "error": f"{type(exc).__name__}: {exc}",
                }
            )
    columns = [
        "path",
        "document_id",
        "document_type",
        "mrn",
        "n_observations",
        "n_medications",
        "n_conditions",
        "flat_json",
        "error",
    ]
    return pd.DataFrame(rows, columns=columns)


def example_map_in_pandas() -> str:
    return (
        "from pyspark.sql import SparkSession\n"
        "from medparse.spark import SPARK_DDL, parse_paths_pandas\n\n"
        "spark = SparkSession.builder.getOrCreate()\n"
        'paths = spark.createDataFrame([("/mnt/charts/a.pdf",)], ["path"])\n'
        "parsed = paths.mapInPandas(parse_paths_pandas, schema=SPARK_DDL)\n"
        'parsed.write.mode("overwrite").parquet("/mnt/parsed/charts")\n'
    )
