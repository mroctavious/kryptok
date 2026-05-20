#!/usr/bin/env python3
import os
from datetime import timedelta

from couchbase.auth import PasswordAuthenticator
from couchbase.cluster import Cluster
from couchbase.management.collections import CollectionSpec
from couchbase.options import ClusterOptions


def env(name: str, default: str | None = None) -> str:
    value = os.getenv(name, default)
    if not value:
        raise SystemExit(f"missing env {name}")
    return value


def main() -> None:
    connstr = env("COUCHBASE_CONNSTR")
    username = env("COUCHBASE_USERNAME")
    password = env("COUCHBASE_PASSWORD")
    bucket_name = env("COUCHBASE_BUCKET", "kryptok")
    scope_name = env("COUCHBASE_SCOPE", "app")

    cluster = Cluster(connstr, ClusterOptions(PasswordAuthenticator(username, password)))
    cluster.wait_until_ready(timedelta(seconds=10))
    bucket = cluster.bucket(bucket_name)
    manager = bucket.collections()

    scopes = {scope.name: scope for scope in manager.get_all_scopes()}
    if scope_name not in scopes:
        manager.create_scope(scope_name)
        scopes = {scope.name: scope for scope in manager.get_all_scopes()}

    existing = {collection.name for collection in scopes[scope_name].collections}
    for name in ["transactions", "uploads", "ciphertexts", "keys", "audit"]:
        if name not in existing:
            manager.create_collection(CollectionSpec(name, scope_name=scope_name))

    keyspace = f"`{bucket_name}`.`{scope_name}`.`transactions`"
    cluster.query(
        f"CREATE INDEX IF NOT EXISTS idx_transactions_state_created "
        f"ON {keyspace}(state, created_at_epoch) WHERE state IS NOT MISSING"
    ).execute()
    print(f"initialized couchbase bucket={bucket_name} scope={scope_name}")


if __name__ == "__main__":
    main()

