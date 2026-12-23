import json

import httpx
import pytest

from app.core.settings import Settings
from app.domain.question import EvidenceChunk
from app.services.model_provider import (
    FakeModelProvider,
    ModelProviderError,
    UnavailableModelProvider,
)
from app.services.model_provider_factory import create_model_provider
from app.services.openai_compatible_provider import (
    OpenAICompatibleModelProvider,
    _align_choice_answer,
)


def _evidence() -> EvidenceChunk:
    return EvidenceChunk(
        id="evidence-1",
        course_id="course-1",
        material_id="material-1",
        material_version=1,
        unit_key="chapter:1:unit:1",
        location={"page": 3},
        text="二阶行列式 |a b; c d| 的值为 ad−bc。",
    )


def _draft_payload(evidence_id="evidence-1"):
    return {
        "type_name": "计算题",
        "control": "long_text",
        "text": "根据材料说明二阶行列式的计算公式。",
        "points": "2",
        "difficulty": "基础",
        "answer": "ad-bc",
        "explanation": "材料指出结果为 ad−bc。",
        "focus_id": "focus-1",
        "evidence_ids": [evidence_id],
        "answer_evidence_ids": [evidence_id],
        "explanation_evidence_ids": [evidence_id],
        "options": [],
        "rubric": [{"name": "公式正确", "points": "2"}],
    }


def _provider(handler, *, api_key="test-secret-token", **overrides):
    options = {
        "max_rate_limit_retries": 0,
        "sleep": lambda _seconds: None,
    }
    options.update(overrides)
    return OpenAICompatibleModelProvider(
        base_url="https://model.example/v1/",
        api_key=api_key,
        model="test-model",
        timeout_seconds=5,
        connect_timeout_seconds=2,
        transport=httpx.MockTransport(handler),
        **options,
    )


def test_openai_compatible_provider_uses_explicit_proxy(monkeypatch):
    captured = {}

    class DummyClient:
        def __init__(self, **kwargs):
            captured.update(kwargs)

        def close(self):
            pass

    monkeypatch.setattr(httpx, "Client", DummyClient)
    provider = OpenAICompatibleModelProvider(
        base_url="https://model.example/v1/",
        api_key="test-secret-token",
        model="test-model",
        proxy_url="http://127.0.0.1:7897",
    )
    assert captured["proxy"] == "http://127.0.0.1:7897"
    assert captured["trust_env"] is False
    provider.close()


def test_model_provider_factory_uses_only_the_explicit_configured_provider():
    assert isinstance(create_model_provider(Settings(model_provider="fake")), FakeModelProvider)
    assert isinstance(
        create_model_provider(Settings(model_provider="unavailable")), UnavailableModelProvider
    )

    provider = create_model_provider(
        Settings(
            model_provider="openai-compatible",
            model_api_key="factory-test-token",
            model_name="local-test-model",
        )
    )
    assert isinstance(provider, OpenAICompatibleModelProvider)
    assert provider._client.headers["Authorization"] == "Bearer factory-test-token"
    provider.close()


def test_openai_compatible_provider_sends_only_selected_evidence_and_parses_response():
    evidence = _evidence()
    captured = {}

    def handler(request: httpx.Request):
        captured["request"] = request
        captured["payload"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {"content": json.dumps(_draft_payload(), ensure_ascii=False)},
                    }
                ]
            },
        )

    provider = _provider(handler)
    try:
        draft = provider.generate_json(
            {"type": "object", "properties": {"text": {"type": "string"}}},
            [evidence],
            {"control": "long_text", "points_per_question": "2"},
        )
    finally:
        provider.close()

    assert draft.text == "根据材料说明二阶行列式的计算公式。"
    assert draft.evidence_ids == (evidence.id,)
    assert str(captured["request"].url) == "https://model.example/v1/chat/completions"
    assert captured["request"].headers["Authorization"] == "Bearer test-secret-token"
    assert captured["payload"]["model"] == "test-model"
    assert captured["payload"]["response_format"] == {"type": "json_object"}
    user_message = captured["payload"]["messages"][1]["content"]
    assert evidence.text in user_message


def test_provider_rejects_foreign_evidence_without_exposing_material_or_key():
    provider = _provider(
        lambda _request: httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {"content": json.dumps(_draft_payload("foreign-id"))},
                    }
                ]
            },
        )
    )
    try:
        with pytest.raises(ModelProviderError) as error:
            provider.generate_json({}, [_evidence()], {"control": "long_text"})
    finally:
        provider.close()

    assert "test-secret-token" not in str(error.value)
    assert "二阶行列式" not in str(error.value)


