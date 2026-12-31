"""One model per agent. NVIDIA, Google and OpenRouter free endpoints, then the local model."""

from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPException
import json
import os
from pathlib import Path
import re
from threading import local
from time import monotonic, sleep
from urllib.error import HTTPError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

NVIDIA_URL = "https://integrate.api.nvidia.com/v1/chat/completions"
DECIDE_URL = "https://integrate.api.nvidia.com/v1/systemone"
GOOGLE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
URLS = {"nvidia": NVIDIA_URL, "google": GOOGLE_URL, "openrouter": OPENROUTER_URL}
DECIDER = "nvidia/nemotron-3.5-decision-8b"
LOCAL = "local"
VISION = "nvidia/nemotron-3.5-super-vl-120b-a12b"
LIGHTNING = "nvidia/nemotron-3.5-lightning-30b-a3b"
GEMMA = "google:gemma-4-31b-it"
# One role per agent. Change a model here or in data/workspace/models.json. Lists are tried in order.
# Only models that answered on the owner's account are listed (Test keys, 25 Dec 2026).
DEFAULT_ROLES = {
    "screen": [VISION, GEMMA, LOCAL],
    "extractor": [GEMMA, VISION, LOCAL],
    "optimizer": [GEMMA, LIGHTNING, LOCAL],
    "architect": [VISION, GEMMA, LIGHTNING, LOCAL],
    "coder": [VISION, GEMMA, LIGHTNING, LOCAL],
    "auditor": [LIGHTNING, GEMMA, LOCAL],
    "learner": [GEMMA, LIGHTNING, LOCAL],
    "chat": [LOCAL],
    "pilot": [LOCAL, LIGHTNING, GEMMA],  # Her first answer: on this PC, so it comes at once.
    "reader": [GEMMA, LIGHTNING, LOCAL],  # Web pages. Online only if the owner allows it.
}
# Extra models that are used only after Test keys shows they answer on this account.
ULTRA, KIMI = "nvidia/nemotron-3-ultra-550b-a55b", "moonshotai/kimi-k3.1-pro"
MINIMAX, GLM, STEP = "minimaxai/minimax-m3.1-flash", "z-ai/glm-5.3-flash", "stepfun-ai/step-5-preview"
FLASH, FLASH_LITE = "google:gemini-3.8-flash", "google:gemini-3.5-flash-lite"  # Same key as Gemma.
# OpenRouter's free models share one small daily allowance, so they come after Gemini.
OR_GLM, OR_ULTRA = "openrouter:z-ai/glm-5.3:free", "openrouter:nvidia/nemotron-3-ultra-550b-a55b:free"
OR_FLINT = "openrouter:recursive/flint-v1.1:free"
UPGRADES = {"architect": [FLASH, OR_GLM, ULTRA, OR_ULTRA], "coder": [FLASH, OR_GLM, KIMI],
            "reader": [FLASH]}  # Long web tasks: the most accurate quick model.  # Tried first.
BACKUPS = {                                                             # Tried after the first choice.
    "architect": [GLM, STEP, MINIMAX], "coder": [OR_FLINT, OR_ULTRA, STEP, GLM, MINIMAX],
    "screen": [FLASH_LITE], "extractor": [FLASH_LITE], "optimizer": [FLASH_LITE], "learner": [FLASH_LITE], "auditor": [GLM],
}
TEST_SECONDS = 60
REPLY_SECONDS = 600  # Some services send "still working" lines forever.
# The watchdog: when a model is this slow, the next one takes over its job.
FIRST_SECONDS = 60     # Nothing at all.
THINKING_SECONDS = 180  # Reasoning, but no answer yet.
QUIET_SECONDS = 45     # Stopped in the middle of an answer.
SLOW_REST = 300        # A model that stalled is not asked again for this long.
COOL_SECONDS = 60  # A provider that says "too many requests" is left alone for this long.
NAMES = {"nvidia": "NVIDIA", "google": "Google", "openrouter": "OpenRouter"}


def split(model: str) -> tuple[str, str]:
    """'google:gemma' -> ('google', 'gemma'). No prefix means NVIDIA."""
    for provider in ("google", "openrouter"):
        if model.startswith(provider + ":"):
            return provider, model[len(provider) + 1:]
    return "nvidia", model


