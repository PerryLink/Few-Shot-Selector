"""CLI 测试"""

from typer.testing import CliRunner

from few_shot_selector import cli as cli_module
from few_shot_selector.cli import app, format_similarity

runner = CliRunner()


def test_format_similarity_with_zero_distance():
    assert format_similarity(0.0) == "100.0%"
    assert format_similarity(0.25) == "75.0%"
    assert format_similarity(None) == "N/A"


def test_query_renders_exact_match_as_100_percent(monkeypatch):
    class FakeSelector:
        def search_similar(self, question, n_results):
            return [
                {
                    "id": "1",
                    "question": "示例问题",
                    "answer": "示例答案",
                    "category": "示例",
                    "distance": 0.0,
                }
            ]

        def format_prompt(self, question, examples):
            return "生成的 prompt"

    monkeypatch.setattr(cli_module, "FewShotSelector", FakeSelector)

    result = runner.invoke(app, ["query", "测试问题"])

    assert result.exit_code == 0
    assert "100.0%" in result.output
    assert "N/A" not in result.output


def test_init_can_run_twice(monkeypatch):
    initialized = []

    class FakeSelector:
        def initialize_database(self, qa_pairs):
            initialized.append(len(qa_pairs))

    monkeypatch.setattr(cli_module, "FewShotSelector", FakeSelector)

    first = runner.invoke(app, ["init"])
    second = runner.invoke(app, ["init"])

    assert first.exit_code == 0
    assert second.exit_code == 0
    assert initialized == [50, 50]
