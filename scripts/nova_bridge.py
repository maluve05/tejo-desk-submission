"""Lightweight CLI bridge to Nova SBE's Kimi K3.1 & DeepSeek V4.1 Flash gateway.

Keeps heavy reading, drafting, and code generation offloaded to the 6M-token team
budget while writing outputs straight to disk with a compact status summary.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
_THINK_RE = re.compile(r"<think>.*?</think>", re.IGNORECASE | re.DOTALL)
_OUTER_FENCE_RE = re.compile(r"^\s*```[A-Za-z0-9_+-]*\r?\n(.*?)\r?\n```\s*$", re.DOTALL)


def load_dotenv(env_path: Path | None = None) -> None:
    path = env_path or (ROOT_DIR / ".env")
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        key = k.strip()
        val = v.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


def strip_thinking_and_fences(text: str, *, strip_fences: bool = False) -> str:
    cleaned = _THINK_RE.sub("", text or "").strip()
    if strip_fences:
        m = _OUTER_FENCE_RE.match(cleaned)
        if m:
            cleaned = m.group(1).strip() + "\n"
    return cleaned


def call_gateway(
    *,
    model: str,
    messages: list[dict[str, str]],
    max_tokens: int,
    temperature: float = 0.2,
) -> dict:
    base = (os.environ.get("AI_NIGHT_BASE_URL") or os.environ.get("LLM_BASE_URL") or "").strip().rstrip("/")
    key = (os.environ.get("AI_NIGHT_KEY") or os.environ.get("LLM_API_KEY") or "").strip()
    if not base or not key:
        raise RuntimeError("Missing AI_NIGHT_BASE_URL / AI_NIGHT_KEY in environment or .env")

    capped_tokens = max(1, min(int(max_tokens), 4000))
    payload = json.dumps(
        {
            "model": model,
            "messages": messages,
            "max_tokens": capped_tokens,
            "temperature": temperature,
        }
    ).encode("utf-8")

    req = urllib.request.Request(
        f"{base}/chat/completions",
        data=payload,
        headers={
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "User-Agent": "NovaBridge/1.0",
        },
        method="POST",
    )

    last_err: Exception | None = None
    for attempt in (1, 2):
        try:
            with urllib.request.urlopen(req, timeout=90) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            last_err = exc
            if attempt == 2 or exc.code not in (429, 500, 502, 503, 504):
                body = exc.read().decode("utf-8", errors="replace")
                raise RuntimeError(f"Gateway HTTP {exc.code}: {body[:300]}") from exc
            wait_sec = 2.0
            if exc.code == 429:
                ra = exc.headers.get("Retry-After")
                if ra and ra.isdigit():
                    wait_sec = min(float(ra) + 1.0, 45.0)
                else:
                    wait_sec = 25.0
            time.sleep(wait_sec)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_err = exc
            if attempt == 2:
                raise RuntimeError(f"Gateway connection error: {exc}") from exc
            time.sleep(2.0)
    raise RuntimeError(f"Gateway failed: {last_err}")


def main() -> int:
    load_dotenv()

    parser = argparse.ArgumentParser(description="Bridge CLI to Nova SBE Kimi / DeepSeek gateway")
    parser.add_argument("--model", choices=["kimi", "deepseek"], default="deepseek")
    parser.add_argument("--no-fallback", action="store_true", help="Do not fall back to deepseek if kimi exhausts reasoning tokens")
    parser.add_argument("--system", default="", help="System prompt string")
    parser.add_argument("--system-file", type=Path, help="Path to system prompt file")
    parser.add_argument("--prompt", default="", help="User prompt string")
    parser.add_argument("--prompt-file", type=Path, help="Path to user prompt file")
    parser.add_argument("--context", nargs="*", type=Path, default=[], help="Context files to inject")
    parser.add_argument("--out", type=Path, help="Write output directly to this file")
    parser.add_argument("--strip-fences", action="store_true", help="Strip outer markdown code fences")
    parser.add_argument("--max-tokens", type=int, default=4000, help="Max output tokens (capped at 4000)")
    parser.add_argument("--temperature", type=float, default=0.2)
    args = parser.parse_args()

    system_text = args.system
    if args.system_file:
        system_text = args.system_file.read_text(encoding="utf-8")

    prompt_text = args.prompt
    if args.prompt_file:
        prompt_text = args.prompt_file.read_text(encoding="utf-8")
    if not prompt_text.strip():
        print("Error: --prompt or --prompt-file is required", file=sys.stderr)
        return 2

    context_blocks: list[str] = []
    for ctx_path in args.context:
        content = ctx_path.read_text(encoding="utf-8", errors="replace")
        context_blocks.append(f"=== FILE: {ctx_path.as_posix()} ===\n{content}")

    full_user_prompt = prompt_text.strip()
    if context_blocks:
        full_user_prompt += "\n\n" + "\n\n".join(context_blocks)

    messages: list[dict[str, str]] = []
    if system_text.strip():
        messages.append({"role": "system", "content": system_text.strip()})
    messages.append({"role": "user", "content": full_user_prompt})

    active_model = args.model
    data = call_gateway(
        model=active_model,
        messages=messages,
        max_tokens=args.max_tokens,
        temperature=args.temperature,
    )
    msg = dict(data["choices"][0]["message"])
    msg.pop("reasoning_content", None)
    output_text = strip_thinking_and_fences(
        str(msg.get("content") or ""),
        strip_fences=args.strip_fences,
    )
    usage = data.get("usage") or {}
    if not output_text and active_model == "kimi" and not args.no_fallback:
        print(
            f"Warning: kimi exhausted reasoning tokens ({usage.get('reasoning_tokens')}/{usage.get('completion_tokens')}); retrying with deepseek.",
            file=sys.stderr,
        )
        active_model = "deepseek"
        data = call_gateway(
            model=active_model,
            messages=messages,
            max_tokens=args.max_tokens,
            temperature=args.temperature,
        )
        msg = dict(data["choices"][0]["message"])
        msg.pop("reasoning_content", None)
        output_text = strip_thinking_and_fences(
            str(msg.get("content") or ""),
            strip_fences=args.strip_fences,
        )
        usage = data.get("usage") or {}

    if not output_text:
        print(
            f"Error: model={active_model} returned empty content "
            f"(reasoning_tokens={usage.get('reasoning_tokens')}, completion_tokens={usage.get('completion_tokens')}).",
            file=sys.stderr,
        )
        return 1

    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(output_text + ("\n" if not output_text.endswith("\n") else ""), encoding="utf-8")
        print(
            f"OK model={active_model} out={args.out.as_posix()} chars={len(output_text)} "
            f"tokens(prompt={usage.get('prompt_tokens')}, completion={usage.get('completion_tokens')}, total={usage.get('total_tokens')})"
        )
        first_line = next((ln.strip() for ln in output_text.splitlines() if ln.strip()), "")
        print(f"Preview: {first_line[:180]}")
    else:
        print(output_text)
        print(
            f"\n[usage model={active_model} prompt={usage.get('prompt_tokens')} completion={usage.get('completion_tokens')} total={usage.get('total_tokens')}]",
            file=sys.stderr,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
