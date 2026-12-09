"""Amazon Bedrock の Converse API を、openai.OpenAI と同じ呼び方で使うための薄いクライアント。

ViolationDetector の経路B（_judge_by_chat_pipeline と _choose_article）は、クライアントの
chat.completions.create(model=..., messages=..., response_format=...) だけを使う。
このクライアントはその呼び方を受け付け、Bedrock の Converse API で判定させる。
判定の処理そのものは OpenAI 版と同じコードを通るので、モデルの違いだけを比べられる。

Bedrock の Converse API には OpenAI の response_format（json_schema の strict）に当たる指定がない。
そのため、プロンプトの「JSON だけを出力する」という指示に頼り、応答の本文から JSON を取り出す。
取り出せないときは、OpenAI 版で JSON が壊れていたときと同じく、呼び出し元の例外の扱いに任せる。
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Optional

DEFAULT_REGION = "us-east-1"
DEFAULT_MAX_TOKENS = 1024
DEFAULT_TEMPERATURE = 0.0

_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL)


def extract_json_text(text: str) -> str:
    """応答の本文から JSON の部分を取り出す。

    Nova は JSON を ```json のコードブロックで囲んだり、前後に説明を足したりすることがある。
    次の順に試し、最初に json.loads できたものを返す。どれも読めなければ元の文字列をそのまま返す。
      1. 本文全体
      2. コードブロックの中身
      3. 最初の { から最後の } まで
    """
    s = (text or "").strip()
    candidates = [s]
    m = _FENCE_RE.search(s)
    if m:
        candidates.append(m.group(1).strip())
    start, end = s.find("{"), s.rfind("}")
    if start != -1 and end > start:
        candidates.append(s[start:end + 1])
    for c in candidates:
        try:
            json.loads(c)
            return c
        except (json.JSONDecodeError, ValueError):
            continue
    return s


@dataclass
class _PromptTokensDetails:
    cached_tokens: int = 0


@dataclass
class _Usage:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    prompt_tokens_details: _PromptTokensDetails = field(default_factory=_PromptTokensDetails)


@dataclass
class _Message:
    content: str
    role: str = "assistant"


@dataclass
class _Choice:
    message: _Message
    finish_reason: Optional[str] = None
    index: int = 0


@dataclass
class ChatCompletion:
    """openai の ChatCompletion のうち、ViolationDetector と評価の記録が使う部分だけを持つ"""
    choices: list
    usage: _Usage
    model: str


def _to_converse_messages(messages: list[dict]) -> tuple[list[dict], list[dict]]:
    """OpenAI 形式の messages を、Converse API の system と messages に分ける"""
    system: list[dict] = []
    out: list[dict] = []
    for m in messages:
        role = m.get("role")
        content = m.get("content") or ""
        if role == "system":
            system.append({"text": content})
        elif role in ("user", "assistant"):
            out.append({"role": role, "content": [{"text": content}]})
        else:
            raise ValueError(f"unsupported role: {role}")
    return system, out


class _Completions:
    def __init__(self, owner: "BedrockChatClient"):
        self._owner = owner

    def create(self, *, model: str, messages: list[dict], response_format: Any = None, **_: Any) -> ChatCompletion:
        # response_format は Converse API に渡せないので使わない（モジュールの説明を参照）
        system, conv_messages = _to_converse_messages(messages)
        kwargs: dict = {
            "modelId": model,
            "messages": conv_messages,
            "inferenceConfig": {
                "maxTokens": self._owner.max_tokens,
                "temperature": self._owner.temperature,
            },
        }
        if system:
            kwargs["system"] = system
        resp = self._owner.runtime.converse(**kwargs)

        parts = resp.get("output", {}).get("message", {}).get("content", []) or []
        text = "".join(p.get("text", "") for p in parts if isinstance(p, dict))
        u = resp.get("usage", {}) or {}
        usage = _Usage(
            prompt_tokens=int(u.get("inputTokens", 0) or 0),
            completion_tokens=int(u.get("outputTokens", 0) or 0),
            total_tokens=int(u.get("totalTokens", 0) or 0),
            prompt_tokens_details=_PromptTokensDetails(cached_tokens=int(u.get("cacheReadInputTokens", 0) or 0)),
        )
        return ChatCompletion(
            choices=[_Choice(message=_Message(content=extract_json_text(text)), finish_reason=resp.get("stopReason"))],
            usage=usage,
            model=model,
        )


class _Chat:
    def __init__(self, owner: "BedrockChatClient"):
        self.completions = _Completions(owner)


class BedrockChatClient:
    """openai.OpenAI の代わりに ViolationDetector へ渡すクライアント。

    runtime を渡さなければ boto3 で bedrock-runtime のクライアントを作る。
    認証は boto3 の通常の解決順（環境変数・プロファイル・Lambda の実行ロール）に従う。
    """

    # ViolationDetector の decisions 方式は api_key を読むが、bedrock 方式では使わない
    api_key: Optional[str] = None

    def __init__(
        self,
        runtime: Any = None,
        region_name: Optional[str] = None,
        temperature: float = DEFAULT_TEMPERATURE,
        max_tokens: int = DEFAULT_MAX_TOKENS,
    ):
        if runtime is None:
            import boto3
            from botocore.config import Config

            runtime = boto3.client(
                "bedrock-runtime",
                region_name=region_name or DEFAULT_REGION,
                config=Config(retries={"max_attempts": 3, "mode": "standard"}, read_timeout=60),
            )
        self.runtime = runtime
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.chat = _Chat(self)
