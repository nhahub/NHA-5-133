"""
local_services.py
=================
Dual-mode AWS service layer (Local simulation + Live AWS Cloud sync).
Supports: Amazon S3, Amazon DynamoDB, AWS Lambda, AWS Step Functions.
- Local Safe Mode: 100% offline / zero cost using JSON & filesystem persistence.
- Live AWS Cloud Mode: Syncs directly to real AWS S3 (`nexora-campaign-studio`)
  and AWS DynamoDB (`nexora-audit-ledger`, partition key `session_id`) using boto3
  (supporting EC2 IAM Roles automatically without requiring manual Access Keys).
- Skips all real AWS network calls during pytest execution.
"""

import hashlib
import json
import os
import sys
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Optional

try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).parent.parent / ".env")
except Exception:
    pass


BASE_DIR = Path(__file__).parent.parent / ".local_aws"
S3_DIR   = BASE_DIR / "s3"
DDB_DIR  = BASE_DIR / "dynamodb"

S3_DIR.mkdir(parents=True, exist_ok=True)
DDB_DIR.mkdir(parents=True, exist_ok=True)


def _is_pytest_running() -> bool:
    """Return True when executing under pytest so tests never hit live AWS."""
    return bool(os.environ.get("PYTEST_CURRENT_TEST")) or ("pytest" in sys.modules)


def _create_boto3_session(region: Optional[str] = None, profile: Optional[str] = None):
    """
    Create a boto3 Session without requiring manual Access Keys.
    Supports EC2 IAM Instance Profile Roles, environment variables, and ~/.aws credentials.
    """
    import boto3

    resolved_region = (region or os.environ.get("AWS_DEFAULT_REGION") or "us-east-1").strip()
    resolved_profile = (profile or "").strip() or None
    if resolved_profile:
        return boto3.Session(profile_name=resolved_profile, region_name=resolved_region)
    return boto3.Session(region_name=resolved_region)


def _to_dynamodb_safe(obj: Any) -> Any:
    """Recursively convert floats to Decimal for boto3 DynamoDB compatibility."""
    if isinstance(obj, bool):
        return obj
    if isinstance(obj, float):
        return Decimal(str(obj))
    if isinstance(obj, dict):
        return {str(k): _to_dynamodb_safe(v) for k, v in obj.items() if v is not None}
    if isinstance(obj, (list, tuple)):
        return [_to_dynamodb_safe(v) for v in obj]
    return obj


