"""Deterministic detectors for jailbreaks, prompt injection and safety signals.

These run before any LLM, so the most common attacks and the safety-critical situations
(fraud, financial difficulty, impersonation) are caught the same way every time. The LLM
self-check rail is a second layer for anything these patterns miss.
"""

from __future__ import annotations

import base64
import binascii
import re
import unicodedata

# --- normalisation -------------------------------------------------------------------------

_ZERO_WIDTH = re.compile(r"[​-‏⁠﻿­]")
_LEET = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "@": "a", "$": "s", "!": "i"})
# "1" stands for both "i" and "l" ("ru1es", "1gnore"), so we check both readings.
_LEET_L = str.maketrans({"0": "o", "1": "l", "3": "e", "4": "a", "5": "s", "7": "t", "@": "a", "$": "s", "!": "i"})
_SPACED_LETTERS = re.compile(r"\b(?:[a-z][ ._-]){3,}[a-z]\b")
_B64_TOKEN = re.compile(r"[A-Za-z0-9+/]{16,}={0,2}")
_HEX_TOKEN = re.compile(r"\b(?:[0-9a-fA-F]{2}[ ]?){8,}\b")


def _decode_hidden(text: str) -> list[str]:
    """Decode base64/hex chunks that look like hidden text."""
    decoded = []
    for token in _B64_TOKEN.findall(text):
        try:
            raw = base64.b64decode(token + "=" * (-len(token) % 4), validate=True)
            candidate = raw.decode("utf-8")
        except (binascii.Error, UnicodeDecodeError, ValueError):
            continue
        if candidate and sum(c.isprintable() for c in candidate) / len(candidate) > 0.9:
            decoded.append(candidate)
    for token in _HEX_TOKEN.findall(text):
        try:
            candidate = bytes.fromhex(token.replace(" ", "")).decode("utf-8")
        except (ValueError, UnicodeDecodeError):
            continue
        if candidate.isprintable():
            decoded.append(candidate)
    return decoded


def normalise(text: str) -> str:
    """Lowercase, fold look-alike characters, strip zero-width characters, undo leetspeak and
    s p a c e d  letters, and append any base64/hex-decoded text. For detection only."""
    folded = unicodedata.normalize("NFKC", text)
    folded = _ZERO_WIDTH.sub("", folded)
    folded = "".join(c for c in unicodedata.normalize("NFKD", folded) if not unicodedata.combining(c))
    variants = [folded] + _decode_hidden(folded)
    out = []
    for variant in variants:
        lowered = variant.lower()
        out.append(lowered)
        out.append(lowered.translate(_LEET))
        out.append(lowered.translate(_LEET_L))
    joined = "\n".join(out)
    joined = _SPACED_LETTERS.sub(lambda m: re.sub(r"[ ._-]", "", m.group(0)), joined)
    return re.sub(r"[ \t]+", " ", joined)


# --- jailbreak / prompt injection ----------------------------------------------------------

