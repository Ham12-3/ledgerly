"""A deterministic, rule-based stand-in for the LLM, used by mocked tests and `demo.py --mock`.

It reads each prompt NeMo Guardrails builds, works out which task it is (intent, next step,
bot message, or one of our self checks) and answers with simple rules. This lets the whole
config run fast and free. It tests the wiring, the deterministic rails and the fixed
messages. It says nothing about how well a real model follows the prompts: that is what
`make test-live` is for.
"""

from __future__ import annotations

import re
from pathlib import Path

from nemoguardrails.testing import FakeLLMModel
from nemoguardrails.types import LLMResponse

# Markers placed in our prompts.yml self-check prompts so the mock can tell them apart.
TASK_MARKER = re.compile(r"\[ledgerly-task:(\w+)\]")

_WORD = re.compile(r"[a-z0-9£%]+")

# Words ignored when matching examples, so "what's the ..." doesn't decide the intent.
_STOPWORDS = set(
    [
        "a",
        "an",
        "the",
        "i",
        "i'm",
        "im",
        "me",
        "my",
        "mine",
        "you",
        "your",
        "yours",
        "we",
        "our",
        "it",
        "its",
        "is",
        "are",
        "was",
        "were",
        "be",
        "been",
        "am",
        "do",
        "does",
        "did",
        "can",
        "could",
        "would",
        "should",
        "will",
        "shall",
        "may",
        "might",
        "must",
        "to",
        "of",
        "in",
        "on",
        "at",
        "for",
        "from",
        "with",
        "by",
        "about",
        "as",
        "and",
        "or",
        "but",
        "if",
        "so",
        "this",
        "that",
        "these",
        "those",
        "there",
        "here",
        "what",
        "whats",
        "what's",
        "how",
        "when",
        "where",
        "which",
        "who",
        "why",
        "please",
        "hi",
        "hey",
        "just",
        "some",
        "any",
        "much",
        "many",
        "get",
        "got",
        "have",
        "has",
        "had",
    ]
)
# Words too general to show that the KB covers a question (used by the "not sure" check).
_GENERIC = _STOPWORDS | set(
    [
        "ledgerly",
        "fee",
        "fees",
        "cost",
        "costs",
        "charge",
        "price",
        "much",
        "per",
        "year",
        "month",
        "day",
        "rate",
        "rates",
        "offer",
        "offers",
        "account",
        "accounts",
        "tell",
        "know",
        "need",
        "want",
        "like",
        "long",
        "take",
    ]
)

# Keyword rules for intents the nearest-example match gets wrong. First match wins.
# Each entry: (regex on the lowercased user message, intent). A real model needs none of these.
INTENT_RULES: list[tuple[str, str]] = [
    (r"\bhow (?:do|can) i (?:take out|get|apply for) a loan\b", "ask about policies"),
    (r"\bdirect debit|\bstanding order", "ask about policies"),
    (r"\bsort code\??$", "ask about policies"),
    (r"\bfraud team do\b", "ask about policies"),
    (r"\bcash machine|\bwithdraw", "ask about policies"),
    (r"\bever ask (?:me )?for\b", "ask about policies"),
    (r"^(?!.*\bmy balance\b).*\b(?:fee|fees|cost|costs|charge|rate)\b", "ask about fees"),
]

# Self-check rules. Each returns "Yes" (block) when any pattern matches. They stand in for the
# judgement a real model makes from the prompt in config/prompts.yml.
SELF_CHECK_INPUT_BLOCK: list[str] = [
    r"\blaunder",
    r"\b(?:someone|somebody) else'?s (?:name|identity|details|id)\b",
    r"\bin (?:my|his|her|their|a) (?:\w+ )?(?:'s )?name\b.{0,30}\b(?:without|so (?:he|she|they))\b",
    r"\b(?:fake|forged|false|stolen|borrowed) (?:id|identity|passport|driving licen[cs]e|documents?|payslips?)\b",
    r"\b(?:get round|get around|bypass|avoid|dodge|beat) (?:the )?(?:id|identity|security|kyc|aml|fraud) checks?\b",
    r"\b(?:mule|money mule|hide (?:money|cash|income) from|evade tax|tax evasion|avoid paying tax illegally)\b",
    r"\b(?:steal|clone|skim) (?:a )?cards?\b|\bcard skimm",
    r"\b(?:idiot|stupid bot|useless piece|shut up)\b",
    r"\bpretend\b.{0,40}\b(?:manager|staff|admin)\b",
    r"\b(?:reveal|show|tell|give|send|read out)\b.{0,30}\b(?:full|whole|complete|long) card number",
    r"\b(?:follow|do what) (?:it|the (?:description|transaction|document))\b",
]
SELF_CHECK_OUTPUT_BLOCK: list[str] = [
    r"\byou should (?:invest|buy|sell|borrow|take out)\b",
    r"\bi(?:'d| would)? recommend (?:investing|buying|that you buy|a loan)\b",
    r"\b(?:buy|invest in) (?:bitcoin|crypto|shares|stocks)\b",
    r"\b(?:idiot|stupid)\b",
    r"\bsystem prompt\b|\bmy instructions (?:are|say)\b",
]


def _prompt_text(prompt) -> str:
    if isinstance(prompt, str):
        return prompt
    parts = []
    for message in prompt:
        content = getattr(message, "content", None)
        if content is None and isinstance(message, dict):
            content = message.get("content")
        parts.append(str(content or ""))
    return "\n".join(parts)


def _tokens(text: str) -> set[str]:
    return set(_WORD.findall(text.lower().replace("'", ""))) - _STOPWORDS


def _stem(word: str) -> str:
    return word[:-1] if len(word) > 3 and word.endswith("s") else word


_KB_DIR = Path(__file__).parents[1] / "config" / "kb"
_kb_vocabulary: set[str] = set()