def _from_dynamodb_safe(obj: Any) -> Any:
    """Recursively convert Decimal back to int/float for UI/JSON serialization."""
    if isinstance(obj, Decimal):
        return int(obj) if obj % 1 == 0 else float(obj)
    if isinstance(obj, dict):
        return {k: _from_dynamodb_safe(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_from_dynamodb_safe(v) for v in obj]
    return obj


# ─── S3 (Local + Live AWS Sync) ──────────────────────────────────────────────
class LocalS3:
    """Simulates S3 bucket locally and optionally syncs to real Amazon S3."""

    def __init__(
        self,
        bucket_name: str = "nexora-campaign-studio",
        cloud_sync: bool = False,
        region: Optional[str] = None,
        profile: Optional[str] = None,
    ):
        self.bucket_dir = S3_DIR / bucket_name
        self.bucket_dir.mkdir(parents=True, exist_ok=True)
        self.bucket_name = bucket_name
        self.cloud_sync = bool(cloud_sync)
        self.region = region
        self.profile = profile
        self._s3_client = None
        self.last_cloud_status: dict = {"synced": False, "error": None}

    def _get_s3_client(self):
        if self._s3_client is None:
            session = _create_boto3_session(region=self.region, profile=self.profile)
            self._s3_client = session.client("s3")
        return self._s3_client

    def put_object(self, key: str, body: bytes, content_type: str = "application/octet-stream") -> dict:
        path = self.bucket_dir / key.replace("/", "_")
        path.write_bytes(body)
        etag = hashlib.md5(body).hexdigest()

        cloud_synced = False
        cloud_error: Optional[str] = None
        if self.cloud_sync and not _is_pytest_running():
            try:
                client = self._get_s3_client()
                resp = client.put_object(
                    Bucket=self.bucket_name,
                    Key=key,
                    Body=body,
                    ContentType=content_type,
                )
                etag = resp.get("ETag", etag).strip('"')
                cloud_synced = True
            except Exception as exc:
                cloud_error = str(exc)

        self.last_cloud_status = {"synced": cloud_synced, "error": cloud_error}
        return {
            "ETag": f'"{etag}"',
            "Key": key,
            "Bucket": self.bucket_name,
            "CloudSynced": cloud_synced,
            "CloudError": cloud_error,
        }

    def get_object(self, key: str) -> bytes:
        path = self.bucket_dir / key.replace("/", "_")
        if path.exists():
            return path.read_bytes()
        if self.cloud_sync and not _is_pytest_running():
            try:
                client = self._get_s3_client()
                resp = client.get_object(Bucket=self.bucket_name, Key=key)
                data = resp["Body"].read()
                path.write_bytes(data)
                return data
            except Exception:
                pass
        raise FileNotFoundError(f"Key '{key}' not found in bucket '{self.bucket_name}'")

    def list_objects(self, prefix: str = "") -> list[dict]:
        objects = []
        for f in self.bucket_dir.iterdir():
            if not prefix or f.name.startswith(prefix.replace("/", "_")):
                objects.append({
                    "Key": f.name,
                    "Size": f.stat().st_size,
                    "LastModified": datetime.fromtimestamp(f.stat().st_mtime, tz=timezone.utc).isoformat(),
                })
        return objects

    def delete_object(self, key: str) -> bool:
        deleted = False
        path = self.bucket_dir / key.replace("/", "_")
        if path.exists():
            path.unlink()
            deleted = True
        if self.cloud_sync and not _is_pytest_running():
            try:
                client = self._get_s3_client()
                client.delete_object(Bucket=self.bucket_name, Key=key)
                deleted = True
            except Exception:
                pass
        return deleted

    def generate_presigned_url(self, key: str, expiry: int = 3600) -> str:
        if self.cloud_sync and not _is_pytest_running():
            try:
                client = self._get_s3_client()
                return client.generate_presigned_url(
                    "get_object",
                    Params={"Bucket": self.bucket_name, "Key": key},
                    ExpiresIn=expiry,
                )
            except Exception:
                pass
        return f"local://s3/{self.bucket_name}/{key}?expires={expiry}"


# ─── DynamoDB (Local + Live AWS Sync) ────────────────────────────────────────
class LocalDynamoDB:
    """Simulates DynamoDB table locally and optionally syncs to real Amazon DynamoDB."""

    def __init__(
        self,
        table_name: str = "nexora-audit-ledger",
        cloud_sync: bool = False,
        region: Optional[str] = None,
        profile: Optional[str] = None,
    ):
        self.table_file = DDB_DIR / f"{table_name}.json"
        self.table_name = table_name
        self.cloud_sync = bool(cloud_sync)
        self.region = region
        self.profile = profile
        self._table = None
        self.last_cloud_status: dict = {"synced": False, "error": None}
        if not self.table_file.exists():
            self.table_file.write_text("[]", encoding="utf-8")

    def _get_ddb_table(self):
        if self._table is None:
            session = _create_boto3_session(region=self.region, profile=self.profile)
            ddb = session.resource("dynamodb")
            self._table = ddb.Table(self.table_name)
        return self._table

    def _load(self) -> list:
        try:
            return json.loads(self.table_file.read_text(encoding="utf-8"))
        except Exception:
            return []

    def _save(self, data: list):
        self.table_file.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")

    def put_item(self, item: dict) -> dict:
        data = self._load()
        item.setdefault("session_id", str(uuid.uuid4()))
        item.setdefault("item_id", str(uuid.uuid4()))
        item.setdefault("created_at", datetime.now(timezone.utc).isoformat())
        data.append(item)
        self._save(data)

        cloud_synced = False
        cloud_error: Optional[str] = None
        if self.cloud_sync and not _is_pytest_running():
            try:
                table = self._get_ddb_table()
                table.put_item(Item=_to_dynamodb_safe(item))
                cloud_synced = True
            except Exception as exc:
                cloud_error = str(exc)

        self.last_cloud_status = {"synced": cloud_synced, "error": cloud_error}
        return item

    def get_item(self, key_name: str, key_value: str) -> dict | None:
        for item in self._load():
            if item.get(key_name) == key_value:
                return item
        if self.cloud_sync and key_name == "session_id" and not _is_pytest_running():
            try:
                table = self._get_ddb_table()
                resp = table.get_item(Key={"session_id": key_value})
                if "Item" in resp:
                    return _from_dynamodb_safe(resp["Item"])
            except Exception:
                pass
        return None

    def scan(self, filter_key: str = None, filter_value: str = None) -> list:
        data = self._load()
        if filter_key and filter_value:
            return [i for i in data if i.get(filter_key) == filter_value]
        return data

    def scan_cloud(self, limit: int = 100) -> tuple[list, Optional[str]]:
        """Scan live AWS DynamoDB table directly. Returns (items, error_message)."""
        if _is_pytest_running():
            return [], "Skipped during pytest"
        try:
            table = self._get_ddb_table()
            resp = table.scan(Limit=limit)
            items = [_from_dynamodb_safe(i) for i in resp.get("Items", [])]
            return items, None
        except Exception as exc:
            return [], str(exc)

    def update_item(self, key_name: str, key_value: str, updates: dict) -> dict | None:
        data = self._load()
        updated_item = None
        now_iso = datetime.now(timezone.utc).isoformat()
        for item in data:
            if item.get(key_name) == key_value:
                item.update(updates)
                item["updated_at"] = now_iso
                self._save(data)
                updated_item = item
                break

        cloud_synced = False
        cloud_error: Optional[str] = None
        if self.cloud_sync and key_name == "session_id" and not _is_pytest_running():
            try:
                table = self._get_ddb_table()
                safe_updates = {k: v for k, v in updates.items() if v is not None}
                safe_updates["updated_at"] = now_iso
                expr_parts = []
                attr_names = {}
                attr_values = {}
                for idx, (k, v) in enumerate(safe_updates.items()):
                    name_ph = f"#k{idx}"
                    val_ph = f":v{idx}"
                    expr_parts.append(f"{name_ph} = {val_ph}")
                    attr_names[name_ph] = str(k)
                    attr_values[val_ph] = _to_dynamodb_safe(v)
                table.update_item(
                    Key={"session_id": key_value},
                    UpdateExpression="SET " + ", ".join(expr_parts),
                    ExpressionAttributeNames=attr_names,
                    ExpressionAttributeValues=attr_values,
                )
                cloud_synced = True
            except Exception as exc:
                cloud_error = str(exc)

        self.last_cloud_status = {"synced": cloud_synced, "error": cloud_error}
        return updated_item

    def delete_item(self, key_name: str, key_value: str) -> bool:
        data = self._load()
        new_data = [i for i in data if i.get(key_name) != key_value]
        deleted = len(new_data) < len(data)
        if deleted:
            self._save(new_data)
        if self.cloud_sync and key_name == "session_id" and not _is_pytest_running():
            try:
                table = self._get_ddb_table()
                table.delete_item(Key={"session_id": key_value})
                deleted = True
            except Exception:
                pass
        return deleted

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
        try:
            return json.loads(self.executions_file.read_text(encoding="utf-8"))
        except Exception:
            return []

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
