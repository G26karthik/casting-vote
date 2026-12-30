from dataclasses import dataclass
from enum import Enum
import itertools


class Status(Enum):
    OPEN = "open"
    IN_PROGRESS = "in_progress"
    CLOSED = "closed"


PRIORITIES = {"high": 0, "normal": 1, "low": 2}


@dataclass
class Ticket:
    id: int
    title: str
    priority: str
    status: Status = Status.OPEN
    agent: str | None = None


class Helpdesk:
    def __init__(self):
        self.tickets = {}
        self._ids = itertools.count(1)

    def submit(self, title, priority="normal"):
        if priority not in PRIORITIES:
            raise ValueError(f"unknown priority: {priority}")
        ticket = Ticket(next(self._ids), title, priority)
        self.tickets[ticket.id] = ticket
        return ticket.id

    def queue(self):
        waiting = [t for t in self.tickets.values() if t.status is Status.OPEN]
        waiting.sort(key=lambda t: (PRIORITIES[t.priority], t.id))
        return [t.id for t in waiting]

    def take_next(self, agent):
        waiting = self.queue()
        if not waiting:
            return None
        ticket = self.tickets[waiting[0]]
        ticket.status = Status.IN_PROGRESS
        ticket.agent = agent
        return ticket.id

    def close(self, ticket_id):
        ticket = self.tickets[ticket_id]
        if ticket.status is Status.CLOSED:
            raise ValueError("already closed")
        ticket.status = Status.CLOSED

    def reopen(self, ticket_id):
        ticket = self.tickets[ticket_id]
        if ticket.status is not Status.CLOSED:
            raise ValueError("only closed tickets can be reopened")
        ticket.status = Status.OPEN
        ticket.agent = None
