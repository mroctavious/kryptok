from datetime import timedelta
from typing import Any

from couchbase.auth import PasswordAuthenticator
from couchbase.cluster import Cluster
from couchbase.exceptions import DocumentExistsException, DocumentNotFoundException
from couchbase.options import ClusterOptions, InsertOptions, ReplaceOptions, UpsertOptions

from .config import Settings


class NotFoundError(KeyError):
    pass


class ConflictError(RuntimeError):
    pass


class CouchbaseStore:
    def __init__(self, settings: Settings):
        auth = PasswordAuthenticator(settings.couchbase_username, settings.couchbase_password)
        self.cluster = Cluster(settings.couchbase_connstr, ClusterOptions(auth))
        self.cluster.wait_until_ready(timedelta(seconds=10))
        self.bucket = self.cluster.bucket(settings.couchbase_bucket)
        self.scope = self.bucket.scope(settings.couchbase_scope)
        self.transactions = self.scope.collection("transactions")
        self.uploads = self.scope.collection("uploads")
        self.ciphertexts = self.scope.collection("ciphertexts")
        self.keys = self.scope.collection("keys")
        self.audit = self.scope.collection("audit")

    def _collection(self, name: str):
        return getattr(self, name)

    def get(self, collection: str, doc_id: str) -> tuple[dict[str, Any], int]:
        try:
            res = self._collection(collection).get(doc_id)
        except DocumentNotFoundException as exc:
            raise NotFoundError(doc_id) from exc
        return res.content_as[dict], res.cas

    def insert(self, collection: str, doc_id: str, doc: dict[str, Any], ttl_seconds: int | None = None) -> None:
        try:
            opts = InsertOptions(expiry=timedelta(seconds=ttl_seconds)) if ttl_seconds else None
            self._collection(collection).insert(doc_id, doc, opts)
        except DocumentExistsException as exc:
            raise ConflictError(doc_id) from exc

    def upsert(self, collection: str, doc_id: str, doc: dict[str, Any], ttl_seconds: int | None = None) -> None:
        opts = UpsertOptions(expiry=timedelta(seconds=ttl_seconds)) if ttl_seconds else None
        self._collection(collection).upsert(doc_id, doc, opts)

    def replace(self, collection: str, doc_id: str, doc: dict[str, Any], cas: int | None = None, ttl_seconds: int | None = None) -> None:
        opts = ReplaceOptions(cas=cas, expiry=timedelta(seconds=ttl_seconds)) if cas else ReplaceOptions(expiry=timedelta(seconds=ttl_seconds)) if ttl_seconds else None
        self._collection(collection).replace(doc_id, doc, opts)

    def audit_event(self, doc_id: str, doc: dict[str, Any], ttl_seconds: int = 30 * 24 * 3600) -> None:
        self.upsert("audit", doc_id, doc, ttl_seconds)

