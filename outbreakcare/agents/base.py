"""Base agent and the Contract Net Protocol (manager side)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Callable

import mesa

from ..messaging import ACLMessage, Performative, new_conversation_id
from ..ontology import Protocol

if TYPE_CHECKING:
    from ..model import OutbreakModel


class Agent(mesa.Agent):
    """An autonomous agent: perceives (messages, blackboard), decides, acts.

    Built on `mesa.Agent`: Mesa registers the agent with the model, gives it a
    unique_id and a seeded random generator (`self.random`). On top of Mesa we
    add a name, FIPA ACL messaging and message handlers. Agents react to
    messages (reactive behaviour) and act on their own each day in `step`
    (proactive behaviour).
    """

    agent_type = "agent"

    def __init__(self, name: str, model: "OutbreakModel"):
        super().__init__(model)
        self.name = name

    # -- communication -----------------------------------------------------
    def send(self, performative: Performative, receiver: str, content: dict | None = None,
             protocol: str = Protocol.REQUEST, conversation_id: str = "") -> ACLMessage:
        msg = ACLMessage(
            performative=performative,
            sender=self.name,
            receiver=receiver,
            content=content or {},
            protocol=protocol,
            conversation_id=conversation_id or new_conversation_id(self.name.split("-")[0]),
        )
        self.model.bus.send(msg)
        return msg

    def reply(self, msg: ACLMessage, performative: Performative, content: dict | None = None) -> None:
        self.model.bus.send(msg.reply(performative, content))

    def receive(self, msg: ACLMessage) -> None:
        handler = getattr(self, f"on_{msg.performative.value.lower()}", None)
        if handler is not None:
            handler(msg)

    # -- proactive behaviour -----------------------------------------------
    def step(self) -> None:
        pass

    @property
    def day(self) -> int:
        return self.model.day


class ContractNetManager:
    """Manager role of the FIPA Contract Net Protocol.

    1. The manager sends a CFP (call for proposals) to all contractors.
    2. Contractors reply PROPOSE (with a bid) or REFUSE.
    3. When all replies are in, the manager ACCEPTs the best bid and
       REJECTs the others.
    4. The winner performs the task and INFORMs the manager (or FAILURE).
    """

    def __init__(self, owner: Agent):
        self.owner = owner
        self.open: dict[str, dict] = {}

    def call_for_proposals(self, contractors: list[str], task: dict,
                           on_awarded: Callable[[str, dict], None],
                           on_failed: Callable[[dict], None]) -> str:
        cid = new_conversation_id("cnp")
        self.open[cid] = {
            "task": task,
            "expected": len(contractors),
            "proposals": [],
            "refusals": 0,
            "on_awarded": on_awarded,
            "on_failed": on_failed,
        }
        self.owner.model.stats["cnp_started"] += 1
        for c in contractors:
            self.owner.send(Performative.CFP, c, dict(task), Protocol.CONTRACT_NET, cid)
        if not contractors:
            self._close(cid)
        return cid

    def handle(self, msg: ACLMessage) -> bool:
        """Returns True if the message belonged to an open Contract Net."""
        conv = self.open.get(msg.conversation_id)
        if conv is None:
            return False
        if msg.performative == Performative.PROPOSE:
            conv["proposals"].append((msg.content.get("score", 0.0), msg.sender, msg))
        elif msg.performative == Performative.REFUSE:
            conv["refusals"] += 1
        elif msg.performative == Performative.INFORM:      # task done by winner
            conv["on_awarded"](msg.sender, msg.content)
            del self.open[msg.conversation_id]
            return True
        elif msg.performative == Performative.FAILURE:     # winner could not do it
            conv["on_failed"](conv["task"])
            del self.open[msg.conversation_id]
            return True

        if len(conv["proposals"]) + conv["refusals"] >= conv["expected"] and not conv.get("decided"):
            self._close(msg.conversation_id)
        return True

    def _close(self, cid: str) -> None:
        conv = self.open[cid]
        conv["decided"] = True
        if not conv["proposals"]:
            self.owner.model.stats["cnp_failed"] += 1
            conv["on_failed"](conv["task"])
            del self.open[cid]
            return
        conv["proposals"].sort(key=lambda p: p[0], reverse=True)
        best_score, winner, best_msg = conv["proposals"][0]
        self.owner.model.record_cnp(self.owner.name, conv["task"], conv["proposals"], conv["refusals"])
        self.owner.reply(best_msg, Performative.ACCEPT_PROPOSAL, dict(conv["task"]))
        for _, loser, msg in conv["proposals"][1:]:
            self.owner.reply(msg, Performative.REJECT_PROPOSAL, {"reason": "better bid accepted"})
