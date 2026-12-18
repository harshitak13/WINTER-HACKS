"""Cached boto3 clients. Region comes from AWS_REGION (set by Lambda) or ap-south-1."""
from __future__ import annotations

import os
from functools import lru_cache

import boto3


def _region() -> str:
    return os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION") or "ap-south-1"


@lru_cache(maxsize=None)
def _resource_dynamodb():
    return boto3.resource("dynamodb", region_name=_region())


@lru_cache(maxsize=None)
def _client(name: str):
    return boto3.client(name, region_name=_region())


def table():
    """boto3 DynamoDB Table resource for TABLE_NAME."""
    return _resource_dynamodb().Table(os.environ["TABLE_NAME"])


def s3():
    return _client("s3")


def sfn():
    return _client("stepfunctions")


def bedrock_runtime():
    return _client("bedrock-runtime")


def transcribe():
    return _client("transcribe")


def polly():
    return _client("polly")


def ses():
    return _client("ses")


def scheduler():
    return _client("scheduler")


def events():
    return _client("events")


def location():
    return _client("location")


def reset_cache() -> None:
    """Tests only: forget cached clients (e.g. between moto mocks)."""
    _resource_dynamodb.cache_clear()
    _client.cache_clear()
