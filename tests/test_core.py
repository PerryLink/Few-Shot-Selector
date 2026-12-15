"""核心功能测试（使用内存替身，不依赖 ChromaDB/模型下载）"""

import pytest

from few_shot_selector.core import FewShotSelector
from few_shot_selector.utils import DatabaseNotInitializedError

from .fakes import FakeClient, FakeModel


@pytest.fixture
def selector(tmp_path):
    # 每个测试都有自己的 tmp_path，不再共享持久化目录 .test_chroma_db。
    return FewShotSelector(
        db_path=str(tmp_path / "chroma_db"),
        client=FakeClient(),
        model=FakeModel(),
    )


SAMPLE_QA = [
    {
        "id": 1,
        "question": "如何使用Python？",
        "answer": "Python是一种编程语言",
        "category": "编程",
        "tags": ["python"],
    },
    {
        "id": 2,
        "question": "篮球比赛中什么是三分球？",
        "answer": "在三分线外投篮命中",
        "category": "体育",
        "tags": ["篮球"],
    },
]


def test_selector_initialization(selector):
    assert selector is not None
    assert selector.collection.count() == 0


def test_search_empty_database(selector):
    with pytest.raises(DatabaseNotInitializedError):
        selector.search_similar("测试问题")


def test_initialize_database_is_idempotent(selector):
    selector.initialize_database(SAMPLE_QA)
    selector.initialize_database(SAMPLE_QA)

    assert selector.collection.count() == 2

    results = selector.search_similar("Python教程", n_results=1)
    assert len(results) == 1
    assert results[0]["id"] == "1"


def test_initialize_database_upserts_existing_ids(selector):
    selector.initialize_database(SAMPLE_QA)

    updated = [dict(SAMPLE_QA[0], answer="Python 3 是一种编程语言"), SAMPLE_QA[1]]
    selector.initialize_database(updated)

    assert selector.collection.count() == 2
    results = selector.search_similar("Python教程", n_results=1)
    assert results[0]["answer"] == "Python 3 是一种编程语言"


def test_add_and_search(selector):
    selector.initialize_database(SAMPLE_QA)

    results = selector.search_similar("Python教程", n_results=1)

    assert len(results) == 1
    assert "Python" in results[0]["question"]
    assert results[0]["distance"] == pytest.approx(0.0)


def test_add_qa_pair_uses_max_numeric_id(selector):
    selector.initialize_database([SAMPLE_QA[0], dict(SAMPLE_QA[1], id=3)])

    new_id = selector.add_qa_pair("CSV 怎么读取？", "使用 pandas")

    assert new_id == "4"
    assert selector.collection.count() == 3
    assert selector.add_qa_pair("另一个问题", "另一个答案") == "5"


def test_embeddings_are_written_and_queried(selector):
    selector.initialize_database([SAMPLE_QA[0]])

    stored = selector.collection.get()["embeddings"][0]
    assert stored == [1.0, 0.0, 0.0]

    selector.search_similar("Python教程", n_results=1)
    assert selector.collection.query_calls[-1]["query_embeddings"] == [[1.0, 0.0, 0.0]]


def test_get_stats(selector):
    selector.initialize_database(SAMPLE_QA)

    stats = selector.get_stats()

    assert stats["total"] == 2
    assert stats["categories"] == {"编程": 1, "体育": 1}


def test_format_prompt(selector):
    examples = [
        {
            "question": "问题1",
            "answer": "答案1"
        }
    ]

    prompt = selector.format_prompt("新问题", examples)
    assert "问题1" in prompt
    assert "答案1" in prompt
    assert "新问题" in prompt


def test_real_chromadb_roundtrip(tmp_path):
    """有 ChromaDB 时在独立的 tmp_path 数据库上验证 upsert/查询。"""
    pytest.importorskip("chromadb")

    selector = FewShotSelector(
        db_path=str(tmp_path / "real_chroma_db"),
        model=FakeModel(),
    )
    selector.initialize_database(SAMPLE_QA)
    selector.initialize_database(SAMPLE_QA)

    assert selector.collection.count() == 2
    results = selector.search_similar("Python教程", n_results=1)
    assert results[0]["id"] == "1"
    assert selector.add_qa_pair("CSV 怎么读取？", "使用 pandas") == "3"