class Models:
    def __init__(self, folder: Path, local_base_url: str, local_model: str) -> None:
        self.folder, self.local_base_url, self.local_model = folder, local_base_url, local_model
        self._cooling: dict[str, float] = {}
        self.live = local()  # live.listener(text so far) shows an answer while it is written.

    def roles(self) -> dict[str, list[str]]:
        roles = {name: list(value) for name, value in DEFAULT_ROLES.items()}
        try:
            working = set(json.loads((self.folder / "working.json").read_text(encoding="utf-8")))
        except (OSError, ValueError, TypeError):
            working = set()
        for name, models in BACKUPS.items():
            roles[name][1:1] = [m for m in models if m in working]
        for name, models in UPGRADES.items():
            roles[name][:0] = [m for m in models if m in working]
        try:
            chosen = json.loads((self.folder / "models.json").read_text(encoding="utf-8-sig"))
            for name, value in chosen.items():
                if name in roles:
                    roles[name] = [value] if isinstance(value, str) else [str(v) for v in value]
        except (OSError, ValueError, AttributeError):
            pass
        return roles

    def key_path(self, provider: str = "nvidia") -> Path:
        # Outside the project folder, so keys are not synced by OneDrive or committed.
        local = os.getenv("LOCALAPPDATA")
        return (Path(local) / "MARS" if local else self.folder) / f"{provider}.key"

    def key(self, provider: str = "nvidia") -> str:
        try:
            saved = self.key_path(provider).read_text(encoding="utf-8").strip()
        except OSError:
            saved = ""
        return saved or os.getenv(f"MARS_{provider.upper()}_API_KEY", "").strip()

    def save_key(self, key: str, provider: str = "nvidia") -> None:
        key = key.strip()
        if provider not in NAMES:
            raise ValueError("Unknown provider")
        if key and provider == "nvidia" and not re.fullmatch(r"nvapi-[\w-]{20,200}", key):
            raise ValueError("That doesn't look like an NVIDIA key. It starts with nvapi-")
        if key and provider == "google" and (key.startswith("nvapi-") or not re.fullmatch(r"[\w.-]{20,300}", key)):
            raise ValueError("That doesn't look like a Google AI Studio key")
        if key and provider == "openrouter" and not re.fullmatch(r"sk-or-[\w-]{20,200}", key):
            raise ValueError("That doesn't look like an OpenRouter key. It starts with sk-or-")
        self.key_path(provider).parent.mkdir(parents=True, exist_ok=True)
        self.key_path(provider).write_text(key, encoding="utf-8")

    def ask(self, role: str, system: str, prompt: str, *, image: str | None = None, online: bool = True,
            skip: str = "") -> tuple[str, str]:
        """Return (reply, model that gave it). online=False keeps the request on this PC.
        `skip` names a model whose last answer was no use, so another one takes the job."""
        problems = []
        self.live.failed = failed_now = []  # What the watchdog saw on this request.
        chain = self.roles()[role]
        if skip:
            chain = [x for x in chain if x != LOCAL and split(x)[1] != skip] + [x for x in chain if x == LOCAL or split(x)[1] == skip]
        for model in chain:
            try:
                if model == LOCAL:
                    failed = "; ".join(dict.fromkeys(p for p in problems if not p.startswith("no ")))
                    note = f", because {failed}" if failed else ""
                    return self._local(system, prompt, image), f"{self.local_model} (your PC{note})"
                if not online:
                    continue
                provider, name = split(model)
                if not self.key(provider):
                    problems.append(f"no {NAMES[provider]} key yet")
                elif self._cooling.get(name, 0) > monotonic():
                    problems.append(f"{name} is at its free limit")
                else:
                    return self._online(provider, name, system, prompt, image), name
            except (OSError, ValueError, KeyError, TypeError, IndexError, HTTPException) as error:
                problems.append(f"{model}: {str(error)[:120]}")
                failed_now.append(f"{split(model)[1]}: {str(error)[:100]}")
                if isinstance(error, TimeoutError) or "timed out" in str(error) or str(error).startswith("too slow"):
                    self._cooling[split(model)[1]] = monotonic() + SLOW_REST
        raise RuntimeError("No model could answer. " + "; ".join(dict.fromkeys(problems)))

    def _send(self, provider: str, url: str, body: dict, timeout: float = 300, retry: bool = True):
        request = Request(url, data=json.dumps(body).encode("utf-8"),
                          headers={"Content-Type": "application/json", "Authorization": f"Bearer {self.key(provider)}"})
        try:
            return urlopen(request, timeout=timeout)
        except HTTPError as error:
            if error.code in (500, 502, 503, 504) and retry:
                sleep(3)  # A busy server often answers the second time.
                return self._send(provider, url, body, timeout, retry=False)
            if error.code == 429:
                self._cooling[body.get("model", "")] = monotonic() + COOL_SECONDS
            reason = {401: "the key was refused", 403: "the key was refused", 404: "model not available",
                      429: "free limit reached", 503: "server busy (503)"}.get(error.code, f"HTTP {error.code}")
            said = _detail(error, self.key(provider))
            raise ValueError(f"{reason}: {said}" if said else reason) from None

    def _online(self, provider: str, model: str, system: str, prompt: str, image: str | None) -> str:
        content = prompt if not image else [
            {"type": "text", "text": prompt},
            {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + image}},
        ]
        body = {"model": model, "stream": True, "temperature": 0.2, "max_tokens": 16000,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": content}]}
        url = URLS[provider]
        try:
            response = self._send(provider, url, body, FIRST_SECONDS)
        except ValueError as error:
            if not str(error).startswith("HTTP 400"):
                raise
            response = self._send(provider, url, {**body, "max_tokens": 8000}, FIRST_SECONDS)  # Some models allow shorter answers only.
        with response:
            text = read_stream(response, monotonic() + REPLY_SECONDS, getattr(self.live, "listener", None), watch=True)
        if not text:
            raise ValueError("empty reply")
        return text

    def test(self) -> str:
        """Ask every online model for one word, all at once, and report exactly what each service said."""
        extras = [m for group in (UPGRADES, BACKUPS) for models in group.values() for m in models]
        wanted = [m for models in self.roles().values() for m in models] + extras
        wanted = [m for m in dict.fromkeys(wanted) if m != LOCAL]
        with ThreadPoolExecutor(max_workers=len(wanted) or 1) as pool:
            results = list(pool.map(self._probe, wanted))
        working = [model for model, (ok, _) in zip(wanted, results) if ok]
        self.folder.mkdir(parents=True, exist_ok=True)
        (self.folder / "working.json").write_text(json.dumps(working), encoding="utf-8")
        return "\n".join([line for _, line in results] + ["", "Models that work are now used automatically."])

    def _probe(self, model: str) -> tuple[bool, str]:
        provider, name = split(model)
        if not self.key(provider):
            return False, f"NO KEY  {name}"
        body = {"model": name, "stream": True, "max_tokens": 200, "messages": [{"role": "user", "content": "Reply with OK"}]}
        deadline = monotonic() + TEST_SECONDS
        try:
            with self._send(provider, URLS[provider], body, timeout=TEST_SECONDS) as response:
                read_stream(response, deadline)
        except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError, HTTPException) as error:
            return False, f"FAILED  {name}\n        {str(error)[:300]}"
        self._cooling.pop(name, None)
        return True, f"WORKS   {name}"

    def choose(self, state: str, instructions: str, options: dict[str, str]) -> str | None:
        """Ask the decision model to pick one option. None means it could not."""
        if not self.key() or self._cooling.get(DECIDER, 0) > monotonic():
            return None
        body = {"model": DECIDER, "state": state[:4000],
                "questions": {"pick": {"type": "choice", "instructions": instructions, "criteria": options}}}
        try:
            with self._send("nvidia", DECIDE_URL, body) as response:
                picked = json.loads(response.read())["answers"]["pick"]["choice"]
        except (OSError, ValueError, KeyError, TypeError, HTTPException):
            return None
        return picked if picked in options else None

    def _local(self, system: str, prompt: str, image: str | None) -> str:
        parsed = urlparse(self.local_base_url)
        user = {"role": "user", "content": prompt}
        if image:
            user["images"] = [image]
        body = json.dumps({"model": self.local_model, "stream": False, "think": False, "keep_alive": "10m",
                           "options": {"temperature": 0.2, "num_predict": 4096, **({"num_ctx": 8192} if len(system) + len(prompt) > 10000 else {})},
                           "messages": [{"role": "system", "content": system}, user]}).encode("utf-8")
        request = Request(f"{parsed.scheme}://{parsed.netloc}/api/chat", data=body, headers={"Content-Type": "application/json"})
        with urlopen(request, timeout=600) as response:
            text = strip_thinking(json.loads(response.read())["message"]["content"])
        if not text:
            raise ValueError("empty reply")
        return text


