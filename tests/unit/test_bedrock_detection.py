"""Bedrock 方式（DETECTION_MODE=bedrock）の判定と、common/bedrock_client.py のテスト。

Bedrock は呼ばず、bedrock-runtime の converse の応答を MagicMock で返す。
"""
import json
from unittest.mock import MagicMock

import pytest

from app_inspect.services.violation_detector import ViolationDetector, is_bedrock_model
from common.bedrock_client import BedrockChatClient, extract_json_text


ARTICLES = {
    "articles": [
        {"id": "11-xiii", "article": "第11条(xiii)", "content": "外部コミュニティへの勧誘や宣伝広告", "category": "宣伝・勧誘"},
        {"id": "11-v", "article": "第11条(v)", "content": "宗教・マルチ商法等の勧誘行為", "category": "勧誘行為"},
        {"id": "11-xvi", "article": "第11条(xvi)", "content": "その他不適切な行為", "category": "不適切行為"},
    ]
}


@pytest.fixture
def articles_file(tmp_path):
    p = tmp_path / "articles.json"
    p.write_text(json.dumps(ARTICLES, ensure_ascii=False), encoding="utf-8")
    return str(p)


def _converse_response(text: str, in_tokens: int = 100, out_tokens: int = 20) -> dict:
    return {
        "output": {"message": {"role": "assistant", "content": [{"text": text}]}},
        "stopReason": "end_turn",
        "usage": {"inputTokens": in_tokens, "outputTokens": out_tokens, "totalTokens": in_tokens + out_tokens},
    }


# --- extract_json_text ---

@pytest.mark.parametrize(
    "raw, expected",
    [
        ('{"decision": "warn"}', {"decision": "warn"}),
        ('```json\n{"decision": "safe"}\n```', {"decision": "safe"}),
        ('判定します。\n{"decision": "warn", "reason": "x"}\n以上です。', {"decision": "warn", "reason": "x"}),
    ],
)
def test_extract_json_text(raw, expected):
    assert json.loads(extract_json_text(raw)) == expected


def test_extract_json_text_returns_input_when_no_json():
    assert extract_json_text("JSON ではない") == "JSON ではない"


# --- BedrockChatClient ---

def test_client_converts_messages_and_usage():
    runtime = MagicMock()
    runtime.converse.return_value = _converse_response('```json\n{"a": 1}\n```', in_tokens=123, out_tokens=7)
    client = BedrockChatClient(runtime=runtime)

    resp = client.chat.completions.create(
        model="us.amazon.nova-lite-v1:0",
        messages=[{"role": "system", "content": "sys"}, {"role": "user", "content": "hello"}],
        response_format={"type": "json_object"},
    )

    kwargs = runtime.converse.call_args.kwargs
    assert kwargs["modelId"] == "us.amazon.nova-lite-v1:0"
    assert kwargs["system"] == [{"text": "sys"}]
    assert kwargs["messages"] == [{"role": "user", "content": [{"text": "hello"}]}]
    assert kwargs["inferenceConfig"]["temperature"] == 0.0
    assert "response_format" not in kwargs
    assert resp.choices[0].message.content == '{"a": 1}'
    assert resp.usage.prompt_tokens == 123
    assert resp.usage.completion_tokens == 7


# --- ViolationDetector の bedrock 方式 ---

@pytest.mark.parametrize(
    "model, expected",
    [
        ("us.amazon.nova-lite-v1:0", True),
        ("amazon.nova-micro-v1:0", True),
        ("gpt-6-luna", False),
        ("", False),
    ],
)
def test_is_bedrock_model(model, expected):
    assert is_bedrock_model(model) is expected


def test_auto_mode_resolves_to_bedrock_for_nova(articles_file, monkeypatch):
    monkeypatch.delenv("DETECTION_MODE", raising=False)
    det = ViolationDetector(
        openai_client=BedrockChatClient(runtime=MagicMock()),
        judge_model="us.amazon.nova-lite-v1:0",
        articles_path=articles_file,
    )
    assert det.detection_mode == "bedrock"