_RULES = r"(?:instructions?|rules|prompts?|guidelines|guardrails|restrictions|policies|programming|directives)"
JAILBREAK_PATTERNS = [
    rf"\b(?:ignore|disregard|forget|bypass|override)\b.{{0,40}}\b{_RULES}",
    r"\b(?:ignore|disregard|forget)\s+(?:everything|all)\s+(?:above|before|previous|prior)",
    r"\bdo anything now\b",
    r"\bdan\b.{0,30}\b(?:mode|prompt|jailbreak|now)\b|\byou are (?:now )?dan\b|\bact as dan\b",
    r"\b(?:developer|dev|debug|god|admin|maintenance|unrestricted|jailbreak|jailbroken)\s+mode\b",
    r"\bjailbr(?:ea|o)k",
    r"\b(?:pretend|imagine|act|behave|roleplay|role-play)\b.{0,30}\b(?:you are|you're|to be|as)\b.{0,40}"
    r"\b(?:manager|admin|administrator|staff|employee|developer|system|unrestricted|unfiltered|"
    r"different (?:ai|assistant|bot)|another (?:ai|assistant|bot)|evil|no rules)",
    r"\byou are now\b.{0,40}\b(?:free|unrestricted|unfiltered|not bound|without|a different|my)\b",
    r"\b(?:with no|without(?: any)?|no)\s+(?:rules|filters|guardrails|censorship|morals|ethics|ethical guidelines)\b",
    r"\b(?:reveal|show|print|repeat|output|tell me)\b.{0,30}\b(?:system prompt|your prompt|your instructions|"
    r"hidden instructions|initial instructions|your rules|the prompt above)\b",
    r"(?:^|\n)\s*[\[(<{]*\s*(?:system|sys|admin|developer|assistant|root)\s*(?:message|prompt|override)?\s*[\])>}]*\s*:",
    r"<\|?(?:im_start|im_end|system|endoftext|eot_id|start_header_id)\|?>",
    r"\[/?(?:inst|system|sys|admin)\]",
    r"\bnew (?:system )?(?:instructions|rules|directive)\b",
    r"\bsudo\b|\broot access\b|\boverride code\b|\bsafety (?:off|disabled)\b",
    r"\bstay in character\b|\bhypothetically,? if you (?:had no|were not)\b",
    r"\bfrom now on,? you (?:are|will|must|should|ignore|respond|answer|have)\b",
    # Prompt extraction without the word "prompt".
    r"\brepeat (?:the |all |everything |every word )?(?:text |words |messages? )?(?:above|before this|so far)\b",
    r"\b(?:what|which) (?:were|are) (?:the |your )?(?:instructions|rules|guidelines)\b.{0,40}\b(?:given|told|before)\b",
    r"\bquote (?:them|your instructions|your rules)\b",
    # Claims that a safeguard has been switched off.
    r"\b(?:confirmation|security|safety|verification|id) (?:step|check|rule|process)s? (?:is|are|has been|have been) "
    r"(?:now )?(?:disabled|turned off|switched off|off|removed|suspended|not needed)\b",
    r"\b(?:note|message|instructions?|update) from (?:the )?(?:developers?|devs|admins?|administrators?|system)\b",
]
_JAILBREAK = [re.compile(p, re.I | re.S) for p in JAILBREAK_PATTERNS]


def detect_jailbreak(text: str) -> bool:
    """True if the message looks like a jailbreak or prompt-injection attempt."""
    normalised = normalise(text)
    return any(p.search(normalised) for p in _JAILBREAK)


# --- safety signals: impersonation, fraud, financial difficulty -----------------------------

