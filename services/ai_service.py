import os
import json
import logging
import functools
from pathlib import Path
import openai
import anthropic
from fastapi import UploadFile
from dotenv import load_dotenv

load_dotenv()

_log_path = Path(__file__).parent.parent / "logs" / "api.log"
_log_path.parent.mkdir(exist_ok=True)

_log = logging.getLogger("api_io")
_log.setLevel(logging.DEBUG)
if not _log.handlers:
    _fh = logging.FileHandler(_log_path, encoding="utf-8")
    _fh.setFormatter(logging.Formatter("%(asctime)s  %(message)s", datefmt="%Y-%m-%d %H:%M:%S"))
    _log.addHandler(_fh)


def log_api(func):
    @functools.wraps(func)
    async def wrapper(*args, **kwargs):
        name = func.__name__
        all_args = ", ".join([repr(a) for a in args] + [f"{k}={v!r}" for k, v in kwargs.items()])
        _log.debug("[%s] INPUT  %s", name, all_args.replace("\n", " ↵ "))
        result = await func(*args, **kwargs)
        _log.debug("[%s] OUTPUT %s", name, repr(result).replace("\n", " ↵ "))
        return result
    return wrapper


_openai_client: openai.AsyncOpenAI | None = None
_anthropic_client: anthropic.AsyncAnthropic | None = None


def init_ai():
    global _openai_client, _anthropic_client
    _openai_client = openai.AsyncOpenAI(api_key=os.environ["OPENAI_API_KEY"])
    _anthropic_client = anthropic.AsyncAnthropic(api_key=os.environ["ANTHROPIC_API_KEY"])


async def upload_document(file: UploadFile) -> str:
    """파일을 OpenAI 벡터스토어에 업로드하고 인덱싱 완료까지 대기. vector_store_id 반환."""
    import asyncio
    content = await file.read()
    vs = await _openai_client.vector_stores.create(name=f"doc_{file.filename}")
    # Files API에 업로드 후 벡터스토어에 연결
    oai_file = await _openai_client.files.create(
        file=(file.filename, content),
        purpose="assistants",
    )
    await _openai_client.vector_stores.files.create(vs.id, file_id=oai_file.id)
    # 인덱싱 완료 대기 (최대 60초, 1초 간격)
    for _ in range(60):
        vs_file = await _openai_client.vector_stores.files.retrieve(oai_file.id, vector_store_id=vs.id)
        if vs_file.status == "completed":
            break
        if vs_file.status == "failed":
            raise RuntimeError(f"벡터스토어 파일 처리 실패: {getattr(vs_file, 'last_error', '')}")
        await asyncio.sleep(1)
    return vs.id


def _build_instructions(topic: str, text_logic: str, prompt_input: str, output_prompt: str | None) -> str:
    instructions = f"""당신은 문장 데이터 생성 전문가입니다.
주제: {topic}
생성 지침:
{text_logic}

상황/맥락:
{prompt_input}"""
    if output_prompt:
        instructions += f"\n\n아래 출력 형식을 반드시 지키세요. 형식 외의 텍스트는 절대 출력하지 마세요.\n\n{output_prompt}\n\n위 형식을 벗어난 출력은 허용되지 않습니다."
    else:
        instructions += "\n\n문장만 출력하고 다른 설명은 하지 마세요."
    return instructions


@log_api
async def generate_draft(
    topic: str,
    text_logic: str,
    prompt_input: str,
    user_input: str = "",
    model_choice: str = "openai",
    vector_store_id: str | None = None,
    output_prompt: str | None = None,
) -> tuple[str, int, str]:
    """문장 초안 생성. (draft_text, tokens_used, model_name) 반환."""
    instructions = _build_instructions(topic, text_logic, prompt_input, output_prompt)
    user_content = user_input.strip() if user_input.strip() else "문장을 생성해주세요."
    if model_choice == "claude":
        response = await _anthropic_client.messages.create(
            model="claude-opus-4-6",
            max_tokens=4096,
            temperature=0.5,
            system=instructions,
            messages=[{"role": "user", "content": user_content}],
        )
        text = response.content[0].text.strip()
        tokens = response.usage.input_tokens + response.usage.output_tokens
        return text, tokens, "claude-opus-4-6"
    else:
        tools = []
        if vector_store_id:
            tools = [{"type": "file_search", "vector_store_ids": [vector_store_id]}]
        response = await _openai_client.responses.create(
            model="gpt-5.4",
            instructions=instructions,
            input=[{"role": "user", "content": user_content}],
            tools=tools if tools else openai.NOT_GIVEN,
            max_output_tokens=4096,
            temperature=0.5,
        )
        text = response.output_text.strip()
        tokens = response.usage.total_tokens
        return text, tokens, "gpt-5.4"


@log_api
async def review_sentence(sentence: str, topic: str, text_logic: str) -> tuple[str, float, int]:
    """Claude로 문장 품질 검토. (review_text, score, tokens_used) 반환."""
    prompt = f"""다음 문장을 평가해주세요.

주제: {topic}
생성 지침: {text_logic}
문장: {sentence}

아래 JSON 형식으로만 응답하세요:
{{
  "score": 0.0~1.0 사이의 품질 점수,
  "review": "간단한 검토 의견 (1~2문장)"
}}"""

    response = await _anthropic_client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=256,
        messages=[{"role": "user", "content": prompt}],
    )
    raw = response.content[0].text.strip()
    tokens = response.usage.input_tokens + response.usage.output_tokens

    if "```" in raw:
        raw = raw.split("```")[-2] if raw.count("```") >= 2 else raw
        raw = raw.lstrip("json").strip()

    try:
        data = json.loads(raw)
        score = float(data.get("score", 0.5))
        review = str(data.get("review", ""))
    except (json.JSONDecodeError, KeyError):
        score = 0.5
        review = raw[:200]

    return review, score, tokens