def test_provider_maps_timeouts_to_a_safe_error_without_chaining_transport_details():
    def timeout(request):
        raise httpx.ReadTimeout("transport failed for secret", request=request)

    provider = _provider(timeout)
    try:
        with pytest.raises(ModelProviderError, match="响应超时") as error:
            provider.generate_json({}, [_evidence()], {"control": "long_text"})
    finally:
        provider.close()

    assert error.value.__suppress_context__ is True
    assert "test-secret-token" not in str(error.value)
    assert "secret" not in str(error.value)


@pytest.mark.parametrize(
    ("status_code", "expected"),
    [
        (401, "认证失败"),
        (429, "当前繁忙"),
        (503, "暂时不可用"),
        (400, "HTTP 400"),
    ],
)
def test_provider_maps_http_errors_without_returning_provider_body(status_code, expected):
    provider = _provider(
        lambda _request: httpx.Response(
            status_code,
            json={"error": "sensitive-provider-detail test-secret-token"},
        )
    )
    try:
        with pytest.raises(ModelProviderError, match=expected) as error:
            provider.generate_json({}, [_evidence()], {"control": "long_text"})
    finally:
        provider.close()

    assert "test-secret-token" not in str(error.value)
    assert "sensitive-provider-detail" not in str(error.value)


def test_provider_retries_rate_limits_with_retry_after_and_paces_later_calls():
    calls = 0
    sleeps: list[float] = []
    evidence = _evidence()

    def handler(_request: httpx.Request):
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(429, headers={"Retry-After": "7"}, json={"error": "busy"})
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {"content": json.dumps(_draft_payload(), ensure_ascii=False)},
                    }
                ]
            },
        )

    provider = _provider(handler, max_rate_limit_retries=2, sleep=sleeps.append)
    try:
        first = provider.generate_json({}, [evidence], {"control": "long_text"})
        second = provider.generate_json({}, [evidence], {"control": "long_text"})
    finally:
        provider.close()

    assert first.text
    assert second.text
    assert calls == 3
    assert sleeps[0] == 7.0
    # After observing a 429, subsequent requests are paced to stay under the limit.
    assert any(delay > 0 for delay in sleeps[1:])


def test_provider_accepts_fenced_json_with_extra_fields_and_trailing_comma():
    evidence = _evidence()
    payload = {**_draft_payload(), "model_note": "ignore me"}
    raw = json.dumps(payload, ensure_ascii=False)
    fenced = "```json\n" + raw[:-1] + ",}\n```"
    provider = _provider(
        lambda _request: httpx.Response(
            200,
            json={
                "choices": [
                    {"finish_reason": "stop", "message": {"content": fenced}}
                ]
            },
        )
    )
    try:
        draft = provider.generate_json({}, [evidence], {"control": "long_text"})
    finally:
        provider.close()

    assert draft.text == "根据材料说明二阶行列式的计算公式。"


def test_provider_surfaces_safe_domain_feedback_for_retry():
    payload = {**_draft_payload(), "evidence_ids": []}
    provider = _provider(
        lambda _request: httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {"content": json.dumps(payload, ensure_ascii=False)},
                    }
                ]
            },
        )
    )
    try:
        with pytest.raises(ModelProviderError, match="题目必须引用证据片段"):
            provider.generate_json({}, [_evidence()], {"control": "long_text"})
    finally:
        provider.close()


def test_choice_answer_text_is_aligned_with_exact_option_strings():
    payload = {
        "control": "multi_select",
        "options": [
            "算法具有有穷性",
            "算法具有确定性",
            "算法具有可行性",
            "算法不需要输入",
        ],
        "answer": ["算法具有有穷性。", "算法具有可行性！"],
    }
    _align_choice_answer(payload)
    assert payload["answer"] == ["算法具有有穷性", "算法具有可行性"]

    payload["answer"] = ["算法具有有穷性", "材料中没有的选项"]
    _align_choice_answer(payload)
    assert payload["answer"] == ["算法具有有穷性"]


def test_provider_rejects_truncated_or_invalid_json():
    for finish_reason, content in [("length", "{}"), ("stop", "not-json")]:
        provider = _provider(
            lambda _request, reason=finish_reason, output=content: httpx.Response(
                200,
                json={
                    "choices": [
                        {"finish_reason": reason, "message": {"content": output}}
                    ]
                },
            )
        )
        try:
            with pytest.raises(ModelProviderError):
                provider.generate_json({}, [_evidence()], {"control": "long_text"})
        finally:
            provider.close()


def test_model_check_never_generates_or_sends_material():
    def handler(request):
        assert request.method == "GET"
        assert request.url.path == "/v1/models"
        assert not request.content
        return httpx.Response(200, json={"data": [{"id": "test-model"}]})

    assert _provider(handler).check_connection()["available"] is True
    failed = _provider(lambda _: httpx.Response(401, text="secret")).check_connection()
    assert not failed["available"] and "secret" not in str(failed)
