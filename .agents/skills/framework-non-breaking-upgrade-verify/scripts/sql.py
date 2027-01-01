"""Run one SQL statement on serverless compute via Databricks Connect; print rows as JSON.
usage: <venv>/bin/python sql.py <profile> <statement>"""
import json
import sys
import warnings

warnings.filterwarnings("ignore")
from databricks.connect import DatabricksSession

profile, stmt = sys.argv[1:3]
spark = DatabricksSession.builder.profile(profile).serverless(True).getOrCreate()
print(json.dumps([list(r) for r in spark.sql(stmt).collect()], default=str))
