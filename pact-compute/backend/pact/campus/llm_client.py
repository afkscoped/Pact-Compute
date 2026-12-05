"""Small Groq client for research runs: JSON replies, a disk cache for exact replays, and polite pacing.

Every reply is cached by (model, purpose, prompt) under .local/campus-llm-cache, so experiments can be
re-run offline with identical answers (set PACT_CAMPUS_OFFLINE=1). Only GROQ_API_KEY and GROQ_MODEL are
read from the project .env; no other value is loaded and nothing is logged.
"""
import hashlib
import json
import os
import threading
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[3]
CACHE = ROOT / '.local' / 'campus-llm-cache'
URL = 'https://api.groq.com/openai/v1/chat/completions'
MIN_INTERVAL = 2.2  # seconds between calls, under the free tier's requests-per-minute limit
_lock = threading.Lock()
_last = [0.0]
stats = {'calls': 0, 'cache_hits': 0, 'failures': 0, 'rate_limited': 0}


def _settings(purpose=None):
    key = os.getenv('GROQ_API_KEY')
    model = os.getenv('GROQ_MODEL')
    # Groq's free tier caps tokens per day per model, so the LLM pricing agents can use their own model.
    agent = purpose is not None and purpose.startswith('campus-owner')
    if agent and os.getenv('GROQ_AGENT_MODEL'):
        model = os.getenv('GROQ_AGENT_MODEL')
    # An explicitly set (even empty) variable wins, so tests can disable the provider.
    if 'GROQ_API_KEY' not in os.environ:
        env = ROOT / '.env'
        if env.exists():
            try:
                from dotenv import dotenv_values
                values = dotenv_values(env)
                key = values.get('GROQ_API_KEY')
                model = model or (agent and values.get('GROQ_AGENT_MODEL')) or values.get('GROQ_MODEL')
            except Exception:
                key = None
    return key, model or 'openai/gpt-oss-20b'


def model_name(purpose=None):
    return _settings(purpose)[1]


def available():
    return bool(_settings()[0]) and os.getenv('PACT_CAMPUS_OFFLINE') != '1'


def chat_json(purpose, system, user, temperature=0.0, max_tokens=2000, reasoning=None):
    """Return (parsed JSON or None, status)."""
    key, model = _settings(purpose)
    digest = hashlib.sha256(json.dumps([model, purpose, system, user, temperature], ensure_ascii=False).encode()).hexdigest()
    path = CACHE / purpose / f'{digest}.json'
    if path.exists():
        stats['cache_hits'] += 1
        return json.loads(path.read_text(encoding='utf-8'))['reply'], 'cache'
    if not key or os.getenv('PACT_CAMPUS_OFFLINE') == '1':
        return None, 'offline'
    for attempt in range(8):
        with _lock:
            wait = MIN_INTERVAL - (time.monotonic() - _last[0])
            if wait > 0:
                time.sleep(wait)
            _last[0] = time.monotonic()
        try:
            body = {'model': model, 'temperature': temperature, 'max_completion_tokens': max_tokens,
                    'response_format': {'type': 'json_object'},
                    'messages': [{'role': 'system', 'content': system + ' Reply with one JSON object.'},
                                 {'role': 'user', 'content': user}]}
            if reasoning and 'gpt-oss' in model:
                body['reasoning_effort'] = reasoning
            elif 'qwen' in model:
                body['reasoning_effort'] = 'none'  # answer directly; thinking tokens would eat the daily budget
            response = httpx.post(URL, headers={'Authorization': 'Bearer ' + key}, timeout=httpx.Timeout(45, connect=8, read=45), json=body)
        except httpx.HTTPError:
            stats['failures'] += 1
            time.sleep(3 * (attempt + 1))
            continue
        if response.status_code == 429:
            stats['rate_limited'] += 1
            try:
                pause = float(response.headers.get('retry-after', '20'))
            except ValueError:
                pause = 20.0
            time.sleep(min(65.0, max(5.0, pause)))
            continue
        if response.status_code >= 400:
            stats['failures'] += 1
            return None, f'http_{response.status_code}'
        stats['calls'] += 1
        try:
            reply = json.loads(response.json()['choices'][0]['message']['content'])
        except (ValueError, KeyError, IndexError, TypeError):
            stats['failures'] += 1
            return None, 'bad_json'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({'model': model, 'purpose': purpose, 'reply': reply}, ensure_ascii=False), encoding='utf-8')
        return reply, 'live'
    return None, 'gave_up'
