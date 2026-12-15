"""核心向量检索逻辑"""

from typing import Any, Dict, List

from .utils import DatabaseNotInitializedError, EmbeddingError, validate_qa_pair


class FewShotSelector:
    """Few-shot 示例选择器"""

    def __init__(
        self,
        db_path: str = "./.chroma_db",
        model_name: str = "all-MiniLM-L6-v2",
        client: Any = None,
        model: Any = None,
    ):
        """初始化选择器

        Args:
            db_path: ChromaDB 数据库路径
            model_name: Sentence Transformer 模型名称
            client: 可选的 Chroma 客户端（测试或自定义存储后端使用）
            model: 可选的 Embedding 模型（需提供 encode 方法）
        """
        self.db_path = db_path
        self.model_name = model_name

        if client is None:
            import chromadb

            client = chromadb.PersistentClient(path=db_path)
        self.client = client

        if model is None:
            try:
                from sentence_transformers import SentenceTransformer

                model = SentenceTransformer(model_name)
            except Exception as e:
                raise EmbeddingError(f"加载 Embedding 模型失败: {e}") from e
        self.model = model

        self.collection = self.client.get_or_create_collection(
            name="qa_examples",
            metadata={"hnsw:space": "cosine"}
        )

    def _embed(self, texts: List[str]) -> List[List[float]]:
        """使用已加载的模型生成向量。

        写入和查询都显式传入同一模型生成的向量，避免 Chroma 的默认
        embedding function 与这里的模型不一致或重复加载模型。
        """
        try:
            embeddings = self.model.encode(texts)
        except Exception as e:
            raise EmbeddingError(f"生成 Embedding 失败: {e}") from e
        return [[float(value) for value in embedding] for embedding in embeddings]

    def initialize_database(self, qa_pairs: List[Dict[str, Any]]) -> None:
        """批量写入 QA 数据。

        使用 upsert，使重复执行同一份数据时不会因 ID 已存在而失败。
        """
        if not qa_pairs:
            raise ValueError("QA 数据不能为空")

        ids = []
        documents = []
        metadatas = []

        for qa in qa_pairs:
            ids.append(str(qa["id"]))
            documents.append(qa["question"])
            metadatas.append({
                "answer": qa["answer"],
                "category": qa.get("category", ""),
                "tags": ",".join(qa.get("tags", []))
            })

        embeddings = self._embed(documents)
        self.collection.upsert(
            ids=ids,
            documents=documents,
            metadatas=metadatas,
            embeddings=embeddings,
        )

    def search_similar(self, query: str, n_results: int = 3) -> List[Dict[str, Any]]:
        """搜索相似示例"""
        if not query.strip():
            raise ValueError("查询不能为空")

        if self.collection.count() == 0:
            raise DatabaseNotInitializedError("数据库为空,请先初始化")

        results = self.collection.query(
            query_embeddings=[self._embed([query])[0]],
            n_results=min(n_results, self.collection.count())
        )

        examples = []
        for i in range(len(results["ids"][0])):
            examples.append({
                "id": results["ids"][0][i],
                "question": results["documents"][0][i],
                "answer": results["metadatas"][0][i]["answer"],
                "category": results["metadatas"][0][i]["category"],
                "distance": results["distances"][0][i] if "distances" in results else None
            })

        return examples

    def format_prompt(self, query: str, examples: List[Dict[str, Any]]) -> str:
        """格式化 Prompt"""
        prompt = "以下是一些相关示例:\n\n"

        for i, ex in enumerate(examples, 1):
            prompt += f"示例 {i}:\n"
            prompt += f"问题: {ex['question']}\n"
            prompt += f"答案: {ex['answer']}\n\n"

        prompt += f"现在请回答:{query}"
        return prompt

    def get_stats(self) -> Dict[str, Any]:
        """获取数据库统计信息"""
        count = self.collection.count()

        if count > 0:
            results = self.collection.get()
            categories = {}
            for meta in results["metadatas"]:
                cat = meta.get("category", "未分类")
                categories[cat] = categories.get(cat, 0) + 1
        else:
            categories = {}

        return {"total": count, "categories": categories}

    def _next_qa_id(self) -> str:
        """生成不与现有 ID 冲突的数字字符串 ID。"""
        existing_ids = [str(item) for item in self.collection.get().get("ids", [])]
        numeric_ids = [int(item) for item in existing_ids if item.isdigit()]
        candidate = max(numeric_ids, default=0) + 1
        while str(candidate) in existing_ids:
            candidate += 1
        return str(candidate)

    def add_qa_pair(self, question: str, answer: str, category: str = "", tags: List[str] = None) -> str:
        """添加单个 QA 对"""
        if not validate_qa_pair(question, answer):
            raise ValueError("问题和答案不能为空")

        new_id = self._next_qa_id()
        embedding = self._embed([question])[0]

        self.collection.add(
            ids=[new_id],
            documents=[question],
            metadatas=[{
                "answer": answer,
                "category": category,
                "tags": ",".join(tags or [])
            }],
            embeddings=[embedding],
        )

        return new_id
