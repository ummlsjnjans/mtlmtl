import pytest

from kotobridge.providers import OllamaTranslator
from kotobridge.translation import TranslationService
from kotobridge.models import TranslationEntry


class FakeResponse:
    def __init__(self, content):
        self.content = content

    def raise_for_status(self):
        return None

    def json(self):
        return {"message": {"content": self.content}}


def test_ollama_translates_batch_with_structured_json(monkeypatch):
    captured = {}

    def fake_post(url, *, json, timeout):
        captured.update(url=url, payload=json, timeout=timeout)
        return FakeResponse('{"translations":["Good morning.","Come here."]}')

    monkeypatch.setattr("kotobridge.providers.requests.post", fake_post)
    translator = OllamaTranslator(model="test-model")
    output = translator.translate_with_context(
        ["おはよう。", "こっちへ来て。"],
        ["Dialogue · Speaker: A", "Dialogue · Speaker: B"],
        "JA", "EN-US", glossary={"先輩": "senpai"},
    )

    assert output == ["Good morning.", "Come here."]
    assert captured["url"] == "http://localhost:11434/api/chat"
    assert captured["payload"]["format"] == "json"
    assert captured["payload"]["model"] == "test-model"
    assert '"source": "おはよう。"' in captured["payload"]["messages"][0]["content"]
    assert "先輩 => senpai" in captured["payload"]["messages"][0]["content"]


def test_ollama_rejects_incomplete_batch_without_returning_partial_results(monkeypatch):
    monkeypatch.setattr(
        "kotobridge.providers.requests.post",
        lambda *args, **kwargs: FakeResponse('{"translations":["Only one"]}'),
    )
    with pytest.raises(RuntimeError, match="incomplete or malformed"):
        OllamaTranslator().translate(["A", "B"], "JA", "EN")


def test_translation_service_honors_provider_batch_size():
    class BatchTranslator:
        max_batch_size = 2

        def __init__(self):
            self.calls = []

        def translate_with_context(self, texts, contexts, source, target, glossary=None, style_notes=""):
            self.calls.append(list(texts))
            return [f"EN:{text}" for text in texts]

    translator = BatchTranslator()
    entries = [TranslationEntry.build(f"JP{i}", "script.ks", [i], "Dialogue") for i in range(5)]
    service = TranslationService(translator)
    translated, cache_hits = service.translate_entries(entries, "JA", "EN-US")

    assert (translated, cache_hits) == (5, 0)
    assert [len(batch) for batch in translator.calls] == [2, 2, 1]
    assert [entry.target for entry in entries] == [f"EN:JP{i}" for i in range(5)]


def test_translation_service_does_not_partially_apply_batch_when_placeholder_is_lost():
    class BrokenTranslator:
        max_batch_size = 2

        def translate(self, texts, source_language, target_language):
            return ["Hello [player]", "Goodbye"]

    entries = [
        TranslationEntry.build("こんにちは [player]", "scene.ks", [0], "Dialogue"),
        TranslationEntry.build("さようなら [name]", "scene.ks", [1], "Dialogue"),
    ]
    service = TranslationService(BrokenTranslator())

    with pytest.raises(ValueError, match="changed, removed, duplicated"):
        service.translate_entries(entries, "JA", "EN-US")

    assert [entry.target for entry in entries] == ["", ""]
