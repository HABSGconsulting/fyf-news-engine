"""Model router: tries each (model, key) pair in turn until one gives a usable reply.

A busy or retired model costs one attempt, not a 60-second wait. Waiting happens
only when the whole list has failed. Every failure is counted so that run_log.json
shows what happened without opening the GitHub step logs.
"""
import os
import time
from collections import Counter

import yaml

_CONFIG_PATH = os.path.join("config", "models.yaml")


class BadReply(Exception):
    """The model answered, but nothing in the answer could be used."""


def classify(err: Exception) -> str:
    text = f"{type(err).__name__} {err}"
    if isinstance(err, BadReply):
        return "bad_reply"
    if "429" in text or "RESOURCE_EXHAUSTED" in text:
        return "429"
    if "503" in text or "UNAVAILABLE" in text:
        return "503"
    if "404" in text or "NOT_FOUND" in text:
        return "not_found"
    if "imeout" in text or "DEADLINE" in text or "504" in text:
        return "timeout"
    return "other"


def load_keys() -> list:
    names = ["GEMINI_API_KEY", "GEMINI_API_KEY_2", "GEMINI_API_KEY_3", "GEMINI_API_KEY_4"]
    keys = []
    for name in names:
        value = os.environ.get(name, "").strip()
        if value and value not in keys:
            keys.append(value)
    return keys


def _genai_call(key: str, model: str, system_prompt: str, user_prompt: str, timeout_sec: int) -> str:
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=key, http_options=types.HttpOptions(timeout=timeout_sec * 1000))
    response = client.models.generate_content(
        model=model,
        contents=user_prompt,
        config=types.GenerateContentConfig(
            system_instruction=system_prompt,
            response_mime_type="application/json",
            temperature=0.3,
        ),
    )
    return response.text


def _genai_models(key: str) -> set:
    from google import genai

    return {m.name.split("/")[-1] for m in genai.Client(api_key=key).models.list()}


class Router:
    def __init__(self, config=None, keys=None, call=_genai_call, sleep=time.sleep, clock=time.monotonic):
        if config is None:
            with open(_CONFIG_PATH, encoding="utf-8") as f:
                config = yaml.safe_load(f)
        self.config = config
        self.keys = load_keys() if keys is None else keys
        self._call = call
        self._sleep = sleep
        self._clock = clock
        self._started = clock()
        self.stats = Counter()
        self.retired = set()   # models Google says do not exist
        self.busy = Counter()  # models that returned 503 are tried later

    def check_models(self, list_models=_genai_models) -> list:
        """Ask Google which models exist. Returns configured names that are missing."""
        try:
            available = list_models(self.keys[0])
        except Exception as e:
            print(f"[AI] Could not list models ({type(e).__name__}); using the configured list.")
            return []
        wanted = {m for chain in self.config["chains"].values() for m in chain}
        missing = sorted(wanted - available)
        for model in missing:
            print(f"::warning::Model {model} in config/models.yaml is no longer offered by Google.")
        if len(missing) < len(wanted):
            self.retired.update(missing)
        return missing

    def out_of_time(self) -> bool:
        return self._clock() - self._started > self.config.get("run_budget_sec", 840)

    def _pairs(self, task: str) -> list:
        chain = [m for m in self.config["chains"][task] if m not in self.retired]
        chain.sort(key=lambda m: self.busy[m])  # stable: config order when nothing is busy
        keys = self.keys[1:] + self.keys[:1] if task == "policy" and len(self.keys) > 1 else self.keys
        return [(model, key) for model in chain for key in keys]

    def generate(self, task: str, system_prompt: str, user_prompt: str, parse):
        """Return parse(reply) from the first attempt that works, else None."""
        if not self.keys:
            raise EnvironmentError("GEMINI_API_KEY is not set. Add it to GitHub Secrets.")
        rounds = self.config.get("rounds", 3)
        waits = self.config.get("round_waits_sec", [20, 60])
        exhausted = set()
        for round_no in range(rounds):
            if round_no:
                self._sleep(waits[min(round_no - 1, len(waits) - 1)])
            for model, key in self._pairs(task):
                if (model, key) in exhausted or model in self.retired:
                    continue
                if self.out_of_time():
                    print(f"  [AI:{task}] Run time budget used up; leaving these items for the next run.")
                    self.stats["out_of_time"] += 1
                    return None
                try:
                    self.stats[f"call {model}"] += 1
                    reply = self._call(key, model, system_prompt, user_prompt,
                                       self.config.get("request_timeout_sec", 90))
                    result = parse(reply)
                    print(f"  [AI:{task}] ok with {model}")
                    return result
                except Exception as e:
                    kind = classify(e)
                    self.stats[f"{kind} {model}"] += 1
                    print(f"  [AI:{task}] {model}: {kind} ({str(e)[:160]})")
                    if kind == "503":
                        self.busy[model] += 1
                    elif kind == "429":
                        exhausted.add((model, key))
                    elif kind == "not_found":
                        self.retired.add(model)
        self.stats[f"gave_up {task}"] += 1
        return None
