"""
local_services.py
=================
Local simulation of AWS services using JSON/SQLite persistence.
Simulates: Amazon S3, Amazon DynamoDB, AWS Lambda, AWS Step Functions.
No AWS credentials required. 100% offline / zero cost.
"""

import json
import uuid
import shutil
import hashlib
from datetime import datetime, timezone
from pathlib import Path


BASE_DIR = Path(__file__).parent.parent / ".local_aws"
S3_DIR   = BASE_DIR / "s3"
DDB_DIR  = BASE_DIR / "dynamodb"

S3_DIR.mkdir(parents=True, exist_ok=True)
DDB_DIR.mkdir(parents=True, exist_ok=True)


# ─── Local S3 ─────────────────────────────────────────────────────────────────
class LocalS3:
    """Simulates S3 bucket using local filesystem."""

    def __init__(self, bucket_name: str = "nexora-campaign-studio"):
        self.bucket_dir = S3_DIR / bucket_name
        self.bucket_dir.mkdir(parents=True, exist_ok=True)
        self.bucket_name = bucket_name

    def put_object(self, key: str, body: bytes, content_type: str = "application/octet-stream") -> dict:
        path = self.bucket_dir / key.replace("/", "_")
        path.write_bytes(body)
        etag = hashlib.md5(body).hexdigest()
        return {"ETag": f'"{etag}"', "Key": key, "Bucket": self.bucket_name}

    def get_object(self, key: str) -> bytes:
        path = self.bucket_dir / key.replace("/", "_")
        if not path.exists():
            raise FileNotFoundError(f"Key '{key}' not found in bucket '{self.bucket_name}'")
        return path.read_bytes()

    def list_objects(self, prefix: str = "") -> list[dict]:
        objects = []
        for f in self.bucket_dir.iterdir():
            objects.append({
                "Key": f.name,
                "Size": f.stat().st_size,
                "LastModified": datetime.fromtimestamp(f.stat().st_mtime, tz=timezone.utc).isoformat(),
            })
        return objects

    def delete_object(self, key: str) -> bool:
        path = self.bucket_dir / key.replace("/", "_")
        if path.exists():
            path.unlink()
            return True
        return False

    def generate_presigned_url(self, key: str, expiry: int = 3600) -> str:
        return f"local://s3/{self.bucket_name}/{key}?expires={expiry}"


# ─── Local DynamoDB ────────────────────────────────────────────────────────────
class LocalDynamoDB:
    """Simulates DynamoDB table using a JSON file."""

    def __init__(self, table_name: str = "nexora-audit-ledger"):
        self.table_file = DDB_DIR / f"{table_name}.json"
        self.table_name = table_name
        if not self.table_file.exists():
            self.table_file.write_text("[]", encoding="utf-8")

    def _load(self) -> list:
        return json.loads(self.table_file.read_text(encoding="utf-8"))

    def _save(self, data: list):
        self.table_file.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")

    def put_item(self, item: dict) -> dict:
        data = self._load()
        item.setdefault("item_id", str(uuid.uuid4()))
        item.setdefault("created_at", datetime.now(timezone.utc).isoformat())
        data.append(item)
        self._save(data)
        return item

    def get_item(self, key_name: str, key_value: str) -> dict | None:
        for item in self._load():
            if item.get(key_name) == key_value:
                return item
        return None

    def scan(self, filter_key: str = None, filter_value: str = None) -> list:
        data = self._load()
        if filter_key and filter_value:
            return [i for i in data if i.get(filter_key) == filter_value]
        return data

    def update_item(self, key_name: str, key_value: str, updates: dict) -> dict | None:
        data = self._load()
        for item in data:
            if item.get(key_name) == key_value:
                item.update(updates)
                item["updated_at"] = datetime.now(timezone.utc).isoformat()
                self._save(data)
                return item
        return None

    def delete_item(self, key_name: str, key_value: str) -> bool:
        data = self._load()
        new_data = [i for i in data if i.get(key_name) != key_value]
        if len(new_data) < len(data):
            self._save(new_data)
            return True
        return False

    def count(self) -> int:
        return len(self._load())


# ─── Local Lambda (function executor) ─────────────────────────────────────────
class LocalLambda:
    """
    Simulates AWS Lambda by importing and calling local handler functions.
    """

    def invoke(self, function_name: str, payload: dict) -> dict:
        """
        Simulates Lambda invocation. Routes to local handler.
        """
        if function_name == "nexora-validator":
            from src.validator import AdValidator
            validator = AdValidator()
            result = validator.validate_copy(
                headline=payload.get("headline", ""),
                body=payload.get("body", ""),
                product_id=payload.get("product_id", ""),
            )
            return {
                "StatusCode": 200,
                "Payload": {
                    "passed": result.passed,
                    "violations": [v.__dict__ for v in result.violations],
                    "summary": result.summary(),
                }
            }
        return {"StatusCode": 404, "Payload": {"error": f"Unknown function: {function_name}"}}


# ─── Local Step Functions ──────────────────────────────────────────────────────
class LocalStepFunctions:
    """Simulates AWS Step Functions state machine execution tracking."""

    def __init__(self):
        self.executions_file = BASE_DIR / "step_functions_executions.json"
        if not self.executions_file.exists():
            self.executions_file.write_text("[]", encoding="utf-8")

    def _load(self) -> list:
        return json.loads(self.executions_file.read_text(encoding="utf-8"))

    def _save(self, data: list):
        self.executions_file.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")

    def start_execution(self, name: str, input_data: dict) -> dict:
        execution_id = str(uuid.uuid4())
        record = {
            "executionArn": f"arn:aws:states:local:000000000000:execution:nexora-workflow:{execution_id}",
            "name": name,
            "status": "RUNNING",
            "startDate": datetime.now(timezone.utc).isoformat(),
            "input": input_data,
            "steps": [],
        }
        data = self._load()
        data.append(record)
        self._save(data)
        return record

    def update_execution(self, execution_arn: str, step: str, status: str, output: dict = None):
        data = self._load()
        for rec in data:
            if rec["executionArn"] == execution_arn:
                rec["steps"].append({
                    "step": step,
                    "status": status,
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "output": output or {},
                })
                if status in ("SUCCEEDED", "FAILED"):
                    rec["status"] = status
                    rec["stopDate"] = datetime.now(timezone.utc).isoformat()
                self._save(data)
                return
