"""Agent communication: FIPA ACL messages, the Message agent and the Blackboard."""

from __future__ import annotations

import itertools
from collections import deque
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

import mesa

from .ontology import ONTOLOGY_NAME


class Performative(str, Enum):
    """FIPA ACL communicative acts (speech acts) used in OutbreakCare."""
    INFORM = "INFORM"
    REQUEST = "REQUEST"
    AGREE = "AGREE"
    REFUSE = "REFUSE"
    FAILURE = "FAILURE"
    QUERY_REF = "QUERY_REF"
    CFP = "CFP"                          # call for proposals (Contract Net)
    PROPOSE = "PROPOSE"
    ACCEPT_PROPOSAL = "ACCEPT_PROPOSAL"
    REJECT_PROPOSAL = "REJECT_PROPOSAL"


_conversation_ids = itertools.count(1)


def new_conversation_id(prefix: str = "conv") -> str:
    return f"{prefix}-{next(_conversation_ids)}"


@dataclass
class ACLMessage:
    """A FIPA ACL message (main parameters of the FIPA specification)."""
    performative: Performative
    sender: str
    receiver: str
    content: dict[str, Any] = field(default_factory=dict)
    protocol: str = ""
    conversation_id: str = ""
    in_reply_to: str = ""
    ontology: str = ONTOLOGY_NAME
    language: str = "python-dict"

    def reply(self, performative: Performative, content: dict | None = None) -> "ACLMessage":
        return ACLMessage(
            performative=performative,
            sender=self.receiver,
            receiver=self.sender,
            content=content or {},
            protocol=self.protocol,
            conversation_id=self.conversation_id,
            in_reply_to=self.performative.value,
        )


class MessageAgent(mesa.Agent):
    """The Message agent (message space): delivers, times and logs all messages.

    Agents may address each other directly; the Message agent keeps the
    communication healthy: it routes messages, rejects messages to unknown
    agents and records every message for monitoring. Mesa has no agent
    communication standard, so this FIPA ACL layer is built on top of it.
    """

    name = "MessageAgent"
    agent_type = "message"
    MAX_ROUNDS = 50   # protects against endless conversations within one day

    def __init__(self, model, log_citizen_messages: bool = True):
        super().__init__(model)
        self.agents: dict[str, Any] = {}
        self.queue: deque[ACLMessage] = deque()
        self.log: list[dict] = []
        self.day = 0
        self.log_citizen_messages = log_citizen_messages
        self.counts: dict[str, int] = {}

    def register(self, agent) -> None:
        self.agents[agent.name] = agent

    def send(self, msg: ACLMessage) -> None:
        self.queue.append(msg)
        key = msg.performative.value
        self.counts[key] = self.counts.get(key, 0) + 1
        is_citizen = msg.sender.startswith("Citizen") or msg.receiver.startswith("Citizen")
        if not is_citizen or self.log_citizen_messages:
            self.log.append({
                "day": self.day,
                "performative": msg.performative.value,
                "sender": msg.sender,
                "receiver": msg.receiver,
                "protocol": msg.protocol,
                "conversation": msg.conversation_id,
                "content": _summarise(msg.content),
                "data": {k: (list(v) if isinstance(v, (list, tuple)) else v)
                         for k, v in msg.content.items()},
            })

    def dispatch(self) -> int:
        """Deliver queued messages until no agent has anything left to say."""
        delivered = 0
        rounds = 0
        while self.queue and rounds < self.MAX_ROUNDS:
            rounds += 1
            batch, self.queue = self.queue, deque()
            for msg in batch:
                receiver = self.agents.get(msg.receiver)
                if receiver is None:
                    continue
                receiver.receive(msg)
                delivered += 1
        return delivered


class Blackboard:
    """Shared board readable by every agent (situation, policy, bed status)."""

    def __init__(self):
        self.entries: dict[str, Any] = {}
        self.history: list[dict] = []

    def post(self, key: str, value: Any, author: str, day: int) -> None:
        self.entries[key] = value
        self.history.append({"day": day, "key": key, "author": author})

    def read(self, key: str, default: Any = None) -> Any:
        return self.entries.get(key, default)


def _summarise(content: dict) -> str:
    parts = []
    for k, v in content.items():
        if isinstance(v, float):
            v = round(v, 2)
        elif isinstance(v, (list, tuple)) and len(v) > 6:
            v = f"[{len(v)} items]"
        elif isinstance(v, dict) and len(v) > 6:
            v = f"{{{len(v)} entries}}"
        parts.append(f"{k}={v}")
    return ", ".join(parts)
