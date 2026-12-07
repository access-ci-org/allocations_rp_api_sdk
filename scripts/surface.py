"""The naming table: every spec operation, mapped once to a namespace and a method.

Roles
    list     collection: generates ``list`` and ``iter``
    queue    work queue: ``list``, ``iter`` and ``drain``; ``key`` names the fields
             that identify one entity (a versioned notification includes its version)
    page     collection exposed as a single method returning one ``Page``
    call     one request, one method
    ack      notification acknowledgement; ``key`` names the field holding the
             id on the notification record
    manual   hand-written method: generates nothing, but the operation is still
             in the spec table and the reference
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Tuple


@dataclass(frozen=True)
class Entry:
    ns: Tuple[str, ...]
    primary: str
    role: str = "call"
    key: Tuple[str, ...] = ()

    @property
    def methods(self) -> Tuple[str, ...]:
        """The method names this entry generates in its namespace."""
        if self.role == "manual":
            return ()
        if self.role == "queue":
            return ("list", "iter", "drain")
        if self.role == "list":
            return ("list", "iter")
        return (self.primary,)


def _ns(path: str) -> Tuple[str, ...]:
    return tuple(path.split(".")) if path else ()


def L(ns: str) -> Entry:
    return Entry(_ns(ns), "list", "list")


def Q(ns: str, *key: str) -> Entry:
    return Entry(_ns(ns), "list", "queue", key)


def C(ns: str, name: str) -> Entry:
    return Entry(_ns(ns), name, "call")


def P(ns: str, name: str) -> Entry:
    return Entry(_ns(ns), name, "page")


def M(name: str) -> Entry:
    return Entry((), name, "manual")


def A(ns: str, id_field: str) -> Entry:
    return Entry(_ns(ns), "acknowledge", "ack", (id_field,))


SURFACE = {
    "get_me": M("me"),
    "list_users": L("users"),
    "get_user": C("users", "get"),
    "update_user": C("users", "update"),
    "get_user_write_actions": C("users", "write_actions"),
    "list_user_maps": L("users.maps"),
    "get_user_map": C("users.maps", "get"),
    "create_user_map": C("users.maps", "create"),
    "update_user_map": C("users.maps", "update"),
    "delete_user_map": C("users.maps", "delete"),
    "get_user_map_write_actions": C("users.maps", "write_actions"),
    "list_projects": L("projects"),
    "get_project": C("projects", "get"),
    "list_project_actions": L("projects.actions"),
    "list_project_allocations": L("projects.allocations"),
    "list_project_publications": L("projects.publications"),
    "get_project_map": C("projects.map", "get"),
    "create_project_map": C("projects.map", "create"),
    "update_project_map": C("projects.map", "update"),
    "delete_project_map": C("projects.map", "delete"),
    "get_project_map_write_actions": C("projects.map", "write_actions"),
    "list_project_accounts": L("project_accounts"),
    "get_project_account": C("project_accounts", "get"),
    "update_project_account": C("project_accounts", "update"),
    "get_project_account_write_actions": C("project_accounts", "write_actions"),
    "get_project_account_decline_preview": C("project_accounts", "decline_preview"),
    "list_project_account_users": L("project_account_users"),
    "get_project_account_user": C("project_account_users", "get"),
    "update_project_account_user": C("project_account_users", "update"),
    "get_project_account_user_write_actions": C("project_account_users", "write_actions"),
    "list_project_users": L("project_users"),
    "list_resource_user_summaries": L("resource_user_summary"),
    "list_allocations": L("allocations"),
    "get_allocation": C("allocations", "get"),
    "list_actions": L("actions"),
    "get_action": C("actions", "get"),
    "list_publications": L("publications"),
    "get_publication": C("publications", "get"),
    "list_resources": L("resources"),
    "get_resource": C("resources", "get"),
    "get_action_resource": C("action_resources", "get"),
    "update_action_resource": C("action_resources", "update"),
    "get_action_resource_write_actions": C("action_resources", "write_actions"),
    "list_resource_user_accounts": L("resource_user_accounts"),
    "get_resource_user_account": C("resource_user_accounts", "get"),
    "create_resource_user_account": C("resource_user_accounts", "create"),
    "update_resource_user_account": C("resource_user_accounts", "update"),
    "delete_resource_user_account": C("resource_user_accounts", "delete"),
    "get_resource_user_account_write_actions": C("resource_user_accounts", "write_actions"),
    "list_resource_user_states": L("resource_user_states"),
    "get_resource_user_state": C("resource_user_states", "get"),
    "set_resource_user_state": C("resource_user_states", "set"),
    "delete_resource_user_state": C("resource_user_states", "delete"),
    "sync_resource_user_states": C("resource_user_states", "sync"),
    "get_resource_user_state_write_actions": C("resource_user_states", "write_actions"),
    "list_todo_tasks": P("tasks", "todo"),
    "list_unmapped_user_tasks": Q("tasks.unmapped_users", "person_id"),
    "list_unmapped_project_tasks": Q("tasks.unmapped_projects", "project_id"),
    "list_new_allocation_tasks": Q("tasks.new_allocations", "allocation_id"),
    "list_new_action_tasks": Q("tasks.new_actions", "action_id"),
    "list_deactivate_project_account_tasks": Q("tasks.deactivate_project_accounts", "project_account_id"),
    "list_reactivate_project_account_tasks": Q("tasks.reactivate_project_accounts", "project_account_id"),
    "list_add_project_account_user_tasks": Q("tasks.add_project_account_users", "project_account_user_id"),
    "list_remove_project_account_user_tasks": Q("tasks.remove_project_account_users", "project_account_user_id"),
    "list_exception_tasks": Q("tasks.exceptions", "rp_state_exception_id"),
    "list_notification_summary": P("notifications", "summary"),
    "list_modified_user_notifications": Q("notifications.modified_users", "person_id", "notification_version"),
    "acknowledge_modified_user_notification": A("notifications.modified_users", "person_id"),
    "list_modified_project_notifications": Q("notifications.modified_projects", "project_id", "notification_version"),
    "acknowledge_modified_project_notification": A("notifications.modified_projects", "project_id"),
    "list_merged_user_notifications": Q("notifications.merged_users", "merged_user_id"),
    "acknowledge_merged_user_notification": A("notifications.merged_users", "merged_user_id"),
    "list_suspended_user_notifications": Q("notifications.suspended_users", "suspension_id", "notification_version"),
    "acknowledge_suspended_user_notification": A("notifications.suspended_users", "suspension_id"),
    "list_academic_degree_types": L("lookups.academic_degree_types"),
    "list_academic_status_codes": L("lookups.academic_status_codes"),
    "list_action_types": L("lookups.action_types"),
    "list_countries": L("lookups.countries"),
    "list_fields_of_science": L("lookups.fields_of_science"),
    "list_grant_types": L("lookups.grant_types"),
    "list_ineligible_domains": L("lookups.ineligible_domains"),
    "list_merged_organizations": L("lookups.merged_organizations"),
    "list_organizations": L("lookups.organizations"),
    "list_organization_types": L("lookups.organization_types"),
    "list_request_types": L("lookups.request_types"),
    "list_resource_user_state_types": L("lookups.resource_user_state_types"),
    "list_rp_account_state_types": L("lookups.rp_account_state_types"),
    "list_rp_action_state_types": L("lookups.rp_action_state_types"),
    "list_rp_user_state_types": L("lookups.rp_user_state_types"),
    "list_states": L("lookups.states"),
    "list_user_role_types": L("lookups.user_role_types"),
    "list_sandbox_scenarios": L("sandbox.scenarios"),
    "get_sandbox_scenario": C("sandbox.scenarios", "get"),
    "list_sandbox_personas": L("sandbox.personas"),
    "save_sandbox_persona": C("sandbox.personas", "save"),
    "delete_sandbox_persona": C("sandbox.personas", "delete"),
    "list_sandbox_events": L("sandbox.events"),
    "list_sandbox_runs": L("sandbox.runs"),
    "create_sandbox_run": C("sandbox.runs", "create"),
    "get_sandbox_run": C("sandbox.runs", "get"),
    "advance_sandbox_run": C("sandbox.runs", "advance"),
    "add_sandbox_run_event": C("sandbox.runs", "add_event"),
    "delete_sandbox_run": C("sandbox.runs", "delete"),
    "delete_sandbox_runs": C("sandbox.runs", "delete_all"),
}
