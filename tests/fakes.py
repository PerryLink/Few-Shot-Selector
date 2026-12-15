"""测试使用的内存 Chroma 替身和确定性 Embedding 模型。"""
import math


class FakeModel:
    """按关键词映射到三维向量的假模型。"""

    def encode(self, texts):
        vectors = []
        for text in texts:
            if "Python" in text or "CSV" in text:
                vectors.append([1.0, 0.0, 0.0])
            elif any(word in text for word in ("篮球", "足球", "体育")):
                vectors.append([0.0, 1.0, 0.0])
            else:
                vectors.append([0.0, 0.0, 1.0])
        return vectors


def _cosine_distance(a, b):
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0 or norm_b == 0:
        return 1.0
    return 1.0 - dot / (norm_a * norm_b)


class FakeCollection:
    def __init__(self):
        self._data = {}
        self._order = []
        self.query_calls = []

    def count(self):
        return len(self._order)

    def _write(self, item_id, embedding, document, metadata, upsert):
        if item_id in self._data:
            if not upsert:
                raise KeyError(f"duplicate id: {item_id}")
            self._data[item_id] = {
                "embedding": embedding,
                "document": document,
                "metadata": metadata,
            }
            return
        self._order.append(item_id)
        self._data[item_id] = {
            "embedding": embedding,
            "document": document,
            "metadata": metadata,
        }

    def add(self, ids, embeddings=None, documents=None, metadatas=None, **kwargs):
        if embeddings is None:
            raise AssertionError("add must receive explicit embeddings")
        for index, item_id in enumerate(ids):
            self._write(
                item_id,
                embeddings[index],
                documents[index],
                metadatas[index],
                upsert=False,
            )

    def upsert(self, ids, embeddings=None, documents=None, metadatas=None, **kwargs):
        if embeddings is None:
            raise AssertionError("upsert must receive explicit embeddings")
        for index, item_id in enumerate(ids):
            self._write(
                item_id,
                embeddings[index],
                documents[index],
                metadatas[index],
                upsert=True,
            )

    def get(self, **kwargs):
        return {
            "ids": list(self._order),
            "documents": [self._data[item_id]["document"] for item_id in self._order],
            "metadatas": [self._data[item_id]["metadata"] for item_id in self._order],
            "embeddings": [self._data[item_id]["embedding"] for item_id in self._order],
        }

    def query(self, query_embeddings=None, n_results=3, **kwargs):
        self.query_calls.append(
            {"query_embeddings": query_embeddings, "n_results": n_results, "kwargs": kwargs}
        )
        if query_embeddings is None:
            raise AssertionError("query must receive explicit query_embeddings")
        if kwargs.get("query_texts"):
            raise AssertionError("query must not rely on query_texts")

        query = query_embeddings[0]
        ranked = sorted(
            (
                (_cosine_distance(query, self._data[item_id]["embedding"]), item_id)
                for item_id in self._order
            ),
            key=lambda item: item[0],
        )[:n_results]

        return {
            "ids": [[item_id for _, item_id in ranked]],
            "documents": [
                [self._data[item_id]["document"] for _, item_id in ranked]
            ],
            "metadatas": [
                [self._data[item_id]["metadata"] for _, item_id in ranked]
            ],
            "distances": [[distance for distance, _ in ranked]],
        }


class FakeClient:
    def __init__(self, *args, **kwargs):
        self.collections = {}

    def get_or_create_collection(self, name, metadata=None):
        if name not in self.collections:
            self.collections[name] = FakeCollection()
        return self.collections[name]
