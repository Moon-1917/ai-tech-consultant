"""Bounded session context. History is never returned or sent as a retrieval query."""
from collections import OrderedDict, deque
from dataclasses import dataclass
import re
import secrets
import time

from extractive import intent, normalize
from store import database


@dataclass(frozen=True)
class Turn:
    question: str
    answer: str
    topic: str | None
    references: tuple[str, ...]


class Conversations:
    """One event-loop worker, opaque server-issued IDs and no history listing API."""

    def __init__(self, capacity=128, ttl=1800):
        self.capacity, self.ttl = capacity, ttl
        self.sessions = OrderedDict()

    def begin(self, token):
        now = time.monotonic()
        while self.sessions and now - next(iter(self.sessions.values()))[0] > self.ttl:
            self.sessions.popitem(last=False)
        root = database().resolve()
        current = self.sessions.pop((root, token), None)
        if current:
            _, history = current
        else:
            token = secrets.token_hex(16)
            history = deque(maxlen=8)
        self.sessions[root, token] = (now, history)
        if len(self.sessions) > self.capacity:
            self.sessions.popitem(last=False)
        return token, history


conversations = Conversations()
PLAN_TOPICS = {"free", "plans", "create", "member", "edit", "assign", "price", "activation"}


def resolve_message(message, history):
    """Return a standalone question, topic and optional clarification."""
    q = normalize(message)
    previous = history[-1].topic if history else None
    topic = intent(message)
    if re.fullmatch(r"(?:can i |how (?:do|can) i )?(?:make|set) (?:one of )?(?:those|these|the|that|this|it|them)"
                    r"(?: plans?)?(?: to)? free", q):
        if previous in PLAN_TOPICS:
            return "Can I make a membership plan free?", "free", None
        return message, None, "Do you mean a membership plan, a free trial, or another feature?"
    if previous == "plan_role":
        if re.fullmatch(r"(?:as )?(?:an? )?(?:administrator|admin)(?: editing a plan)?", q):
            return "How do I edit a membership plan as an admin?", "edit", None
        if re.fullmatch(r"(?:as )?(?:a )?(?:member|my own subscription|my own plan)", q):
            return "How do I change my own membership plan as a member?", "member", None
        if re.fullmatch(r"(?:assign|reassign|assigning)(?: a different)?(?: membership)? plan to a member", q):
            return "How do I assign a membership plan to a member?", "assign", None
    if re.fullmatch(r"(?:can i |how (?:do|can) i )(?:change|edit) (?:that|it|those|them)", q):
        if previous in {"create", "edit", "free"}:
            return "How do I edit a membership plan as an admin?", "edit", None
        if previous == "member":
            return "How do I change my own membership plan as a member?", "member", None
    if q in {"what happens afterward", "what happens next", "what happens afterwards", "and then"}:
        if previous in {"member", "status"}:
            return "How can a member check membership and payment status?", "status", None
    if q in {"how do i enable it", "how can i enable it", "how do i turn it on"}:
        if previous == "payments":
            return "How do I configure a payment gateway?", "payments", None
        if previous == "publishing":
            return "How do I allow members to publish posts?", "publishing", None
    if re.search(r"\b(?:it|those|that|them|afterward|afterwards)\b", q) and not topic and len(q.split()) <= 10:
        if previous in PLAN_TOPICS:
            return message, previous, "Which plan feature do you mean — pricing, upgrades, or account activation?"
        return message, previous, "Which feature or setting are you referring to, and what would you like to do?"
    if re.search(r"\bsetting\b", q) and re.search(r"\b(?:unknown|can t tell|which exact value|not sure which)\b", q):
        return message, None, "Which page are you on, and what is the label of the setting?"
    return message, topic, None
