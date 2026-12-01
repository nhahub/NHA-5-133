"""
aws_cloud/cleanup_aws_resources.py
====================================
One-click teardown: deletes ALL Nexora cloud resources.
Run this after the final DEPI presentation to avoid any charges.

Usage:
    python aws_cloud/cleanup_aws_resources.py --region us-east-1 --profile default
"""

import argparse
import boto3
from botocore.exceptions import ClientError


BUCKET_NAME = "nexora-campaign-studio"
TABLE_NAME  = "nexora-audit-ledger"


def empty_and_delete_bucket(s3_client, bucket_name: str):
    try:
        # Delete all object versions (versioned bucket)
        paginator = s3_client.get_paginator("list_object_versions")
        for page in paginator.paginate(Bucket=bucket_name):
            versions = page.get("Versions", []) + page.get("DeleteMarkers", [])
            if versions:
                s3_client.delete_objects(
                    Bucket=bucket_name,
                    Delete={"Objects": [{"Key": v["Key"], "VersionId": v["VersionId"]} for v in versions]},
                )
        s3_client.delete_bucket(Bucket=bucket_name)
        print(f"✅ S3 bucket deleted: {bucket_name}")
    except ClientError as e:
        if e.response["Error"]["Code"] == "NoSuchBucket":
            print(f"ℹ️  S3 bucket does not exist: {bucket_name}")
        else:
            print(f"❌ S3 error: {e}")


def delete_dynamodb_table(ddb_client, table_name: str):
    try:
        ddb_client.delete_table(TableName=table_name)
        waiter = ddb_client.get_waiter("table_not_exists")
        waiter.wait(TableName=table_name)
        print(f"✅ DynamoDB table deleted: {table_name}")
    except ClientError as e:
        if e.response["Error"]["Code"] == "ResourceNotFoundException":
            print(f"ℹ️  DynamoDB table does not exist: {table_name}")
        else:
            print(f"❌ DynamoDB error: {e}")


def main():
    parser = argparse.ArgumentParser(description="Cleanup Nexora AWS resources")
    parser.add_argument("--region",  default="us-east-1")
    parser.add_argument("--profile", default=None)
    parser.add_argument("--confirm", action="store_true",
                        help="Must pass --confirm to actually delete resources")
    args = parser.parse_args()

    if not args.confirm:
        print("\n⚠️  This will PERMANENTLY DELETE all Nexora AWS resources.")
        print("    Re-run with --confirm flag to proceed.\n")
        return

    print(f"\n🗑️  Cleaning up Nexora AWS Resources in region: {args.region}\n")
    session = boto3.Session(profile_name=args.profile, region_name=args.region)
    s3_client  = session.client("s3",       region_name=args.region)
    ddb_client = session.client("dynamodb",  region_name=args.region)

    empty_and_delete_bucket(s3_client, BUCKET_NAME)
    delete_dynamodb_table(ddb_client, TABLE_NAME)

    print("\n✅ All AWS resources deleted. Your account has been cleaned up.\n")


if __name__ == "__main__":
    main()