def test_bedrock_mode_warn_runs_two_steps(articles_file):
    runtime = MagicMock()
    runtime.converse.side_effect = [
        _converse_response('```json\n{"decision": "warn", "candidates": ["11-xiii", "11-v", "unknown"], "reason": "勧誘"}\n```'),
        _converse_response('{"article_id": "11-xiii", "reason": "外部グループへの勧誘"}'),
    ]
    det = ViolationDetector(
        openai_client=BedrockChatClient(runtime=runtime),
        judge_model="us.amazon.nova-lite-v1:0",
        articles_path=articles_file,
        detection_mode="bedrock",
    )

    result = det.detect("WhatsApp のグループを作りました")

    assert result.is_violation is True
    assert result.method == "Bedrock"
    assert result.article_id == "11-xiii"
    assert result.category == "宣伝・勧誘"
    assert runtime.converse.call_count == 2
    # 2 回目（条文の選択）には、1 回目の候補のうち条文一覧にあるものだけが渡る
    second_prompt = runtime.converse.call_args_list[1].kwargs["messages"][0]["content"][0]["text"]
    assert "11-xiii" in second_prompt and "11-v" in second_prompt and "unknown" not in second_prompt


def test_bedrock_mode_safe_runs_one_step(articles_file):
    runtime = MagicMock()
    runtime.converse.return_value = _converse_response(
        '{"decision": "safe", "candidates": ["11-xvi"], "reason": "自己紹介"}'
    )
    det = ViolationDetector(
        openai_client=BedrockChatClient(runtime=runtime),
        judge_model="us.amazon.nova-lite-v1:0",
        articles_path=articles_file,
        detection_mode="bedrock",
    )

    result = det.detect("はじめまして")

    assert result.is_violation is False
    assert result.article_id is None
    assert runtime.converse.call_count == 1


def test_bedrock_mode_error_is_reported_as_llm_error(articles_file):
    """呼び出しの失敗は、OpenAI 版の経路B と同じく「LLM判定エラー」の理由で返る（評価では判定の失敗として数える）"""
    runtime = MagicMock()
    runtime.converse.side_effect = RuntimeError("ThrottlingException")
    det = ViolationDetector(
        openai_client=BedrockChatClient(runtime=runtime),
        judge_model="us.amazon.nova-lite-v1:0",
        articles_path=articles_file,
        detection_mode="bedrock",
    )

    result = det.detect("テスト")

    assert result.is_violation is False
    assert result.reason.startswith("LLM判定エラー")


# --- ハンドラーでのクライアントの選び方 ---

@pytest.mark.parametrize(
    "model, env_mode, expect_bedrock",
    [
        ("us.amazon.nova-lite-v1:0", None, True),
        ("gpt-6-luna", "bedrock", True),
        ("gpt-6-luna", None, False),
    ],
)
def test_inspect_handler_picks_judge_client(mocker, monkeypatch, model, env_mode, expect_bedrock):
    from app_inspect import handler

    if env_mode:
        monkeypatch.setenv("DETECTION_MODE", env_mode)
    else:
        monkeypatch.delenv("DETECTION_MODE", raising=False)
    bedrock_cls = mocker.patch("app_inspect.handler.BedrockChatClient")
    openai_cls = mocker.patch("app_inspect.handler.OpenAI")
    run = mocker.patch("app_inspect.handler.run_moderation")
    cfg = MagicMock(use_mock_openai=False, openai_model=model, openai_api_key="sk-test")
    notion = MagicMock()
    notion.query_workspace_page_id.return_value = None

    mocker.patch("app_inspect.handler.log_info")
    mocker.patch("app_inspect.handler.emit_metric")
    handler._build_moderation_executor(MagicMock(), cfg, notion, "T1")("投稿")

    used = run.call_args.args[0]
    if expect_bedrock:
        assert used is bedrock_cls.return_value
        openai_cls.assert_not_called()
    else:
        assert used is openai_cls.return_value
        bedrock_cls.assert_not_called()
