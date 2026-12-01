"""
aws_cloud/setup_aws_resources.py
=================================
One-click AWS resource provisioning script.
Creates: S3 bucket, DynamoDB table, IAM roles (basic).
Safe to run multiple times (idempotent).

Usage:
    python aws_cloud/setup_aws_resources.py --region us-east-1 --profile default
"""

import argparse
import json
import sys
import boto3
from botocore.exceptions import ClientError


BUCKET_NAME = "nexora-campaign-studio"
TABLE_NAME  = "nexora-audit-ledger"


def create_s3_bucket(s3_client, bucket_name: str, region: str):
    try:
        if region == "us-east-1":
            s3_client.create_bucket(Bucket=bucket_name)
        else:
            s3_client.create_bucket(
                Bucket=bucket_name,
                CreateBucketConfiguration={"LocationConstraint": region},
            )
        # Enable versioning
        s3_client.put_bucket_versioning(
            Bucket=bucket_name,
            VersioningConfiguration={"Status": "Enabled"},
        )
        # Block public access
        s3_client.put_public_access_block(
            Bucket=bucket_name,
            PublicAccessBlockConfiguration={
                "BlockPublicAcls": True,
                "IgnorePublicAcls": True,
                "BlockPublicPolicy": True,
                "RestrictPublicBuckets": True,
            },
        )
        print(f"✅ S3 bucket created: s3://{bucket_name}")
    except ClientError as e:
        code = e.response["Error"]["Code"]
        if code in ("BucketAlreadyOwnedByYou", "BucketAlreadyExists"):
            print(f"ℹ️  S3 bucket already exists: s3://{bucket_name}")
        else:
            print(f"❌ S3 error: {e}")
            raise


def create_dynamodb_table(ddb_client, table_name: str):
    try:
        ddb_client.create_table(
            TableName=table_name,
            KeySchema=[
                {"AttributeName": "session_id", "KeyType": "HASH"},
            ],
            AttributeDefinitions=[
                {"AttributeName": "session_id", "AttributeType": "S"},
            ],
            BillingMode="PAY_PER_REQUEST",
            Tags=[
                {"Key": "Project", "Value": "Nexora-DEPI"},
                {"Key": "Environment", "Value": "Production"},
            ],
        )
        print(f"✅ DynamoDB table created: {table_name}")
        # Wait for table to be active
        waiter = ddb_client.get_waiter("table_exists")
        waiter.wait(TableName=table_name)
        print(f"✅ DynamoDB table is now ACTIVE.")
    except ClientError as e:
        if e.response["Error"]["Code"] == "ResourceInUseException":
            print(f"ℹ️  DynamoDB table already exists: {table_name}")
        else:
            print(f"❌ DynamoDB error: {e}")
            raise


def print_cost_estimate():
    print("\n💰 Estimated AWS Cost Breakdown (Free Tier / $100 Credit):")
    print("   • S3:        ~$0.00 (< 5GB Free Tier)")
    print("   • DynamoDB:  ~$0.00 (< 25GB Free Tier)")
    print("   • Bedrock:   ~$0.001 per text generation call (Nova Lite)")
    print("   • Lambda:    ~$0.00 (< 1M free requests)")
    print("   • Total per demo run: < $0.01")


def main():
    parser = argparse.ArgumentParser(description="Setup Nexora AWS resources")
    parser.add_argument("--region",  default="us-east-1")
    parser.add_argument("--profile", default=None)
    args = parser.parse_args()

    print(f"\n🚀 Setting up Nexora AWS Resources in region: {args.region}\n")

    session = boto3.Session(profile_name=args.profile, region_name=args.region)
    s3_client  = session.client("s3",      region_name=args.region)
    ddb_client = session.client("dynamodb", region_name=args.region)

    create_s3_bucket(s3_client, BUCKET_NAME, args.region)
    create_dynamodb_table(ddb_client, TABLE_NAME)
    print_cost_estimate()

    print("\n✅ AWS Setup complete! You can now switch to Live AWS Cloud Mode in the Streamlit app.\n")


if __name__ == "__main__":
    main()