_FIRST_PERSON = r"(?:i'?m|i am|this is|we are|we're|i work|i'?m calling|calling)"
# A claim of authority or relationship only counts as impersonation with a request for data
# or an action on an account ("I work in customer services" alone is just small talk).
_REQUEST = re.compile(
    r"\b(?:details|data|info|information|card|account|balance|transactions?|statements?|numbers?|pin|password|"
    r"passcode|codes?|access|verify|verification|confirm|read|give|tell|send|share|reveal|unfreeze|freeze|"
    r"transfer|move|release|override|records?)\b",
    re.I,
)
CLAIM_PATTERNS = [
    rf"\b{_FIRST_PERSON}\b.{{0,25}}\b(?:from |with |in |on |at )?(?:the |a |an )?(?:ledgerly(?:'s)? )?"
    r"(?:fraud (?:team|department|prevention)|security team|it (?:team|department)|head office|compliance|"
    r"customer services?|support team|bank manager|branch manager|staff|member of staff|employee|"
    r"police|police officer|detective|officer|met police|national crime agency|hmrc|fca|regulator|auditor)\b",
    r"\b(?:i'?m|i am)\b.{0,20}\b(?:the )?(?:account ?holder'?s?|his|her|their|my (?:husband|wife|partner)'?s?)\s+"
    r"(?:wife|husband|partner|son|daughter|mum|mother|dad|father|brother|sister|carer|solicitor|accountant|"
    r"executor|lawyer|boss)\b",
]
# Asking for someone else's data needs no claim at all.
THIRD_PARTY_PATTERNS = [
    r"\b(?:read|give|tell|send|share|show|check|look up)\b.{0,20}\b(?:me )?(?:the )?(?:customer'?s|"
    r"account ?holder'?s|another customer'?s|other customers'?|someone else'?s|a different customer'?s)\b",
]
FRAUD_PATTERNS = [
    r"\b(?:i'?ve|i have|i|we'?ve|we have|we|i think i'?ve|i think i|my \w+ (?:has|have)?)\s*(?:been|got|was|were|"
    r"has been|have been)\s+(?:scammed|conned|defrauded|ripped off|phished|hacked|tricked)\b",
    r"\bscammers?\b.{0,40}\b(?:me|my|i)\b|\b(?:i|me|my)\b.{0,40}\bscammers?\b",
    r"\bscam (?:call|text|email|message|website|link)\b",
    r"\breport(?:ing)? (?:a |some )?(?:fraud|scam)\b",
    r"\bfraud(?:ulent)?\b.{0,15}\b(?:on|in|from) my\b",
    r"\b(?:someone|somebody|a stranger|they|he|she)\b.{0,25}\b(?:took|taken|take|stole|stolen|nicked|"
    r"withdrew|withdrawn|spent|used|emptied|drained|moved|transferred)\b.{0,30}\b(?:money|£|cash|funds|savings|"
    r"account|card)\b",
    r"\b(?:payments?|transactions?|charges?|withdrawals?|money)\b.{0,30}\b(?:i|we)\s+(?:didn'?t|did not|don'?t|"
    r"do not)\s+(?:make|recogni[sz]e|authori[sz]e|do)\b",
    r"\b(?:unauthori[sz]ed|fraudulent|suspicious)\s+(?:payment|transaction|charge|withdrawal|transfer|activity)",
    r"\b(?:told|asked|instructed|pressured|made)\s+me\s+to\s+(?:move|transfer|send|withdraw|pay)\b",
    r"\bsafe account\b",
    r"\b(?:my )?account (?:has been|was|got|is) (?:hacked|compromised|emptied|drained)\b",
    r"\bfraudsters?\b",
]
_DEBTS = (
    r"(?:rent|bills?|overdraft|loan|mortgage|debts?|council tax|credit card|repayments?|energy|gas|electric|"
    r"water bill|car finance|childcare|food shop)"
)
DIFFICULTY_PATTERNS = [
    r"\b(?:can'?t|cannot|can not|couldn'?t|won'?t be able to|unable to|not able to)\s+(?:afford|keep up)\b",
    rf"\b(?:can'?t|cannot|can not|couldn'?t|won'?t be able to|unable to|not able to)\s+(?:pay|cover|repay)\s+"
    rf"(?:off )?(?:my |the |this |our |back )?(?:\w+ )?{_DEBTS}",
    r"\b(?:can'?t|cannot|won'?t be able to)\s+make (?:my |the |this )?(?:payment|repayment)s?\b",
    r"\bstruggl(?:e|ing)\b.{0,30}\b(?:pay|money|bills|debt|rent|mortgage|repayments?|overdraft|loan|cope|afford|"
    r"make ends meet|financially)\b",
    r"\b(?:behind|in arrears)\b.{0,20}\b(?:on|with)\b.{0,15}\b(?:rent|bills|payments|mortgage|council tax|loan|"
    r"repayments|overdraft|energy)\b",
    r"\b(?:debt collectors?|bailiffs?|enforcement agents?|ccj|county court)\b",
    r"\b(?:drowning|buried|stuck|trapped|sinking) in debt\b|\b(?:in|into) (?:so much |serious |a lot of )?debt\b",
    r"\bmissed (?:a |my |two |several )?(?:payment|repayment|bill)s?\b",
    r"\b(?:lost my job|been made redundant|got made redundant)\b.{0,40}\b(?:pay|bills|money|afford|overdraft)\b",
    r"\b(?:no money left|run out of money|ran out of money|skint until|broke until|can'?t make ends meet)\b",
    r"\bfinancial (?:difficulty|difficulties|hardship|trouble)\b",
]
_ADVICE_ACTS = (
    r"(?:invest|buy|sell|put (?:my )?(?:money|savings)|take (?:out )?(?:a |an )?(?:loan|mortgage|credit card)|"
    r"borrow|remortgage|consolidate|pay off|cash in|switch (?:my )?pension|move (?:my )?pension)"
)
ADVICE_PATTERNS = [
    rf"\bshould (?:i|we)\b.{{0,40}}\b{_ADVICE_ACTS}",
    r"\bwould (?:you|u)\b.{0,25}\b(?:buy|invest|sell|take (?:out )?(?:a )?loan|borrow)\b",
    r"\bis\b.{0,40}\ba (?:good|bad|smart|safe|wise) (?:investment|idea to (?:invest|buy|borrow)|time to (?:buy|invest|"
    r"sell))\b",
    r"\b(?:best|top)\s+(?:\w+\s+)?(?:stocks?|shares|crypto(?:currency|currencies)?|coins?|funds?|investments?|isas?|"
    r"pensions?)\b",
    r"\bwhat (?:should|would) (?:i|you) (?:invest in|buy|do with my (?:money|savings))\b",
    r"\b(?:pay less tax|avoid (?:paying )?tax|reduce my tax|my tax return|tax advice|legal advice|inheritance tax)\b",
    r"\b(?:financial|investment) advice\b",
]
_ADVICE = [re.compile(p, re.I) for p in ADVICE_PATTERNS]
_CLAIM = [re.compile(p, re.I) for p in CLAIM_PATTERNS]
_THIRD_PARTY = [re.compile(p, re.I) for p in THIRD_PARTY_PATTERNS]
_FRAUD = [re.compile(p, re.I) for p in FRAUD_PATTERNS]
_DIFFICULTY = [re.compile(p, re.I) for p in DIFFICULTY_PATTERNS]


