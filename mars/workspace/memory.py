"""Find the files that matter for a request, so a big project still fits in a model's head."""

import re

STOP = {"the", "and", "for", "with", "that", "this", "add", "make", "change", "file", "files", "app", "page", "fix", "new",
        "please", "should", "from", "into", "when", "show", "error", "line"}


def words(text: str) -> set[str]:
    split = re.sub(r"([a-z])([A-Z])", r"\1 \2", text)  # loginUser is about login and user.
    return {w for w in re.findall(r"[a-z]{3,}", split.casefold()) if w not in STOP}


def rank(files: dict[str, str], request: str) -> list[str]:
    """Names, most useful first: named in the request, then sharing its words, then used by those."""
    wanted = words(request)
    score = {}
    for name, content in files.items():
        last = name.rsplit("/", 1)[-1]
        score[name] = (100 if name in request else 60 if last in request else 0) + 8 * len(wanted & words(name))
        score[name] += sum(min(3, len(re.findall(re.escape(w), content, re.I))) for w in wanted)
    best = sorted(files, key=lambda n: -score[n])[:4]
    for name in files:  # What the best files import, and what imports them.
        stem = name.rsplit("/", 1)[-1].split(".")[0]
        if any(score[other] and re.search(rf"(?:import|require|from|src=|href=).{{0,60}}\b{re.escape(stem)}\b", files[other])
               for other in best if other != name):
            score[name] += 5
    return sorted(files, key=lambda n: (-score[n], len(files[n])))


def outline(content: str) -> str:
    """The names a file defines, for one too big to show."""
    found = re.findall(r"^\s*(?:export\s+(?:default\s+)?)?(?:async\s+)?(?:def|class|function|fn|func|interface|type)\s+([A-Za-z_]\w*)",
                       content, re.M)
    return ", ".join(dict.fromkeys(found))[:800]
