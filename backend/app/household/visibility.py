"""Which household records a role sees and may change (blueprint §10.7;
ADR 0023). Models only, so the service layer can use it without cycles.

A role with `household.all_records` (the owner) sees and changes every
record. Any other role sees shared records (`visibility = household`) and its
own, and changes only its own.
"""

import uuid

from sqlalchemy import false, or_, true

from app.db.membership import Access
from app.db.models.household import Budget, CalendarEvent, Expense, MemoryRecord, ShoppingList, ShoppingListItem, Task

# Who "owns" a record of each kind: the account that created it.
OWNER_FIELD = {Task: "created_by", CalendarEvent: "owner_user_id", ShoppingList: "owner_user_id",
               ShoppingListItem: "added_by", Expense: "owner_user_id", MemoryRecord: "owner_user_id",
               Budget: "owner_user_id"}


def owns(access: Access, item) -> bool:
    return access.sees_all or getattr(item, OWNER_FIELD[type(item)]) == access.user_id


def visible_tasks(access: Access):
    if access.sees_all:
        return true()
    if access.can("tasks.read"):
        shared = [Task.visibility == "household", Task.created_by == access.user_id]
        if access.member_id is not None:
            shared.append(Task.assignee_member_id == access.member_id)
        return or_(*shared)
    if access.can("tasks.assigned") and access.member_id is not None:
        return (Task.kind == "chore") & (Task.assignee_member_id == access.member_id)
    return false()


def visible_lists(access: Access):
    if access.sees_all:
        return true()
    return or_(ShoppingList.visibility == "household", ShoppingList.owner_user_id == access.user_id)


def visible_events(access: Access):
    if access.sees_all:
        return true()
    return or_(CalendarEvent.visibility == "household", CalendarEvent.owner_user_id == access.user_id)


def document_members(access: Access) -> uuid.UUID | None | bool:
    """Whose documents the caller may read: True for everyone's, a member id
    for that member's only, or False for none."""
    if access.can("documents.read_all"):
        return True
    if access.can("documents.read_own") and access.member_id is not None:
        return access.member_id
    return False
