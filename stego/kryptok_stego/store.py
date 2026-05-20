from datetime import timedelta
from typing import Any

from couchbase.auth import PasswordAuthenticator
from couchbase.cluster import Cluster
from couchbase.exceptions import CasMismatchException, DocumentNotFoundException
from couchbase.options import ClusterOptions, QueryOptions, ReplaceOptions

from .config import Settings


class Store:
    def __init__(self, settings: Settings):
        auth = PasswordAuthenticator(settings.couchbase_username, settings.couchbase_password)
        self.cluster = Cluster(settings.couchbase_connstr, ClusterOptions(auth))
        self.cluster.wait_until_ready(timedelta(seconds=10))
        self.bucket_name = settings.couchbase_bucket
        self.scope_name = settings.couchbase_scope
        bucket = self.cluster.bucket(settings.couchbase_bucket)
        scope = bucket.scope(settings.couchbase_scope)
        self.transactions = scope.collection("transactions")
        self.uploads = scope.collection("uploads")
        self.audit = scope.collection("audit")

    def find_oldest_tokenized(self) -> dict[str, Any] | None:
        query = (
            f"SELECT META(t).id AS id, META(t).cas AS cas, t.* "
            f"FROM `{self.bucket_name}`.`{self.scope_name}`.`transactions` AS t "
            "WHERE t.state = 'Tokenized' "
            "ORDER BY t.created_at_epoch ASC LIMIT 1"
        )
        rows = list(self.cluster.query(query, QueryOptions(readonly=True)))
        return rows[0] if rows else None

    def claim(self, row: dict[str, Any]) -> dict[str, Any] | None:
        doc_id = row["id"]
        cas = row["cas"]
        doc = {k: v for k, v in row.items() if k not in {"id", "cas"}}
        doc["state"] = "Imaging"
        doc["updated_at"] = _iso()
        try:
            self.transactions.replace(doc_id, doc, ReplaceOptions(cas=cas, expiry=timedelta(seconds=doc.get("ttl_seconds", 3600))))
        except CasMismatchException:
            return None
        doc["_id"] = doc_id
        return doc

    def get_upload(self, doc_id: str) -> tuple[dict[str, Any], int]:
        res = self.uploads.get(doc_id)
        return res.content_as[dict], res.cas

    def replace_upload(self, doc_id: str, doc: dict[str, Any], cas: int, ttl_seconds: int) -> None:
        self.uploads.replace(doc_id, doc, ReplaceOptions(cas=cas, expiry=timedelta(seconds=ttl_seconds)))

    def replace_transaction(self, doc_id: str, doc: dict[str, Any]) -> None:
        ttl = max(1, int(doc.get("ttl_seconds", 3600)))
        self.transactions.replace(doc_id, doc, ReplaceOptions(expiry=timedelta(seconds=ttl)))

    def mark_error(self, doc: dict[str, Any], code: str, message: str) -> None:
        doc["state"] = "Error"
        doc["error_code"] = code
        doc["error_message"] = message[:500]
        doc["error_at"] = _iso()
        self.replace_transaction(doc["_id"], doc)


def _iso() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).isoformat()