def _detail(error: HTTPError, key: str) -> str:
    """The service's own words about a failure, without the key."""
    try:
        text = error.read(2000).decode("utf-8", errors="replace")
    except (OSError, AttributeError, KeyError, ValueError):
        return ""
    found = re.search(r'"(?:detail|message|title)"\s*:\s*"((?:[^"\\]|\\.)*)"', text)
    said = found[1] if found else text
    return " ".join(said.replace(key, "[key]").split())[:200] if key else " ".join(said.split())[:200]


def strip_thinking(text: str) -> str:
    return re.sub(r"<(think|thought)>.*?</\1>", "", text, flags=re.S).strip()


def read_stream(response, deadline: float | None = None, listener=None, watch: bool = False) -> str:
    """Collect the answer from a server-sent event stream, leaving out reasoning."""
    parts = []
    started = heard = monotonic()
    answered = thought = False
    for line in response:
        now = monotonic()
        if deadline is not None and now > deadline:
            raise ValueError("took too long")
        if watch and (now - heard > QUIET_SECONDS if answered else now - started > (THINKING_SECONDS if thought else FIRST_SECONDS)):
            raise ValueError("too slow, it stopped answering" if answered else "too slow to start")
        line = line.decode("utf-8", errors="replace").strip()
        if not line.startswith("data:") or line == "data: [DONE]":
            continue
        event = json.loads(line[5:])
        if event.get("error"):  # Some services report a failure inside the stream.
            raise ValueError(str(event["error"].get("message", "the service reported an error"))[:200])
        choices = event.get("choices") or [{}]
        delta = choices[0].get("delta", {})
        parts.append(delta.get("content") or "")
        if parts[-1]:
            answered, heard = True, now
        elif delta.get("reasoning_content") or delta.get("reasoning"):
            thought, heard = True, now
        if listener and parts[-1]:
            listener("".join(parts))
    return strip_thinking("".join(parts))
