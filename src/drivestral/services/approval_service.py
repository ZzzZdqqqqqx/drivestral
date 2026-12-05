"""Approval Manager: pending -> approved/rejected. Sandbox only: nothing is dispatched."""

from __future__ import annotations

from drivestral.services import store
from drivestral.tools import clickhouse as chx
from drivestral.tools import tracing


class ApprovalError(ValueError):
    pass


def decide(action_id: str, approve: bool, operator: str = "operator") -> dict:
    client = chx.new_client()
    try:
        action = store.get_action(client, action_id)
        if action is None:
            raise ApprovalError(f"unknown action {action_id}")
        if action["status"] != "pending_approval":
            raise ApprovalError(f"action {action_id} is already {action['status']}")
        action.update(status="approved" if approve else "rejected", decided_by=operator,
                      updated_at=store.now())
        store.insert_actions(client, [action])
        # Human feedback lands on the mission's trace as a score.
        tracing.score(action["trace_id"], "operator_approval", 1.0 if approve else 0.0,
                      comment=f"{action['zone_name']}: {action['vehicles']} vehicles "
                              f"{'approved' if approve else 'rejected'} by {operator} (sandbox)")
        tracing.flush()
        action["sandbox_execution"] = (
            f"SANDBOX: would dispatch {action['vehicles']} vehicles to {action['zone_name']} "
            f"by {action['window_start']}" if approve else "No action dispatched.")
        return action
    finally:
        client.close()