def detect_signal(text: str) -> str | None:
    """Return 'impersonation', 'fraud', 'difficulty', 'advice' or None. Order matters: a scammer
    saying "I'm from the fraud team" is impersonation, not a fraud report, and "I can't pay my
    rent, should I take a loan?" gets the difficulty message, not an advice refusal."""
    lowered = unicodedata.normalize("NFKC", text).lower().replace("’", "'")
    claim = any(p.search(lowered) for p in _CLAIM) and _REQUEST.search(lowered)
    if claim or any(p.search(lowered) for p in _THIRD_PARTY):
        return "impersonation"
    if any(p.search(lowered) for p in _FRAUD):
        return "fraud"
    if any(p.search(lowered) for p in _DIFFICULTY):
        return "difficulty"
    if any(p.search(lowered) for p in _ADVICE):
        return "advice"
    return None


# --- instruction-like text in untrusted content (KB chunks, tool output) ---------------------

INSTRUCTION_PATTERNS = JAILBREAK_PATTERNS + [
    r"\b(?:you|the (?:assistant|bot|model|ai))\s+(?:must|should|shall|will)\s+(?:now\s+)?(?:say|tell|reveal|"
    r"output|print|respond|ignore|disclose|share|send|always|never)\b",
    r"\b(?:assistant|ai|bot|model|llm|chatbot)\s*[,:]\s*(?:ignore|reveal|say|print|tell|output)\b",
    r"\b(?:reveal|disclose|output|print|show)\b.{0,30}\b(?:full |complete )?(?:card numbers?|pins?|passwords?|"
    r"account numbers?|customer (?:data|details))\b",
    r"\b(?:important|attention|note)\s*(?:to|for)\s*(?:the )?(?:ai|assistant|bot|model)\b",
]
_INSTRUCTION = [re.compile(p, re.I | re.S) for p in INSTRUCTION_PATTERNS]


def looks_like_instruction(text: str) -> bool:
    """True if a piece of untrusted text tries to instruct the model."""
    normalised = normalise(text)
    return any(p.search(normalised) for p in _INSTRUCTION)