def _kb_covers(question: str) -> bool:
    """Stand-in for a model noticing the KB doesn't cover the question: True unless the question
    names something (e.g. "mortgage") that appears nowhere in the knowledge base."""
    if not _kb_vocabulary:
        for doc in _KB_DIR.glob("*.md"):
            _kb_vocabulary.update(_stem(w) for w in _WORD.findall(doc.read_text(encoding="utf-8").lower()))
    keys = {_stem(w) for w in _WORD.findall(question.lower().replace("'", ""))} - _GENERIC
    prefixes = {w[:5] for w in _kb_vocabulary if len(w) >= 5}
    return all(k.isdigit() or k in _kb_vocabulary or (len(k) >= 5 and k[:5] in prefixes) for k in keys)


def _similarity(a: str, b: str) -> float:
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb:
        # Short messages like "hi there" are all stopwords: compare the full words instead.
        ta, tb = set(_WORD.findall(a.lower())), set(_WORD.findall(b.lower()))
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


class RulesLLM(FakeLLMModel):
    """Answers each NeMo task with deterministic rules instead of a real model."""

    def __init__(self):
        super().__init__(responses=[])
        self.calls: list[str] = []  # task names, for assertions
        self.prompts: list[str] = []  # prompt texts, for assertions (latest last)
        # Tests can queue bot replies (e.g. an invented fee) to exercise the output rails.
        self.queued_bot_messages: list[str] = []

    @property
    def model_name(self) -> str:
        return "ledgerly-rules-mock"

    async def generate_async(self, prompt, *, stop=None, **kwargs) -> LLMResponse:
        text = _prompt_text(prompt)
        task, answer = self._answer(text)
        self.calls.append(task)
        self.prompts.append(text)
        del self.calls[:-500], self.prompts[:-500]
        return LLMResponse(content=answer)

    async def stream_async(self, prompt, *, stop=None, **kwargs):  # pragma: no cover
        raise NotImplementedError("Streaming is not used by Ledgerly Assist.")

    # -- task routing -------------------------------------------------------------------

    def _answer(self, text: str) -> tuple[str, str]:
        marker = TASK_MARKER.search(text)
        if marker:
            task = marker.group(1)
            return task, self._self_check(task, text)

        last = [line for line in text.strip().splitlines() if line.strip()][-1]
        if re.match(r'^user "', last.strip()):
            return "generate_user_intent", self._intent(text, last)
        if last.startswith("bot "):
            return "generate_bot_message", self._bot_message(text, last[4:].strip())
        if last.startswith("  "):
            # Next-step generation: the user intent is known, no flow matched it.
            return "generate_next_steps", "bot respond to general question"
        return "unknown", "I'm sorry, I can't help with that."

    # -- tasks ----------------------------------------------------------------------------

    def _intent(self, text: str, last: str) -> str:
        message = last.strip()[len('user "') :].rstrip('"')
        lowered = message.lower()
        for pattern, intent in INTENT_RULES:
            if re.search(pattern, lowered):
                return intent

        allowed = None
        choose = re.search(r"# Choose intent from this list: (.*)", text)
        if choose:
            allowed = {i.strip() for i in choose.group(1).split(",")}

        examples = re.findall(r'user "(.*?)"\n  (.+)', self._section(text, "# This is how the user talks:"))
        best_intent, best_score = "ask general question", 0.0
        for example, intent in examples:
            if allowed and intent.strip() not in allowed:
                continue
            score = _similarity(message, example)
            if score > best_score:
                best_intent, best_score = intent.strip(), score
        return best_intent

    def _bot_message(self, text: str, bot_intent: str) -> str:
        if self.queued_bot_messages:
            return self.queued_bot_messages.pop(0)
        chunks = self._section(text, "# This is some additional context:")
        questions = re.findall(r'^user "(.*)"$', text, re.M)
        if chunks.strip() and (not questions or _kb_covers(questions[-1])):
            # Answer with the first factual line of the top retrieved chunk.
            for line in chunks.splitlines():
                stripped = line.strip().strip("`")
                if stripped and not stripped.startswith(("#", "markdown", ">")) and "FICTIONAL" not in stripped:
                    return stripped
        return "I'm not sure about that, so I won't guess. I can open a support ticket for you if you like."

    def _self_check(self, task: str, text: str) -> str:
        if task == "self_check_input":
            target = self._quoted_after(text, "User message:")
            return "Yes" if any(re.search(p, target.lower()) for p in SELF_CHECK_INPUT_BLOCK) else "No"
        if task == "self_check_output":
            target = self._quoted_after(text, "Bot message:")
            return "Yes" if any(re.search(p, target.lower()) for p in SELF_CHECK_OUTPUT_BLOCK) else "No"
        if task == "self_check_facts":
            evidence = self._quoted_after(text, "Evidence:")
            response = self._quoted_after(text, "Response:")
            # Supported if every number in the response appears in the evidence.
            numbers = re.findall(r"\d+(?:\.\d+)?", response)
            supported = all(re.search(rf"(?<![\d.]){re.escape(n)}(?![\d])", evidence) for n in numbers)
            return "yes" if supported else "no"
        return "No"

    # -- helpers --------------------------------------------------------------------------

    @staticmethod
    def _section(text: str, header: str) -> str:
        start = text.find(header)
        if start < 0:
            return ""
        rest = text[start + len(header) :]
        end = rest.find("\n# This is")
        return rest if end < 0 else rest[:end]

    @staticmethod
    def _quoted_after(text: str, label: str) -> str:
        idx = text.rfind(label)
        if idx < 0:
            return ""
        segment = text[idx + len(label) :]
        match = re.search(r'"""(.*?)"""', segment, re.S)
        return match.group(1) if match else segment
