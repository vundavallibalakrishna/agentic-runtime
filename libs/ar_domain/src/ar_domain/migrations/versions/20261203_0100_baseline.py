"""The whole schema in one revision.

Revision ID: 0100
Revises:
Create Date: 2026-12-03

The platform had 77 revisions before its first install. None of them was ever
deployed, so they were folded into this one. The tables come from the models; the
functions, row-level security, triggers and grants were read from a database built
by the old chain, and ``scripts/compare_schemas.py`` showed the two are the same.
The old chain also left twelve tables in a schema ``records_pack`` that no code read;
they are not created here. A database made by an older revision cannot be upgraded
to this one: recreate it.
"""

from typing import TYPE_CHECKING

import pgvector.sqlalchemy
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from ar_domain.db.role_admin import apply_database_roles

if TYPE_CHECKING:
    from collections.abc import Sequence

revision: str = "0100"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_CHUNKING_DEFAULT = """'{"target_tokens":512,"overlap_pct":12,"contextual":false}'::jsonb"""
_EXTENSIONS = ("pgcrypto", "citext", "pg_trgm", "vector", "btree_gin")

# table, then what ar_app, ar_platform and ar_readonly may do on it.
_GRANTS: tuple[tuple[str, str, str, str], ...] = (
    (
        "a2a_push_configs",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    ("a2a_tasks", "SELECT, INSERT, UPDATE, DELETE", "SELECT, INSERT, UPDATE, DELETE", "SELECT"),
    (
        "agent_api_grants",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    (
        "agent_api_idempotency",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    (
        "agent_api_keys",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    (
        "agent_version_bindings",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    (
        "agent_versions",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    ("agents", "SELECT, INSERT, UPDATE, DELETE", "SELECT, INSERT, UPDATE, DELETE", "SELECT"),
    ("api_keys", "SELECT, INSERT, UPDATE, DELETE", "SELECT, INSERT, UPDATE, DELETE", "SELECT"),
    (
        "approval_decisions",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    ("approvals", "SELECT, INSERT, UPDATE, DELETE", "SELECT, INSERT, UPDATE, DELETE", "SELECT"),
    ("audit_events", "SELECT, INSERT", "SELECT, INSERT, UPDATE, DELETE", "SELECT"),
    (
        "channel_identities",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    (
        "channel_integrations",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    ("channel_posts", "SELECT, INSERT, UPDATE, DELETE", "SELECT, INSERT, UPDATE, DELETE", "SELECT"),
    (
        "channel_threads",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    (
        "chunk_embeddings",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    (
        "connector_installs",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    (
        "conversation_shares",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    (
        "conversation_summaries",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    ("conversations", "SELECT, INSERT, UPDATE, DELETE", "SELECT, INSERT, UPDATE, DELETE", "SELECT"),
    (
        "credential_grants",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    (
        "credential_providers",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    (
        "data_connections",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    (
        "document_checks",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    (
        "document_chunks",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    (
        "document_comparisons",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    (
        "document_extractions",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    (
        "document_revisions",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    (
        "document_rewrites",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    ("documents", "SELECT, INSERT, UPDATE, DELETE", "SELECT, INSERT, UPDATE, DELETE", "SELECT"),
    (
        "encrypted_secrets",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    ("eval_cases", "SELECT, INSERT, UPDATE, DELETE", "SELECT, INSERT, UPDATE, DELETE", "SELECT"),
    ("eval_results", "SELECT, INSERT, UPDATE, DELETE", "SELECT, INSERT, UPDATE, DELETE", "SELECT"),
    ("eval_runs", "SELECT, INSERT, UPDATE, DELETE", "SELECT, INSERT, UPDATE, DELETE", "SELECT"),
    ("eval_suites", "SELECT, INSERT, UPDATE, DELETE", "SELECT, INSERT, UPDATE, DELETE", "SELECT"),
    (
        "extension_row_versions",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    (
        "extension_rows",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    (
        "file_blob_payloads",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    ("files", "SELECT, INSERT, UPDATE, DELETE", "SELECT, INSERT, UPDATE, DELETE", "SELECT"),
    ("group_members", "SELECT, INSERT, UPDATE, DELETE", "SELECT, INSERT, UPDATE, DELETE", "SELECT"),
    ("groups", "SELECT, INSERT, UPDATE, DELETE", "SELECT, INSERT, UPDATE, DELETE", "SELECT"),
    ("guest_grants", "SELECT, INSERT, UPDATE, DELETE", "SELECT, INSERT, UPDATE, DELETE", "SELECT"),
    (
        "guest_login_challenges",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    (
        "guest_principals",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    (
        "human_questions",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    (
        "idempotency_keys",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    (
        "identity_providers",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    (
        "ingestion_jobs",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    (
        "installed_pack_resources",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    (
        "installed_packs",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    ("invitations", "SELECT, INSERT, UPDATE, DELETE", "SELECT, INSERT, UPDATE, DELETE", "SELECT"),
    ("job_progress", "SELECT, INSERT, UPDATE, DELETE", "SELECT, INSERT, UPDATE, DELETE", "SELECT"),
    ("judgements", "SELECT, INSERT, UPDATE, DELETE", "SELECT, INSERT, UPDATE, DELETE", "SELECT"),
    (
        "knowledge_collections",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    (
        "knowledge_sources",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    ("memory_facts", "SELECT, INSERT, UPDATE, DELETE", "SELECT, INSERT, UPDATE, DELETE", "SELECT"),
    (
        "message_feedback",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    ("messages", "SELECT, INSERT, UPDATE, DELETE", "SELECT, INSERT, UPDATE, DELETE", "SELECT"),
    ("model_aliases", "SELECT, INSERT, UPDATE, DELETE", "SELECT, INSERT, UPDATE, DELETE", "SELECT"),
    (
        "model_providers",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    ("models", "SELECT, INSERT, UPDATE, DELETE", "SELECT, INSERT, UPDATE, DELETE", "SELECT"),
    ("named_secrets", "SELECT, INSERT, UPDATE, DELETE", "SELECT, INSERT, UPDATE, DELETE", "SELECT"),
    ("notifications", "SELECT, INSERT, UPDATE, DELETE", "SELECT, INSERT, UPDATE, DELETE", "SELECT"),
    ("oauth_states", "SELECT, INSERT, UPDATE, DELETE", "SELECT, INSERT, UPDATE, DELETE", "SELECT"),
    (
        "outbound_webhooks",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    ("outbox_events", "SELECT, INSERT, UPDATE, DELETE", "SELECT, INSERT, UPDATE, DELETE", "SELECT"),
    (
        "pack_registrations",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    (
        "password_resets",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    ("plans", "SELECT, INSERT, UPDATE, DELETE", "SELECT, INSERT, UPDATE, DELETE", "SELECT"),
    ("policies", "SELECT, INSERT, UPDATE, DELETE", "SELECT, INSERT, UPDATE, DELETE", "SELECT"),
    (
        "policy_versions",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    (
        "push_subscriptions",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    ("quotas", "SELECT, INSERT, UPDATE, DELETE", "SELECT, INSERT, UPDATE, DELETE", "SELECT"),
    (
        "resource_settings",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    ("review_items", "SELECT, INSERT, UPDATE, DELETE", "SELECT, INSERT, UPDATE, DELETE", "SELECT"),
    ("review_queues", "SELECT, INSERT, UPDATE, DELETE", "SELECT, INSERT, UPDATE, DELETE", "SELECT"),
    (
        "role_assignments",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    ("roles", "SELECT, INSERT, UPDATE, DELETE", "SELECT, INSERT, UPDATE, DELETE", "SELECT"),
    (
        "routine_events",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    ("routines", "SELECT, INSERT, UPDATE, DELETE", "SELECT, INSERT, UPDATE, DELETE", "SELECT"),
    ("rule_sets", "SELECT, INSERT, UPDATE, DELETE", "SELECT, INSERT, UPDATE, DELETE", "SELECT"),
    ("run_events", "SELECT, INSERT, UPDATE, DELETE", "SELECT, INSERT, UPDATE, DELETE", "SELECT"),
    ("run_steps", "SELECT, INSERT, UPDATE, DELETE", "SELECT, INSERT, UPDATE, DELETE", "SELECT"),
    ("runs", "SELECT, INSERT, UPDATE, DELETE", "SELECT, INSERT, UPDATE, DELETE", "SELECT"),
    (
        "sandbox_templates",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    ("sandboxes", "SELECT, INSERT, UPDATE, DELETE", "SELECT, INSERT, UPDATE, DELETE", "SELECT"),
    ("saved_queries", "SELECT, INSERT, UPDATE, DELETE", "SELECT, INSERT, UPDATE, DELETE", "SELECT"),
    ("scim_tokens", "SELECT, INSERT, UPDATE, DELETE", "SELECT, INSERT, UPDATE, DELETE", "SELECT"),
    ("secret_refs", "SELECT, INSERT, UPDATE, DELETE", "SELECT, INSERT, UPDATE, DELETE", "SELECT"),
    (
        "service_accounts",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    (
        "service_connections",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    ("signoffs", "SELECT, INSERT, UPDATE, DELETE", "SELECT, INSERT, UPDATE, DELETE", "SELECT"),
    (
        "skill_versions",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    ("skills", "SELECT, INSERT, UPDATE, DELETE", "SELECT, INSERT, UPDATE, DELETE", "SELECT"),
    (
        "sod_constraints",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    (
        "standing_approvals",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    (
        "support_access_grants",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    ("team_members", "SELECT, INSERT, UPDATE, DELETE", "SELECT, INSERT, UPDATE, DELETE", "SELECT"),
    ("teams", "SELECT, INSERT, UPDATE, DELETE", "SELECT, INSERT, UPDATE, DELETE", "SELECT"),
    (
        "tenant_domains",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    (
        "tenant_pack_flags",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    ("tenants", "SELECT, INSERT, UPDATE, DELETE", "SELECT, INSERT, UPDATE, DELETE", "SELECT"),
    ("tool_calls", "SELECT, INSERT, UPDATE, DELETE", "SELECT, INSERT, UPDATE, DELETE", "SELECT"),
    (
        "tool_search_vectors",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    (
        "tool_server_versions",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    ("tool_servers", "SELECT, INSERT, UPDATE, DELETE", "SELECT, INSERT, UPDATE, DELETE", "SELECT"),
    ("tool_versions", "SELECT, INSERT, UPDATE, DELETE", "SELECT, INSERT, UPDATE, DELETE", "SELECT"),
    ("tools", "SELECT, INSERT, UPDATE, DELETE", "SELECT, INSERT, UPDATE, DELETE", "SELECT"),
    ("usage_daily", "SELECT, INSERT, UPDATE, DELETE", "SELECT, INSERT, UPDATE, DELETE", "SELECT"),
    ("usage_events", "SELECT, INSERT, UPDATE, DELETE", "SELECT, INSERT, UPDATE, DELETE", "SELECT"),
    ("users", "SELECT, INSERT, UPDATE, DELETE", "SELECT, INSERT, UPDATE, DELETE", "SELECT"),
    (
        "webhook_deliveries",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
    (
        "workspace_files",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT, INSERT, UPDATE, DELETE",
        "SELECT",
    ),
)

# Foreign keys between tables that point at each other: (table, constraint).
_CROSS_KEYS: tuple[tuple[str, str], ...] = (
    ("agents", "fk_agents_avatar"),
    ("agents", "fk_agents_draft"),
    ("agents", "fk_agents_published"),
    ("conversations", "fk_conv_active_run"),
    ("identity_providers", "fk_idp_secret"),
    ("outbound_webhooks", "fk_webhook_secret"),
    ("policies", "fk_policies_active"),
    ("runs", "fk_runs_input_msg"),
    ("skills", "fk_skills_published"),
    ("tool_calls", "fk_tool_calls_approval"),
    ("tool_calls", "fk_tool_calls_result"),
    ("tool_servers", "fk_ts_current"),
)


def upgrade() -> None:
    # The image superuser installs the extensions during init. vector is not trusted,
    # so ar_owner cannot create it. IF NOT EXISTS is a no-op once they exist, and a
    # superuser session (the CI database) still installs them here.
    for name in _EXTENSIONS:
        op.execute(f"CREATE EXTENSION IF NOT EXISTS {name}")
    op.execute(
        """CREATE OR REPLACE FUNCTION public.app_tenant_id()
 RETURNS uuid
 LANGUAGE sql
 STABLE
AS $function$
          SELECT nullif(current_setting('app.tenant_id', true), '')::uuid
        $function$"""
    )
    op.execute(
        """CREATE OR REPLACE FUNCTION public.app_user_id()
 RETURNS uuid
 LANGUAGE sql
 STABLE
AS $function$
          SELECT nullif(current_setting('app.user_id', true), '')::uuid
        $function$"""
    )
    op.execute(
        """CREATE OR REPLACE FUNCTION public.forbid_update_delete()
 RETURNS trigger
 LANGUAGE plpgsql
AS $function$
        BEGIN
          RAISE EXCEPTION '% is append-only', TG_TABLE_NAME;
        END $function$"""
    )
    op.execute(
        """CREATE OR REPLACE FUNCTION public.set_updated_at()
 RETURNS trigger
 LANGUAGE plpgsql
AS $function$
        BEGIN
          NEW.updated_at := now();
          RETURN NEW;
        END $function$"""
    )
    apply_database_roles(op.get_bind())
    op.execute("GRANT USAGE ON SCHEMA public TO ar_app, ar_platform, ar_readonly")
    op.execute(
        "ALTER DEFAULT PRIVILEGES IN SCHEMA public "
        "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO ar_app, ar_platform"
    )
    op.execute("ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO ar_readonly")
    _tables()
    # Foreign keys between tables that point at each other. The models do not declare
    # them, so they are added once both tables exist.
    op.execute(
        "ALTER TABLE agents ADD CONSTRAINT fk_agents_avatar FOREIGN KEY (avatar_file_id) REFERENCES files(id) ON DELETE SET NULL"
    )
    op.execute(
        "ALTER TABLE agents ADD CONSTRAINT fk_agents_draft FOREIGN KEY (draft_version_id) REFERENCES agent_versions(id) DEFERRABLE INITIALLY DEFERRED"
    )
    op.execute(
        "ALTER TABLE agents ADD CONSTRAINT fk_agents_published FOREIGN KEY (published_version_id) REFERENCES agent_versions(id) DEFERRABLE INITIALLY DEFERRED"
    )
    op.execute(
        "ALTER TABLE conversations ADD CONSTRAINT fk_conv_active_run FOREIGN KEY (active_run_id) REFERENCES runs(id) ON DELETE SET NULL"
    )
    op.execute(
        "ALTER TABLE identity_providers ADD CONSTRAINT fk_idp_secret FOREIGN KEY (secret_ref_id) REFERENCES secret_refs(id) ON DELETE SET NULL"
    )
    op.execute(
        "ALTER TABLE outbound_webhooks ADD CONSTRAINT fk_webhook_secret FOREIGN KEY (secret_ref_id) REFERENCES secret_refs(id) ON DELETE RESTRICT"
    )
    op.execute(
        "ALTER TABLE policies ADD CONSTRAINT fk_policies_active FOREIGN KEY (active_version_id) REFERENCES policy_versions(id) DEFERRABLE INITIALLY DEFERRED"
    )
    op.execute(
        "ALTER TABLE runs ADD CONSTRAINT fk_runs_input_msg FOREIGN KEY (input_message_id) REFERENCES messages(id) ON DELETE SET NULL"
    )
    op.execute(
        "ALTER TABLE skills ADD CONSTRAINT fk_skills_published FOREIGN KEY (published_version_id) REFERENCES skill_versions(id) DEFERRABLE INITIALLY DEFERRED"
    )
    op.execute(
        "ALTER TABLE tool_calls ADD CONSTRAINT fk_tool_calls_approval FOREIGN KEY (approval_id) REFERENCES approvals(id) ON DELETE SET NULL"
    )
    op.execute(
        "ALTER TABLE tool_calls ADD CONSTRAINT fk_tool_calls_result FOREIGN KEY (result_file_id) REFERENCES files(id) ON DELETE SET NULL"
    )
    op.execute(
        "ALTER TABLE tool_servers ADD CONSTRAINT fk_ts_current FOREIGN KEY (current_version_id) REFERENCES tool_server_versions(id) DEFERRABLE INITIALLY DEFERRED"
    )

    # Functions that guard rows.
    op.execute(
        """CREATE OR REPLACE FUNCTION public.forbid_approved_tool_version_change()
 RETURNS trigger
 LANGUAGE plpgsql
AS $function$
        DECLARE
          parent_status text;
        BEGIN
          SELECT review_status INTO parent_status
          FROM tool_server_versions WHERE id = OLD.tool_server_version_id;
          IF parent_status = 'approved' THEN
            IF TG_OP = 'DELETE' THEN
              RAISE EXCEPTION 'approved tool version is immutable';
            END IF;
            IF (to_jsonb(NEW) - 'embedding') IS DISTINCT FROM (to_jsonb(OLD) - 'embedding') THEN
              RAISE EXCEPTION 'approved tool version is immutable';
            END IF;
          END IF;
          IF TG_OP = 'DELETE' THEN
            RETURN OLD;
          END IF;
          RETURN NEW;
        END;
        $function$"""
    )
    op.execute(
        """CREATE OR REPLACE FUNCTION public.forbid_published_agent_version_update()
 RETURNS trigger
 LANGUAGE plpgsql
AS $function$
        BEGIN
          IF OLD.state = 'published' AND NEW.state IS DISTINCT FROM 'superseded' THEN
            RAISE EXCEPTION 'published agent versions are immutable';
          END IF;
          IF OLD.state = 'published' AND NEW.state = 'superseded' THEN
            RETURN NEW;
          END IF;
          RETURN NEW;
        END;
        $function$"""
    )
    op.execute(
        """CREATE OR REPLACE FUNCTION public.purge_audit_events(p_tenant uuid, p_before timestamp with time zone)
 RETURNS bigint
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'public'
AS $function$
        DECLARE
          removed bigint;
        BEGIN
          IF p_before > now() - interval '1 year' THEN
            RAISE EXCEPTION 'audit retention window is too recent';
          END IF;
          PERFORM set_config('session_replication_role', 'replica', true);
          DELETE FROM audit_events WHERE tenant_id = p_tenant AND occurred_at < p_before;
          GET DIAGNOSTICS removed = ROW_COUNT;
          RETURN removed;
        END $function$"""
    )
    op.execute(
        """CREATE OR REPLACE FUNCTION public.skill_versions_immutable()
 RETURNS trigger
 LANGUAGE plpgsql
AS $function$
BEGIN
  IF OLD.version >= 1 THEN
    RAISE EXCEPTION 'skill version % is immutable', OLD.version;
  END IF;
  IF TG_OP = 'DELETE' THEN
    RETURN OLD;
  END IF;
  RETURN NEW;
END;
$function$"""
    )

    # Row-level security.
    op.execute("ALTER TABLE a2a_push_configs ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE a2a_push_configs FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE a2a_tasks ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE a2a_tasks FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE agent_api_grants ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE agent_api_grants FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE agent_api_idempotency ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE agent_api_idempotency FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE agent_api_keys ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE agent_api_keys FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE agent_version_bindings ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE agent_version_bindings FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE agent_versions ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE agent_versions FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE agents ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE agents FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE api_keys ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE api_keys FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE approval_decisions ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE approval_decisions FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE approvals ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE approvals FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE audit_events ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE audit_events FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE channel_identities ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE channel_identities FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE channel_integrations ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE channel_integrations FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE channel_posts ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE channel_posts FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE channel_threads ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE channel_threads FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE chunk_embeddings ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE chunk_embeddings FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE connector_installs ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE connector_installs FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE conversation_shares ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE conversation_shares FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE conversation_summaries ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE conversation_summaries FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE conversations ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE conversations FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE credential_grants ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE credential_grants FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE credential_providers ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE credential_providers FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE data_connections ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE data_connections FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE document_checks ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE document_checks FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE document_chunks ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE document_chunks FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE document_comparisons ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE document_comparisons FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE document_extractions ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE document_extractions FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE document_revisions ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE document_revisions FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE document_rewrites ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE document_rewrites FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE documents ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE documents FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE encrypted_secrets ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE encrypted_secrets FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE eval_cases ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE eval_cases FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE eval_results ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE eval_results FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE eval_runs ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE eval_runs FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE eval_suites ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE eval_suites FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE extension_row_versions ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE extension_row_versions FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE extension_rows ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE extension_rows FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE file_blob_payloads ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE file_blob_payloads FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE files ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE files FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE group_members ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE group_members FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE groups ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE groups FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE guest_grants ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE guest_grants FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE guest_login_challenges ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE guest_login_challenges FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE guest_principals ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE guest_principals FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE human_questions ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE human_questions FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE idempotency_keys ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE idempotency_keys FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE identity_providers ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE identity_providers FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE ingestion_jobs ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE ingestion_jobs FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE installed_pack_resources ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE installed_pack_resources FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE installed_packs ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE installed_packs FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE invitations ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE invitations FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE job_progress ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE job_progress FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE judgements ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE judgements FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE knowledge_collections ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE knowledge_collections FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE knowledge_sources ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE knowledge_sources FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE memory_facts ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE memory_facts FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE message_feedback ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE message_feedback FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE messages ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE messages FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE model_aliases ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE model_aliases FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE model_providers ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE model_providers FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE models ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE models FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE named_secrets ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE named_secrets FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE notifications ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE notifications FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE oauth_states ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE oauth_states FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE outbound_webhooks ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE outbound_webhooks FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE outbox_events ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE outbox_events FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE pack_registrations ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE pack_registrations FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE password_resets ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE password_resets FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE plans ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE plans FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE policies ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE policies FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE policy_versions ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE policy_versions FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE push_subscriptions ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE push_subscriptions FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE quotas ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE quotas FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE resource_settings ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE resource_settings FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE review_items ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE review_items FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE review_queues ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE review_queues FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE role_assignments ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE role_assignments FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE roles ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE roles FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE routine_events ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE routine_events FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE routines ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE routines FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE rule_sets ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE rule_sets FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE run_events ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE run_events FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE run_steps ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE run_steps FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE runs ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE runs FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE sandbox_templates ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE sandbox_templates FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE sandboxes ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE sandboxes FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE saved_queries ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE saved_queries FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE scim_tokens ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE scim_tokens FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE secret_refs ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE secret_refs FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE service_accounts ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE service_accounts FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE service_connections ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE service_connections FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE signoffs ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE signoffs FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE skill_versions ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE skill_versions FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE skills ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE skills FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE sod_constraints ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE sod_constraints FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE standing_approvals ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE standing_approvals FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE support_access_grants ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE support_access_grants FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE team_members ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE team_members FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE teams ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE teams FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE tenant_domains ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE tenant_domains FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE tenant_pack_flags ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE tenant_pack_flags FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE tenants ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE tenants FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE tool_calls ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE tool_calls FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE tool_search_vectors ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE tool_search_vectors FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE tool_server_versions ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE tool_server_versions FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE tool_servers ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE tool_servers FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE tool_versions ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE tool_versions FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE tools ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE tools FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE usage_daily ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE usage_daily FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE usage_events ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE usage_events FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE users ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE users FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE webhook_deliveries ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE webhook_deliveries FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE workspace_files ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE workspace_files FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY tenant_isolation ON a2a_push_configs USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON a2a_tasks USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON agent_api_grants USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON agent_api_idempotency USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON agent_api_keys USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON agent_version_bindings USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON agent_versions USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON agents USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON api_keys USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON approval_decisions USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON approvals USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_insert ON audit_events FOR INSERT WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_read ON audit_events FOR SELECT USING ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON channel_identities USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON channel_integrations USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON channel_posts USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON channel_threads USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON chunk_embeddings USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON connector_installs USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON conversation_shares USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON conversation_summaries USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON conversations USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON credential_grants USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON credential_providers USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON data_connections USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON document_checks USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON document_chunks USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON document_comparisons USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON document_extractions USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON document_revisions USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON document_rewrites USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY document_delete ON documents AS RESTRICTIVE FOR DELETE USING (((collection_id IS NOT NULL) OR (owner_user_id = app_user_id())))"
    )
    op.execute(
        "CREATE POLICY document_insert ON documents AS RESTRICTIVE FOR INSERT WITH CHECK (((collection_id IS NOT NULL) OR (owner_user_id = app_user_id())))"
    )
    op.execute(
        "CREATE POLICY document_read ON documents AS RESTRICTIVE FOR SELECT USING (((collection_id IS NOT NULL) OR ((owner_user_id IS NOT NULL) AND ((owner_user_id = app_user_id()) OR (EXISTS ( SELECT 1\n   FROM ((files file\n     JOIN agents agent ON (((agent.tenant_id = documents.tenant_id) AND (agent.disabled_at IS NULL) AND (agent.status = 'published'::text))))\n     JOIN agent_versions version ON (((version.id = agent.published_version_id) AND (version.tenant_id = agent.tenant_id))))\n  WHERE ((file.tenant_id = documents.tenant_id) AND (file.deleted_at IS NULL) AND (file.owner_user_id IS NOT NULL) AND ((file.id = documents.raw_file_id) OR ((documents.content_hash <> ''::text) AND (file.sha256 = documents.content_hash))) AND ((COALESCE((version.definition #> '{knowledge,fileIds}'::text[]), '[]'::jsonb) ? (file.id)::text) OR (COALESCE((version.definition #> '{knowledge,file_ids}'::text[]), '[]'::jsonb) ? (file.id)::text)) AND ((agent.visibility = 'tenant'::text) OR (agent.owner_user_id = app_user_id()) OR ((agent.visibility = 'team'::text) AND (EXISTS ( SELECT 1\n           FROM team_members member\n          WHERE ((member.team_id = agent.owner_team_id) AND (member.user_id = app_user_id()) AND (member.tenant_id = agent.tenant_id)))))))))))))"
    )
    op.execute(
        "CREATE POLICY document_update ON documents AS RESTRICTIVE FOR UPDATE USING (((collection_id IS NOT NULL) OR (owner_user_id = app_user_id()))) WITH CHECK (((collection_id IS NOT NULL) OR (owner_user_id = app_user_id())))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON documents USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON encrypted_secrets USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON eval_cases USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON eval_results USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON eval_runs USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON eval_suites USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON extension_row_versions USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON extension_rows USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON file_blob_payloads USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON files USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON group_members USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON groups USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON guest_grants USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON guest_login_challenges USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON guest_principals USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON human_questions USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON idempotency_keys USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON identity_providers USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON ingestion_jobs USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON installed_pack_resources USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON installed_packs USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON invitations USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON job_progress USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON judgements USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON knowledge_collections USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON knowledge_sources USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON memory_facts USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON message_feedback USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON messages USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY read_platform_or_own ON model_aliases FOR SELECT USING (((tenant_id IS NULL) OR (tenant_id = app_tenant_id())))"
    )
    op.execute(
        "CREATE POLICY write_own ON model_aliases USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY read_platform_or_own ON model_providers FOR SELECT USING (((tenant_id IS NULL) OR (tenant_id = app_tenant_id())))"
    )
    op.execute(
        "CREATE POLICY write_own ON model_providers USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY read_platform_or_own ON models FOR SELECT USING (((tenant_id IS NULL) OR (tenant_id = app_tenant_id())))"
    )
    op.execute(
        "CREATE POLICY write_own ON models USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON named_secrets USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON notifications USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON oauth_states USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON outbound_webhooks USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_insert ON outbox_events FOR INSERT WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_read ON outbox_events FOR SELECT USING ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY read_platform_or_own ON pack_registrations FOR SELECT USING (((tenant_id IS NULL) OR (tenant_id = app_tenant_id())))"
    )
    op.execute(
        "CREATE POLICY write_own ON pack_registrations USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON password_resets USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute("CREATE POLICY read_all ON plans FOR SELECT USING (true)")
    op.execute(
        "CREATE POLICY tenant_isolation ON policies USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON policy_versions USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON push_subscriptions USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON quotas USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON resource_settings USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON review_items USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON review_queues USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON role_assignments USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY read_platform_or_own ON roles FOR SELECT USING (((tenant_id IS NULL) OR (tenant_id = app_tenant_id())))"
    )
    op.execute(
        "CREATE POLICY write_own ON roles USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON routine_events USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON routines USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON rule_sets USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON run_events USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON run_steps USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON runs USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY read_platform_or_own ON sandbox_templates FOR SELECT USING (((tenant_id IS NULL) OR (tenant_id = app_tenant_id())))"
    )
    op.execute(
        "CREATE POLICY write_own ON sandbox_templates USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON sandboxes USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON saved_queries USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON scim_tokens USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON secret_refs USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON service_accounts USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON service_connections USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON signoffs USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON skill_versions USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON skills USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON sod_constraints USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON standing_approvals USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON support_access_grants USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON team_members USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON teams USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON tenant_domains USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON tenant_pack_flags USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute("CREATE POLICY read_own ON tenants FOR SELECT USING ((id = app_tenant_id()))")
    op.execute(
        "CREATE POLICY tenant_isolation ON tool_calls USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON tool_search_vectors USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY read_platform_or_own ON tool_server_versions FOR SELECT USING (((tenant_id IS NULL) OR (tenant_id = app_tenant_id())))"
    )
    op.execute(
        "CREATE POLICY write_own ON tool_server_versions USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY read_platform_or_own ON tool_servers FOR SELECT USING (((tenant_id IS NULL) OR (tenant_id = app_tenant_id())))"
    )
    op.execute(
        "CREATE POLICY write_own ON tool_servers USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY read_platform_or_own ON tool_versions FOR SELECT USING (((tenant_id IS NULL) OR (tenant_id = app_tenant_id())))"
    )
    op.execute(
        "CREATE POLICY write_own ON tool_versions USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY read_platform_or_own ON tools FOR SELECT USING (((tenant_id IS NULL) OR (tenant_id = app_tenant_id())))"
    )
    op.execute(
        "CREATE POLICY write_own ON tools USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON usage_daily USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON usage_events USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON users USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON webhook_deliveries USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )
    op.execute(
        "CREATE POLICY tenant_isolation ON workspace_files USING ((tenant_id = app_tenant_id())) WITH CHECK ((tenant_id = app_tenant_id()))"
    )

    # Triggers.
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON a2a_push_configs FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON a2a_tasks FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON agent_api_keys FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER published_immutable BEFORE UPDATE ON agent_versions FOR EACH ROW EXECUTE FUNCTION forbid_published_agent_version_update()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON agent_versions FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON agents FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON approvals FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER append_only BEFORE DELETE OR UPDATE ON audit_events FOR EACH ROW EXECUTE FUNCTION forbid_update_delete()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON channel_integrations FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON connector_installs FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON conversation_summaries FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON conversations FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON credential_grants FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON credential_providers FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON data_connections FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON document_checks FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON document_comparisons FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON document_rewrites FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON documents FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON eval_cases FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON eval_suites FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON extension_rows FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON files FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON groups FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON guest_principals FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON human_questions FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON identity_providers FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON job_progress FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER append_only BEFORE DELETE OR UPDATE ON judgements FOR EACH ROW EXECUTE FUNCTION forbid_update_delete()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON knowledge_collections FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON knowledge_sources FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON memory_facts FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON messages FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON model_aliases FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON model_providers FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON models FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON named_secrets FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON outbound_webhooks FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON plans FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON policies FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER append_only BEFORE DELETE OR UPDATE ON policy_versions FOR EACH ROW EXECUTE FUNCTION forbid_update_delete()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON push_subscriptions FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON quotas FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON review_items FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON review_queues FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON roles FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON routines FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER append_only BEFORE DELETE OR UPDATE ON rule_sets FOR EACH ROW EXECUTE FUNCTION forbid_update_delete()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON run_steps FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON runs FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON sandbox_templates FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON sandboxes FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER append_only BEFORE DELETE OR UPDATE ON saved_queries FOR EACH ROW EXECUTE FUNCTION forbid_update_delete()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON secret_refs FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON service_accounts FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON service_connections FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER append_only BEFORE DELETE OR UPDATE ON signoffs FOR EACH ROW EXECUTE FUNCTION forbid_update_delete()"
    )
    op.execute(
        "CREATE TRIGGER skill_versions_immutable BEFORE DELETE OR UPDATE ON skill_versions FOR EACH ROW EXECUTE FUNCTION skill_versions_immutable()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON skills FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON sod_constraints FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON teams FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON tenant_pack_flags FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON tenants FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON tool_search_vectors FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON tool_servers FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER tool_versions_immutable BEFORE DELETE OR UPDATE ON tool_versions FOR EACH ROW EXECUTE FUNCTION forbid_approved_tool_version_change()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON tools FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON users FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON webhook_deliveries FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER set_updated_at BEFORE UPDATE ON workspace_files FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )

    # Grants. Each table gets exactly what its role may do.
    for table, app, platform, readonly in _GRANTS:
        op.execute(f"REVOKE ALL ON {table} FROM ar_app, ar_platform, ar_readonly")
        for role, rights in (("ar_app", app), ("ar_platform", platform), ("ar_readonly", readonly)):
            if rights:
                op.execute(f"GRANT {rights} ON {table} TO {role}")
    op.execute("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO ar_app, ar_platform")
    op.execute("GRANT SELECT ON ALL SEQUENCES IN SCHEMA public TO ar_readonly")
    op.execute(
        "REVOKE ALL ON FUNCTION purge_audit_events(p_tenant uuid, p_before timestamp with time zone) FROM PUBLIC"
    )
    op.execute(
        "GRANT EXECUTE ON FUNCTION purge_audit_events(p_tenant uuid, p_before timestamp with time zone) TO ar_platform"
    )


def _tables() -> None:
    op.create_table(
        "extension_rows",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("pack_id", sa.Text(), nullable=False),
        sa.Column("bucket", sa.Text(), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("reason", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_extension_rows")),
    )
    op.create_index(
        "ix_extension_rows_tenant_pack",
        "extension_rows",
        ["tenant_id", "pack_id", "bucket"],
        unique=False,
    )
    op.create_table(
        "plans",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("key", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column(
            "limits",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("is_public", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_plans")),
        sa.UniqueConstraint("key", name=op.f("uq_plans_key")),
    )
    op.create_table(
        "tenants",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("slug", postgresql.CITEXT(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'active'"), nullable=False),
        sa.Column("plan_id", sa.UUID(), nullable=False),
        sa.Column("keycloak_org_id", sa.Text(), nullable=True),
        sa.Column("isolation_tier", sa.Text(), server_default=sa.text("'shared'"), nullable=False),
        sa.Column("data_residency", sa.Text(), server_default=sa.text("'in'"), nullable=False),
        sa.Column(
            "billing_currency", sa.CHAR(length=3), server_default=sa.text("'INR'"), nullable=False
        ),
        sa.Column(
            "settings",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "isolation_tier IN ('shared','dedicated_db','dedicated_cluster')",
            name=op.f("ck_tenants_isolation_tier"),
        ),
        sa.CheckConstraint(
            "slug ~ '^[a-z0-9][a-z0-9-]{1,48}[a-z0-9]$'", name=op.f("ck_tenants_slug")
        ),
        sa.CheckConstraint(
            "status IN ('provisioning','active','suspended','deleting','deleted')",
            name=op.f("ck_tenants_status"),
        ),
        sa.ForeignKeyConstraint(["plan_id"], ["plans.id"], name=op.f("fk_tenants_plan_id_plans")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tenants")),
        sa.UniqueConstraint("keycloak_org_id", name=op.f("uq_tenants_keycloak_org_id")),
        sa.UniqueConstraint("slug", name=op.f("uq_tenants_slug")),
    )
    op.create_table(
        "audit_events",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=True),
        sa.Column("tenant_seq", sa.BigInteger(), nullable=False),
        sa.Column(
            "occurred_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("actor_type", sa.Text(), nullable=False),
        sa.Column("actor_id", sa.Text(), nullable=False),
        sa.Column("on_behalf_of_user_id", sa.UUID(), nullable=True),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("target_type", sa.Text(), nullable=False),
        sa.Column("target_id", sa.Text(), nullable=True),
        sa.Column("agent_id", sa.UUID(), nullable=True),
        sa.Column("run_id", sa.UUID(), nullable=True),
        sa.Column("tool_call_id", sa.UUID(), nullable=True),
        sa.Column("decision", sa.Text(), nullable=True),
        sa.Column("outcome", sa.Text(), server_default=sa.text("'success'"), nullable=False),
        sa.Column("data_classification", sa.Text(), nullable=True),
        sa.Column("ip", postgresql.INET(), nullable=True),
        sa.Column("user_agent", sa.Text(), nullable=True),
        sa.Column("trace_id", sa.Text(), nullable=True),
        sa.Column(
            "detail",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("prev_hash", sa.Text(), nullable=False),
        sa.Column("hash", sa.Text(), nullable=False),
        sa.CheckConstraint(
            "actor_type IN ('user','service_account','agent','system','platform_admin')",
            name=op.f("ck_audit_events_actor_type"),
        ),
        sa.CheckConstraint(
            "outcome IN ('success','failure')", name=op.f("ck_audit_events_outcome")
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_audit_events_tenant_id_tenants"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_audit_events")),
        sa.UniqueConstraint(
            "tenant_id",
            "tenant_seq",
            name="uq_audit_events_seq",
            postgresql_nulls_not_distinct=True,
        ),
    )
    op.create_index(
        "ix_audit_action",
        "audit_events",
        ["tenant_id", "action", sa.literal_column("occurred_at DESC")],
        unique=False,
    )
    op.create_index(
        "ix_audit_actor",
        "audit_events",
        ["tenant_id", "actor_id", sa.literal_column("occurred_at DESC")],
        unique=False,
    )
    op.create_index(
        "ix_audit_tenant_time",
        "audit_events",
        ["tenant_id", sa.literal_column("occurred_at DESC")],
        unique=False,
    )
    op.create_table(
        "document_extractions",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("document_id", sa.UUID(), nullable=False),
        sa.Column("content_hash", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("schema_hash", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("model_alias", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("strategy", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'done'"), nullable=False),
        sa.Column(
            "fields",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "result",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "corrections",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("approval_id", sa.UUID(), nullable=True),
        sa.Column("run_id", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_document_extractions_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_document_extractions")),
    )
    op.create_index(
        "ix_document_extractions_document",
        "document_extractions",
        ["tenant_id", "document_id", sa.literal_column("created_at DESC")],
        unique=False,
    )
    op.create_table(
        "encrypted_secrets",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("key_id", sa.Text(), nullable=False),
        sa.Column("wrapped_dek", sa.LargeBinary(), nullable=False),
        sa.Column("nonce", sa.LargeBinary(), nullable=False),
        sa.Column("ciphertext", sa.LargeBinary(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_encrypted_secrets_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_encrypted_secrets")),
    )
    op.create_index("ix_encrypted_secrets_tenant", "encrypted_secrets", ["tenant_id"], unique=False)
    op.create_table(
        "extension_row_versions",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("row_id", sa.UUID(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("reason", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_extension_row_versions_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_extension_row_versions")),
    )
    op.create_index(
        "ix_extension_row_versions_row",
        "extension_row_versions",
        ["tenant_id", "row_id", "version"],
        unique=False,
    )
    op.create_table(
        "file_blob_payloads",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("body", sa.LargeBinary(), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_file_blob_payloads_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_file_blob_payloads")),
    )
    op.create_index(
        "ix_file_blob_payloads_tenant", "file_blob_payloads", ["tenant_id"], unique=False
    )
    op.create_table(
        "groups",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("external_id", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("source IN ('scim','idp_claim','local')", name=op.f("ck_groups_source")),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_groups_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_groups")),
        sa.UniqueConstraint("tenant_id", "external_id", name="uq_groups_external"),
        sa.UniqueConstraint("tenant_id", "name", name="uq_groups_name"),
    )
    op.create_table(
        "idempotency_keys",
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("principal_id", sa.Text(), nullable=False),
        sa.Column("key", sa.Text(), nullable=False),
        sa.Column("request_hash", sa.Text(), nullable=False),
        sa.Column("status_code", sa.Integer(), nullable=True),
        sa.Column("response_body", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_idempotency_keys_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "tenant_id", "principal_id", "key", name=op.f("pk_idempotency_keys")
        ),
    )
    op.create_index("ix_idempotency_created", "idempotency_keys", ["created_at"], unique=False)
    op.create_table(
        "identity_providers",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("display_name", sa.Text(), nullable=False),
        sa.Column("keycloak_alias", sa.Text(), nullable=False),
        sa.Column("config", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("secret_ref_id", sa.UUID(), nullable=True),
        sa.Column("status", sa.Text(), server_default=sa.text("'active'"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("kind IN ('oidc','saml')", name=op.f("ck_identity_providers_kind")),
        sa.CheckConstraint(
            "status IN ('active','disabled')", name=op.f("ck_identity_providers_status")
        ),
        sa.ForeignKeyConstraint(
            ["secret_ref_id"],
            ["secret_refs.id"],
            name="fk_idp_secret",
            ondelete="SET NULL",
            use_alter=True,
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_identity_providers_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_identity_providers")),
        sa.UniqueConstraint("keycloak_alias", name=op.f("uq_identity_providers_keycloak_alias")),
    )
    op.create_index(
        "ix_identity_providers_tenant", "identity_providers", ["tenant_id"], unique=False
    )
    op.create_table(
        "named_secrets",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column(
            "ciphertext", sa.LargeBinary(), server_default=sa.text("'\\x'::bytea"), nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_named_secrets_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_named_secrets")),
    )
    op.create_index(
        "ux_named_secrets_name",
        "named_secrets",
        ["tenant_id", sa.literal_column("lower(name)")],
        unique=True,
    )
    op.create_table(
        "outbox_events",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=True),
        sa.Column("topic", sa.Text(), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("attempts", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_outbox_events_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_outbox_events")),
    )
    op.create_index("ix_outbox_tenant", "outbox_events", ["tenant_id", "created_at"], unique=False)
    op.create_index(
        "ix_outbox_unpublished",
        "outbox_events",
        ["created_at"],
        unique=False,
        postgresql_where=sa.text("published_at IS NULL"),
    )
    op.create_table(
        "pack_registrations",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=True),
        sa.Column("pack_id", sa.Text(), nullable=False),
        sa.Column("version", sa.Text(), nullable=False),
        sa.Column("manifest", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_pack_registrations_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_pack_registrations")),
        sa.UniqueConstraint("pack_id", "version", name="uq_pack_registrations_version"),
    )
    op.create_table(
        "quotas",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("scope_type", sa.Text(), nullable=False),
        sa.Column("scope_id", sa.UUID(), nullable=True),
        sa.Column("metric", sa.Text(), nullable=False),
        sa.Column("period", sa.Text(), nullable=False),
        sa.Column("limit_value", sa.BigInteger(), nullable=False),
        sa.Column("action", sa.Text(), server_default=sa.text("'block'"), nullable=False),
        sa.Column("warn_at_pct", sa.Integer(), server_default=sa.text("80"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("action IN ('block','warn')", name=op.f("ck_quotas_action")),
        sa.CheckConstraint(
            "metric IN ('cost_micros','model_tokens','runs','sandbox_cpu_seconds','tool_calls')",
            name=op.f("ck_quotas_metric"),
        ),
        sa.CheckConstraint("period IN ('day','month')", name=op.f("ck_quotas_period")),
        sa.CheckConstraint(
            "scope_type IN ('tenant','team','user','agent','api_key')",
            name=op.f("ck_quotas_scope_type"),
        ),
        sa.CheckConstraint("limit_value >= 0", name=op.f("ck_quotas_limit_value")),
        sa.CheckConstraint("warn_at_pct BETWEEN 1 AND 100", name=op.f("ck_quotas_warn_at_pct")),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_quotas_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_quotas")),
        sa.UniqueConstraint(
            "tenant_id",
            "scope_type",
            "scope_id",
            "metric",
            "period",
            name="uq_quotas_scope",
            postgresql_nulls_not_distinct=True,
        ),
    )
    op.create_table(
        "resource_settings",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("resource_type", sa.Text(), nullable=False),
        sa.Column("resource_id", sa.Text(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("schema", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("document", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_resource_settings_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_resource_settings")),
        sa.UniqueConstraint(
            "tenant_id",
            "resource_type",
            "resource_id",
            "version",
            name="uq_resource_settings_version",
        ),
    )
    op.create_table(
        "review_queues",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("slug", postgresql.CITEXT(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("subject_type", sa.Text(), nullable=False),
        sa.Column("levels", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("statement_template", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "subject_type IN ('artifact','file','message','evidence_item','sealed_record','run_record','agent_card','binder','packet','pack_record','saved_query')",
            name=op.f("ck_review_queues_subject_type"),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_review_queues_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_review_queues")),
        sa.UniqueConstraint("tenant_id", "slug", name="uq_review_queues_slug"),
    )
    op.create_index("ix_review_queues_tenant", "review_queues", ["tenant_id"], unique=False)
    op.create_table(
        "roles",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=True),
        sa.Column("key", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column(
            "permissions",
            postgresql.ARRAY(sa.Text()),
            server_default=sa.text("'{}'::text[]"),
            nullable=False,
        ),
        sa.Column("is_system", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("key ~ '^[a-z][a-z0-9_]{1,40}$'", name=op.f("ck_roles_key")),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_roles_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_roles")),
    )
    op.create_index(
        "ux_roles_key",
        "roles",
        [
            sa.literal_column("coalesce(tenant_id, '00000000-0000-0000-0000-000000000000'::uuid)"),
            "key",
        ],
        unique=True,
    )
    op.create_table(
        "sandbox_templates",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=True),
        sa.Column("slug", postgresql.CITEXT(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("image_ref", sa.Text(), nullable=False),
        sa.Column("runtime_class", sa.Text(), server_default=sa.text("'gvisor'"), nullable=False),
        sa.Column("cpu_millis", sa.Integer(), server_default=sa.text("2000"), nullable=False),
        sa.Column("memory_mb", sa.Integer(), server_default=sa.text("4096"), nullable=False),
        sa.Column("disk_gb", sa.Integer(), server_default=sa.text("10"), nullable=False),
        sa.Column("allow_browser", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("allow_packages", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "egress_allowlist",
            postgresql.ARRAY(sa.Text()),
            server_default=sa.text("'{}'::text[]"),
            nullable=False,
        ),
        sa.Column(
            "max_classification",
            sa.Text(),
            server_default=sa.text("'confidential'"),
            nullable=False,
        ),
        sa.Column("idle_suspend_s", sa.Integer(), server_default=sa.text("900"), nullable=False),
        sa.Column("max_lifetime_s", sa.Integer(), server_default=sa.text("86400"), nullable=False),
        sa.Column("exec_timeout_s", sa.Integer(), server_default=sa.text("120"), nullable=False),
        sa.Column("retention_days", sa.Integer(), server_default=sa.text("7"), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'active'"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "max_classification IN ('public','internal','confidential','restricted')",
            name=op.f("ck_sandbox_templates_max_classification"),
        ),
        sa.CheckConstraint(
            "runtime_class IN ('gvisor','kata','runc_dev')",
            name=op.f("ck_sandbox_templates_runtime_class"),
        ),
        sa.CheckConstraint(
            "status IN ('active','disabled')", name=op.f("ck_sandbox_templates_status")
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_sandbox_templates_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sandbox_templates")),
    )
    op.create_index(
        "ux_sandbox_templates_slug",
        "sandbox_templates",
        [
            sa.literal_column("coalesce(tenant_id, '00000000-0000-0000-0000-000000000000'::uuid)"),
            "slug",
        ],
        unique=True,
    )
    op.create_table(
        "saved_queries",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("sql", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("content_hash", sa.Text(), nullable=False),
        sa.Column("created_by_user_id", sa.UUID(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_saved_queries_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_saved_queries")),
        sa.UniqueConstraint("tenant_id", "name", "version", name="uq_saved_queries_version"),
    )
    op.create_index("ix_saved_queries_tenant", "saved_queries", ["tenant_id", "name"], unique=False)
    op.create_table(
        "sod_constraints",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("kind", sa.Text(), server_default=sa.text("'conflicting_roles'"), nullable=False),
        sa.Column("role_a", sa.Text(), nullable=False),
        sa.Column("role_b", sa.Text(), nullable=False),
        sa.Column("applies_to", sa.Text(), nullable=False),
        sa.Column("enabled", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "applies_to IN ('approval','signoff','both')",
            name=op.f("ck_sod_constraints_applies_to"),
        ),
        sa.CheckConstraint("kind IN ('conflicting_roles')", name=op.f("ck_sod_constraints_kind")),
        sa.CheckConstraint("role_a <> role_b", name=op.f("ck_sod_constraints_roles_differ")),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_sod_constraints_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sod_constraints")),
        sa.UniqueConstraint(
            "tenant_id", "role_a", "role_b", "applies_to", name="uq_sod_constraints_roles"
        ),
    )
    op.create_index("ix_sod_constraints_tenant", "sod_constraints", ["tenant_id"], unique=False)
    op.create_table(
        "tenant_domains",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("domain", postgresql.CITEXT(), nullable=False),
        sa.Column("verification_token", sa.Text(), nullable=False),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_tenant_domains_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tenant_domains")),
        sa.UniqueConstraint("domain", name=op.f("uq_tenant_domains_domain")),
    )
    op.create_index("ix_tenant_domains_tenant", "tenant_domains", ["tenant_id"], unique=False)
    op.create_table(
        "tenant_pack_flags",
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("pack_id", sa.Text(), nullable=False),
        sa.Column("enabled", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "settings",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_tenant_pack_flags_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "pack_id", name=op.f("pk_tenant_pack_flags")),
    )
    op.create_table(
        "tool_search_vectors",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("model_id", sa.Text(), nullable=False),
        sa.Column("text_hash", sa.Text(), nullable=False),
        sa.Column("vector", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_tool_search_vectors_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tool_search_vectors")),
    )
    op.create_index(
        "uq_tool_search_vectors_text",
        "tool_search_vectors",
        ["tenant_id", "model_id", "text_hash"],
        unique=True,
    )
    op.create_table(
        "usage_daily",
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("metric", sa.Text(), nullable=False),
        sa.Column(
            "user_id",
            sa.UUID(),
            server_default=sa.text("'00000000-0000-0000-0000-000000000000'::uuid"),
            nullable=False,
        ),
        sa.Column(
            "team_id",
            sa.UUID(),
            server_default=sa.text("'00000000-0000-0000-0000-000000000000'::uuid"),
            nullable=False,
        ),
        sa.Column(
            "agent_id",
            sa.UUID(),
            server_default=sa.text("'00000000-0000-0000-0000-000000000000'::uuid"),
            nullable=False,
        ),
        sa.Column("model_alias", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column(
            "api_key_id",
            sa.UUID(),
            server_default=sa.text("'00000000-0000-0000-0000-000000000000'::uuid"),
            nullable=False,
        ),
        sa.Column("quantity", sa.BigInteger(), nullable=False),
        sa.Column("cost_micros", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_usage_daily_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "tenant_id",
            "day",
            "metric",
            "user_id",
            "team_id",
            "agent_id",
            "model_alias",
            "api_key_id",
            name=op.f("pk_usage_daily"),
        ),
    )
    op.create_table(
        "usage_events",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column(
            "occurred_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("metric", sa.Text(), nullable=False),
        sa.Column("quantity", sa.BigInteger(), nullable=False),
        sa.Column("cost_micros", sa.BigInteger(), server_default=sa.text("0"), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=True),
        sa.Column("team_id", sa.UUID(), nullable=True),
        sa.Column("agent_id", sa.UUID(), nullable=True),
        sa.Column("routine_id", sa.UUID(), nullable=True),
        sa.Column("run_id", sa.UUID(), nullable=True),
        sa.Column("model_id", sa.UUID(), nullable=True),
        sa.Column("model_alias", sa.Text(), nullable=True),
        sa.Column("tool_id", sa.UUID(), nullable=True),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("dedupe_key", sa.Text(), nullable=False),
        sa.Column("api_key_id", sa.UUID(), nullable=True),
        sa.CheckConstraint(
            "metric IN ('model_input_tokens','model_output_tokens','model_cached_tokens','embedding_tokens','rerank_requests','tool_calls','sandbox_cpu_seconds','sandbox_sessions','storage_bytes','runs')",
            name=op.f("ck_usage_events_metric"),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_usage_events_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_usage_events")),
        sa.UniqueConstraint("tenant_id", "dedupe_key", name="uq_usage_events_dedupe"),
    )
    op.create_index(
        "ix_usage_events_api_key",
        "usage_events",
        ["tenant_id", "api_key_id"],
        unique=False,
        postgresql_where=sa.text("api_key_id IS NOT NULL"),
    )
    op.create_index(
        "ix_usage_events_time", "usage_events", ["tenant_id", "occurred_at"], unique=False
    )
    op.create_table(
        "users",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("idp_subject", sa.Text(), nullable=False),
        sa.Column("email", postgresql.CITEXT(), nullable=False),
        sa.Column("display_name", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'active'"), nullable=False),
        sa.Column("kind", sa.Text(), server_default=sa.text("'person'"), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=True),
        sa.Column("password_set_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "attributes",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "settings",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("scim_external_id", sa.Text(), nullable=True),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("kind IN ('person','service')", name=op.f("ck_users_kind")),
        sa.CheckConstraint(
            "status IN ('invited','active','suspended','deprovisioned')",
            name=op.f("ck_users_status"),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_users_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint("tenant_id", "email", name="uq_users_email"),
        sa.UniqueConstraint("tenant_id", "idp_subject", name="uq_users_subject"),
    )
    op.create_index("ix_users_tenant_status", "users", ["tenant_id", "status"], unique=False)
    op.create_table(
        "group_members",
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("group_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["group_id"],
            ["groups.id"],
            name=op.f("fk_group_members_group_id_groups"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_group_members_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_group_members_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("group_id", "user_id", name=op.f("pk_group_members")),
    )
    op.create_index(
        "ix_group_members_user", "group_members", ["tenant_id", "user_id"], unique=False
    )
    op.create_table(
        "installed_packs",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("pack_id", sa.Text(), nullable=False),
        sa.Column("version", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'installed'"), nullable=False),
        sa.Column("manifest", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("manifest_hash", sa.Text(), nullable=False),
        sa.Column("signature", sa.Text(), nullable=True),
        sa.Column("signature_key_id", sa.Text(), nullable=True),
        sa.Column("installed_by", sa.UUID(), nullable=True),
        sa.Column(
            "installed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "pack_id ~ '^[a-z][a-z0-9_]{1,40}$'", name=op.f("ck_installed_packs_pack_id")
        ),
        sa.CheckConstraint(
            "status IN ('installed','uninstalled')", name=op.f("ck_installed_packs_status")
        ),
        sa.ForeignKeyConstraint(
            ["installed_by"],
            ["users.id"],
            name=op.f("fk_installed_packs_installed_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_installed_packs_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_installed_packs")),
        sa.UniqueConstraint("tenant_id", "pack_id", "version", name="uq_installed_packs_version"),
    )
    op.create_index(
        "ix_installed_packs_tenant", "installed_packs", ["tenant_id", "pack_id"], unique=False
    )
    op.create_table(
        "invitations",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("email", postgresql.CITEXT(), nullable=False),
        sa.Column(
            "role_keys",
            postgresql.ARRAY(sa.Text()),
            server_default=sa.text("'{member}'::text[]"),
            nullable=False,
        ),
        sa.Column("token_hash", sa.Text(), nullable=False),
        sa.Column("invited_by", sa.UUID(), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["invited_by"],
            ["users.id"],
            name=op.f("fk_invitations_invited_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_invitations_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_invitations")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_invitations_token_hash")),
    )
    op.create_index(
        "ix_invitations_tenant_email", "invitations", ["tenant_id", "email"], unique=False
    )
    op.create_table(
        "notifications",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("body", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("link", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column(
            "data",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "kind IN ('approval_requested','approval_decided','routine_failed','routine_paused','run_completed','tool_review_requested','tool_review_decided','quota_warning','ingestion_failed','credential_required','conversation_shared','routine_completed','export_ready','file_quarantined','memory_review_requested','eval_completed','system')",
            name=op.f("ck_notifications_kind"),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_notifications_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_notifications_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_notifications")),
    )
    op.create_index(
        "ix_notifications_unread",
        "notifications",
        ["tenant_id", "user_id"],
        unique=False,
        postgresql_where=sa.text("read_at IS NULL"),
    )
    op.create_index(
        "ix_notifications_user",
        "notifications",
        ["tenant_id", "user_id", sa.literal_column("created_at DESC")],
        unique=False,
    )
    op.create_table(
        "outbound_webhooks",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("secret_ref_id", sa.UUID(), nullable=True),
        sa.Column(
            "topics",
            postgresql.ARRAY(sa.Text()),
            server_default=sa.text("ARRAY[]::text[]"),
            nullable=False,
        ),
        sa.Column("status", sa.Text(), server_default=sa.text("'active'"), nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('active','disabled','failing')", name=op.f("ck_outbound_webhooks_status")
        ),
        sa.CheckConstraint("url ~ '^https://'", name=op.f("ck_outbound_webhooks_url")),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_outbound_webhooks_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["secret_ref_id"],
            ["secret_refs.id"],
            name="fk_webhook_secret",
            ondelete="RESTRICT",
            use_alter=True,
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_outbound_webhooks_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_outbound_webhooks")),
        sa.UniqueConstraint("tenant_id", "name", name="uq_outbound_webhooks_name"),
    )
    op.create_table(
        "password_resets",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("token_hash", sa.Text(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_password_resets_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_password_resets_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_password_resets")),
    )
    op.create_table(
        "policies",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("kind", sa.Text(), server_default=sa.text("'rules'"), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'draft'"), nullable=False),
        sa.Column("priority", sa.Integer(), server_default=sa.text("100"), nullable=False),
        sa.Column("active_version_id", sa.UUID(), nullable=True),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("kind IN ('rules','rego')", name=op.f("ck_policies_kind")),
        sa.CheckConstraint(
            "status IN ('draft','active','disabled')", name=op.f("ck_policies_status")
        ),
        sa.ForeignKeyConstraint(
            ["active_version_id"],
            ["policy_versions.id"],
            name="fk_policies_active",
            initially="DEFERRED",
            deferrable=True,
            use_alter=True,
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_policies_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_policies_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_policies")),
        sa.UniqueConstraint("tenant_id", "name", name="uq_policies_name"),
    )
    op.create_table(
        "push_subscriptions",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("endpoint", sa.Text(), nullable=False),
        sa.Column(
            "content_encoding", sa.Text(), server_default=sa.text("'aes128gcm'"), nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_push_subscriptions_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_push_subscriptions_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_push_subscriptions")),
        sa.UniqueConstraint("tenant_id", "endpoint", name="uq_push_subscriptions_endpoint"),
    )
    op.create_table(
        "review_items",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("queue_id", sa.UUID(), nullable=False),
        sa.Column("subject_type", sa.Text(), nullable=False),
        sa.Column("subject_id", sa.UUID(), nullable=False),
        sa.Column(
            "subject_ref",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("content_hash", sa.Text(), nullable=False),
        sa.Column("statement_text", sa.Text(), nullable=False),
        sa.Column("statement_hash", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'pending'"), nullable=False),
        sa.Column("current_level", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("preparer_principal_type", sa.Text(), nullable=False),
        sa.Column("preparer_principal_id", sa.UUID(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "preparer_principal_type IN ('user','service_account','guest','agent')",
            name=op.f("ck_review_items_preparer_principal_type"),
        ),
        sa.CheckConstraint(
            "status IN ('pending','in_review','signed','rejected','expired','superseded')",
            name=op.f("ck_review_items_status"),
        ),
        sa.ForeignKeyConstraint(
            ["queue_id"],
            ["review_queues.id"],
            name=op.f("fk_review_items_queue_id_review_queues"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_review_items_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_review_items")),
    )
    op.create_index(
        "ix_review_items_queue", "review_items", ["tenant_id", "queue_id", "status"], unique=False
    )
    op.create_index(
        "ix_review_items_subject",
        "review_items",
        ["tenant_id", "subject_type", "subject_id"],
        unique=False,
    )
    op.create_table(
        "role_assignments",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("role_id", sa.UUID(), nullable=False),
        sa.Column("principal_type", sa.Text(), nullable=False),
        sa.Column("principal_id", sa.UUID(), nullable=False),
        sa.Column("scope_type", sa.Text(), server_default=sa.text("'tenant'"), nullable=False),
        sa.Column("scope_id", sa.UUID(), nullable=True),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "(scope_type = 'tenant' AND scope_id IS NULL) OR (scope_type = 'team' AND scope_id IS NOT NULL)",
            name=op.f("ck_role_assignments_scope"),
        ),
        sa.CheckConstraint(
            "principal_type IN ('user','group','team','service_account')",
            name=op.f("ck_role_assignments_principal_type"),
        ),
        sa.CheckConstraint(
            "scope_type IN ('tenant','team')", name=op.f("ck_role_assignments_scope_type")
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_role_assignments_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["role_id"],
            ["roles.id"],
            name=op.f("fk_role_assignments_role_id_roles"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_role_assignments_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_role_assignments")),
        sa.UniqueConstraint(
            "tenant_id",
            "role_id",
            "principal_type",
            "principal_id",
            "scope_type",
            "scope_id",
            name="uq_role_assignments",
            postgresql_nulls_not_distinct=True,
        ),
    )
    op.create_index(
        "ix_role_assignments_principal",
        "role_assignments",
        ["tenant_id", "principal_type", "principal_id"],
        unique=False,
    )
    op.create_table(
        "scim_tokens",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("prefix", sa.Text(), nullable=False),
        sa.Column("secret_hash", sa.Text(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_scim_tokens_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_scim_tokens_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_scim_tokens")),
        sa.UniqueConstraint("prefix", name=op.f("uq_scim_tokens_prefix")),
    )
    op.create_index("ix_scim_tokens_tenant", "scim_tokens", ["tenant_id"], unique=False)
    op.create_table(
        "secret_refs",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("backend", sa.Text(), nullable=False),
        sa.Column("path", sa.Text(), nullable=False),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("description", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("owner_user_id", sa.UUID(), nullable=True),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column("rotated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "backend IN ('vault','db_encrypted')", name=op.f("ck_secret_refs_backend")
        ),
        sa.CheckConstraint(
            "kind IN ('api_key','basic_auth','bearer_token','oauth_client','oauth_refresh_token','db_dsn','webhook_secret','generic')",
            name=op.f("ck_secret_refs_kind"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_secret_refs_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id"],
            ["users.id"],
            name=op.f("fk_secret_refs_owner_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_secret_refs_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_secret_refs")),
        sa.UniqueConstraint(
            "tenant_id",
            "owner_user_id",
            "name",
            name="uq_secret_refs_name",
            postgresql_nulls_not_distinct=True,
        ),
    )
    op.create_table(
        "service_accounts",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'active'"), nullable=False),
        sa.Column(
            "allow_on_behalf_of", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('active','disabled')", name=op.f("ck_service_accounts_status")
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_service_accounts_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_service_accounts_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_service_accounts")),
        sa.UniqueConstraint("tenant_id", "name", name="uq_service_accounts_name"),
    )
    op.create_table(
        "service_connections",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("owner_user_id", sa.UUID(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'active'"), nullable=False),
        sa.Column("header_name", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("username", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("token_url", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("authorize_url", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("client_id", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column(
            "scopes",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("probe_url", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column(
            "secret", sa.LargeBinary(), server_default=sa.text("'\\x'::bytea"), nullable=False
        ),
        sa.Column(
            "access_token", sa.LargeBinary(), server_default=sa.text("'\\x'::bytea"), nullable=False
        ),
        sa.Column(
            "refresh_token",
            sa.LargeBinary(),
            server_default=sa.text("'\\x'::bytea"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.Text(), nullable=True),
        sa.Column("last_tested_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "kind IN ('api_key','bearer','basic','oauth_authorization_code','oauth_client_credentials','token_exchange')",
            name=op.f("ck_service_connections_kind"),
        ),
        sa.CheckConstraint(
            "status IN ('active','revoked','expired')", name=op.f("ck_service_connections_status")
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id"],
            ["users.id"],
            name=op.f("fk_service_connections_owner_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_service_connections_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_service_connections")),
    )
    op.create_index(
        "ux_service_connections_name",
        "service_connections",
        ["tenant_id", sa.literal_column("lower(name)")],
        unique=True,
    )
    op.create_table(
        "support_access_grants",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("operator_subject", sa.Text(), nullable=False),
        sa.Column("operator_email", postgresql.CITEXT(), nullable=False),
        sa.Column("level", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("ticket_ref", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("granted_by", sa.UUID(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "level IN ('metadata','content')", name=op.f("ck_support_access_grants_level")
        ),
        sa.CheckConstraint(
            "length(reason) BETWEEN 10 AND 1000", name=op.f("ck_support_access_grants_reason")
        ),
        sa.ForeignKeyConstraint(
            ["granted_by"],
            ["users.id"],
            name=op.f("fk_support_access_grants_granted_by_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_support_access_grants_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_support_access_grants")),
    )
    op.create_index(
        "ix_support_grants_active",
        "support_access_grants",
        ["tenant_id", "operator_subject"],
        unique=False,
        postgresql_where=sa.text("revoked_at IS NULL"),
    )
    op.create_table(
        "teams",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("slug", postgresql.CITEXT(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("group_id", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["group_id"], ["groups.id"], name=op.f("fk_teams_group_id_groups"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_teams_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_teams")),
        sa.UniqueConstraint("tenant_id", "slug", name="uq_teams_slug"),
    )
    op.create_table(
        "agents",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("slug", postgresql.CITEXT(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("avatar_file_id", sa.UUID(), nullable=True),
        sa.Column("owner_user_id", sa.UUID(), nullable=True),
        sa.Column("owner_team_id", sa.UUID(), nullable=True),
        sa.Column("visibility", sa.Text(), server_default=sa.text("'private'"), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'draft'"), nullable=False),
        sa.Column("disabled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("disabled_reason", sa.Text(), nullable=True),
        sa.Column("risk_tier", sa.Text(), server_default=sa.text("'low'"), nullable=False),
        sa.Column("draft_version_id", sa.UUID(), nullable=True),
        sa.Column("published_version_id", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "risk_tier IN ('low','medium','high')", name=op.f("ck_agents_risk_tier")
        ),
        sa.CheckConstraint("slug ~ '^[a-z0-9][a-z0-9-]{1,62}$'", name=op.f("ck_agents_slug")),
        sa.CheckConstraint(
            "status IN ('draft','published','archived')", name=op.f("ck_agents_status")
        ),
        sa.CheckConstraint(
            "visibility IN ('private','team','tenant')", name=op.f("ck_agents_visibility")
        ),
        sa.ForeignKeyConstraint(
            ["avatar_file_id"],
            ["files.id"],
            name="fk_agents_avatar",
            ondelete="SET NULL",
            use_alter=True,
        ),
        sa.ForeignKeyConstraint(
            ["draft_version_id"],
            ["agent_versions.id"],
            name="fk_agents_draft",
            initially="DEFERRED",
            deferrable=True,
            use_alter=True,
        ),
        sa.ForeignKeyConstraint(
            ["owner_team_id"],
            ["teams.id"],
            name=op.f("fk_agents_owner_team_id_teams"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id"],
            ["users.id"],
            name=op.f("fk_agents_owner_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["published_version_id"],
            ["agent_versions.id"],
            name="fk_agents_published",
            initially="DEFERRED",
            deferrable=True,
            use_alter=True,
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_agents_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_agents")),
        sa.UniqueConstraint("tenant_id", "slug", name="uq_agents_slug"),
    )
    op.create_index("ix_agents_tenant_status", "agents", ["tenant_id", "status"], unique=False)
    op.create_table(
        "api_keys",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("service_account_id", sa.UUID(), nullable=True),
        sa.Column("user_id", sa.UUID(), nullable=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("prefix", sa.Text(), nullable=False),
        sa.Column("secret_hash", sa.Text(), nullable=False),
        sa.Column("key_format", sa.Text(), server_default=sa.text("'legacy'"), nullable=False),
        sa.Column(
            "scopes",
            postgresql.ARRAY(sa.Text()),
            server_default=sa.text("'{}'::text[]"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_rotated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "(service_account_id IS NULL) <> (user_id IS NULL)", name=op.f("ck_api_keys_owner")
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_api_keys_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["service_account_id"],
            ["service_accounts.id"],
            name=op.f("fk_api_keys_service_account_id_service_accounts"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_api_keys_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_api_keys_user_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_api_keys")),
        sa.UniqueConstraint("prefix", name=op.f("uq_api_keys_prefix")),
    )
    op.create_index("ix_api_keys_tenant", "api_keys", ["tenant_id"], unique=False)
    op.create_table(
        "connector_installs",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("owner_user_id", sa.UUID(), nullable=False),
        sa.Column("slug", sa.Text(), nullable=False),
        sa.Column("connection_name", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("connection_id", sa.UUID(), nullable=True),
        sa.Column("status", sa.Text(), server_default=sa.text("'installed'"), nullable=False),
        sa.Column(
            "disabled_tools",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "config",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("last_tested_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('installed','disabled')", name=op.f("ck_connector_installs_status")
        ),
        sa.ForeignKeyConstraint(
            ["connection_id"],
            ["service_connections.id"],
            name=op.f("fk_connector_installs_connection_id_service_connections"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id"],
            ["users.id"],
            name=op.f("fk_connector_installs_owner_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_connector_installs_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_connector_installs")),
    )
    op.create_index(
        "ux_connector_installs_owner_slug",
        "connector_installs",
        ["tenant_id", "owner_user_id", "slug"],
        unique=True,
    )
    op.create_table(
        "credential_providers",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("slug", postgresql.CITEXT(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("authorize_url", sa.Text(), nullable=True),
        sa.Column("token_url", sa.Text(), nullable=True),
        sa.Column("client_id", sa.Text(), nullable=True),
        sa.Column("client_secret_ref_id", sa.UUID(), nullable=True),
        sa.Column(
            "default_scopes",
            postgresql.ARRAY(sa.Text()),
            server_default=sa.text("'{}'::text[]"),
            nullable=False,
        ),
        sa.Column("token_exchange_audience", sa.Text(), nullable=True),
        sa.Column(
            "extra",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("status", sa.Text(), server_default=sa.text("'active'"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "kind IN ('oauth2','api_key','token_exchange')",
            name=op.f("ck_credential_providers_kind"),
        ),
        sa.CheckConstraint(
            "status IN ('active','disabled')", name=op.f("ck_credential_providers_status")
        ),
        sa.ForeignKeyConstraint(
            ["client_secret_ref_id"],
            ["secret_refs.id"],
            name=op.f("fk_credential_providers_client_secret_ref_id_secret_refs"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_credential_providers_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_credential_providers")),
        sa.UniqueConstraint("tenant_id", "slug", name="uq_credential_providers_slug"),
    )
    op.create_table(
        "data_connections",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("engine", sa.Text(), nullable=False),
        sa.Column("dsn_secret_ref_id", sa.UUID(), nullable=False),
        sa.Column("identity_mode", sa.Text(), server_default=sa.text("'service'"), nullable=False),
        sa.Column(
            "allowlist",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("row_limit", sa.Integer(), server_default=sa.text("1000"), nullable=False),
        sa.Column(
            "statement_timeout_s", sa.Integer(), server_default=sa.text("30"), nullable=False
        ),
        sa.Column(
            "classification", sa.Text(), server_default=sa.text("'internal'"), nullable=False
        ),
        sa.Column("schema_notes", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'active'"), nullable=False),
        sa.Column("dsn_ciphertext", sa.LargeBinary(), nullable=True),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "classification IN ('public','internal','confidential','restricted')",
            name=op.f("ck_data_connections_classification"),
        ),
        sa.CheckConstraint(
            "engine IN ('postgres','mysql','mssql','oracle','snowflake','trino','clickhouse')",
            name=op.f("ck_data_connections_engine"),
        ),
        sa.CheckConstraint(
            "identity_mode IN ('service','per_user_mapped','passthrough')",
            name=op.f("ck_data_connections_identity_mode"),
        ),
        sa.CheckConstraint(
            "status IN ('active','disabled')", name=op.f("ck_data_connections_status")
        ),
        sa.CheckConstraint(
            "row_limit BETWEEN 1 AND 100000", name=op.f("ck_data_connections_row_limit")
        ),
        sa.CheckConstraint(
            "statement_timeout_s BETWEEN 1 AND 600",
            name=op.f("ck_data_connections_statement_timeout_s"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_data_connections_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["dsn_secret_ref_id"],
            ["secret_refs.id"],
            name=op.f("fk_data_connections_dsn_secret_ref_id_secret_refs"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_data_connections_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_data_connections")),
        sa.UniqueConstraint("tenant_id", "name", name="uq_data_connections_name"),
    )
    op.create_table(
        "guest_principals",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("email", postgresql.CITEXT(), nullable=False),
        sa.Column("display_name", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'invited'"), nullable=False),
        sa.Column("auth_method", sa.Text(), nullable=False),
        sa.Column("totp_secret_ref_id", sa.UUID(), nullable=True),
        sa.Column("federated_subject", sa.Text(), nullable=True),
        sa.Column("invited_by_user_id", sa.UUID(), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "auth_method IN ('magic_link_totp','federated')",
            name=op.f("ck_guest_principals_auth_method"),
        ),
        sa.CheckConstraint(
            "kind IN ('external','partner','other')", name=op.f("ck_guest_principals_kind")
        ),
        sa.CheckConstraint(
            "status IN ('invited','active','expired','revoked')",
            name=op.f("ck_guest_principals_status"),
        ),
        sa.ForeignKeyConstraint(
            ["invited_by_user_id"],
            ["users.id"],
            name=op.f("fk_guest_principals_invited_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_guest_principals_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["totp_secret_ref_id"],
            ["secret_refs.id"],
            name="fk_guest_totp_secret",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_guest_principals")),
        sa.UniqueConstraint("tenant_id", "email", name="uq_guest_principals_email"),
    )
    op.create_index(
        "ix_guest_principals_tenant", "guest_principals", ["tenant_id", "status"], unique=False
    )
    op.create_table(
        "installed_pack_resources",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("pack_row_id", sa.UUID(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("slug", sa.Text(), nullable=False),
        sa.Column("resource_id", sa.UUID(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["pack_row_id"],
            ["installed_packs.id"],
            name=op.f("fk_installed_pack_resources_pack_row_id_installed_packs"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_installed_pack_resources_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_installed_pack_resources")),
        sa.UniqueConstraint(
            "pack_row_id", "kind", "slug", name="uq_installed_pack_resources_identity"
        ),
    )
    op.create_index(
        "ix_installed_pack_resources_tenant",
        "installed_pack_resources",
        ["tenant_id"],
        unique=False,
    )
    op.create_table(
        "model_providers",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("base_url", sa.Text(), nullable=False),
        sa.Column("api_key_ref_id", sa.UUID(), nullable=True),
        sa.Column(
            "headers",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("timeout_s", sa.Integer(), server_default=sa.text("120"), nullable=False),
        sa.Column("max_concurrency", sa.Integer(), server_default=sa.text("64"), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'active'"), nullable=False),
        sa.Column(
            "health",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "kind IN ('openai_compatible','vllm','tei')", name=op.f("ck_model_providers_kind")
        ),
        sa.CheckConstraint(
            "status IN ('active','disabled')", name=op.f("ck_model_providers_status")
        ),
        sa.CheckConstraint(
            "timeout_s BETWEEN 1 AND 900", name=op.f("ck_model_providers_timeout_s")
        ),
        sa.ForeignKeyConstraint(
            ["api_key_ref_id"],
            ["secret_refs.id"],
            name=op.f("fk_model_providers_api_key_ref_id_secret_refs"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_model_providers_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_model_providers")),
    )
    op.create_index("ix_model_providers_tenant", "model_providers", ["tenant_id"], unique=False)
    op.create_table(
        "policy_versions",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("policy_id", sa.UUID(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("document", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("rego", sa.Text(), nullable=True),
        sa.Column("hash", sa.Text(), nullable=False),
        sa.Column(
            "test_report",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "(document IS NOT NULL) <> (rego IS NOT NULL)",
            name=op.f("ck_policy_versions_document_xor_rego"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_policy_versions_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["policy_id"],
            ["policies.id"],
            name=op.f("fk_policy_versions_policy_id_policies"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_policy_versions_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_policy_versions")),
        sa.UniqueConstraint("policy_id", "version", name="uq_policy_versions_version"),
    )
    op.create_table(
        "signoffs",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("review_item_id", sa.UUID(), nullable=False),
        sa.Column("level", sa.Integer(), nullable=False),
        sa.Column("decision", sa.Text(), nullable=False),
        sa.Column("signer_principal_type", sa.Text(), nullable=False),
        sa.Column("signer_principal_id", sa.UUID(), nullable=False),
        sa.Column("signer_role_key", sa.Text(), nullable=True),
        sa.Column("content_hash", sa.Text(), nullable=False),
        sa.Column("statement_hash", sa.Text(), nullable=False),
        sa.Column("comment", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("step_up_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("delegated_to_user_id", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "decision IN ('approve','reject','delegate')", name=op.f("ck_signoffs_decision")
        ),
        sa.CheckConstraint(
            "signer_principal_type IN ('user','guest')",
            name=op.f("ck_signoffs_signer_principal_type"),
        ),
        sa.ForeignKeyConstraint(
            ["delegated_to_user_id"],
            ["users.id"],
            name=op.f("fk_signoffs_delegated_to_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["review_item_id"],
            ["review_items.id"],
            name=op.f("fk_signoffs_review_item_id_review_items"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_signoffs_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_signoffs")),
    )
    op.create_index(
        "ix_signoffs_item", "signoffs", ["tenant_id", "review_item_id", "level"], unique=False
    )
    op.create_table(
        "skills",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("slug", postgresql.CITEXT(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("owner_user_id", sa.UUID(), nullable=True),
        sa.Column("owner_team_id", sa.UUID(), nullable=True),
        sa.Column("visibility", sa.Text(), server_default="tenant", nullable=False),
        sa.Column("status", sa.Text(), server_default="draft", nullable=False),
        sa.Column("published_version_id", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("slug ~ '^[a-z0-9][a-z0-9-]{1,62}$'", name=op.f("ck_skills_slug")),
        sa.CheckConstraint(
            "status IN ('draft','published','archived')", name=op.f("ck_skills_status")
        ),
        sa.CheckConstraint(
            "visibility IN ('private','team','tenant')", name=op.f("ck_skills_visibility")
        ),
        sa.CheckConstraint("length(description) <= 500", name=op.f("ck_skills_description_len")),
        sa.ForeignKeyConstraint(
            ["owner_team_id"],
            ["teams.id"],
            name=op.f("fk_skills_owner_team_id_teams"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id"],
            ["users.id"],
            name=op.f("fk_skills_owner_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["published_version_id"],
            ["skill_versions.id"],
            name="fk_skills_published",
            initially="DEFERRED",
            deferrable=True,
            use_alter=True,
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_skills_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_skills")),
        sa.UniqueConstraint("tenant_id", "slug", name="uq_skills_slug"),
    )
    op.create_table(
        "team_members",
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("team_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("team_role", sa.Text(), server_default=sa.text("'member'"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "team_role IN ('member','lead')", name=op.f("ck_team_members_team_role")
        ),
        sa.ForeignKeyConstraint(
            ["team_id"],
            ["teams.id"],
            name=op.f("fk_team_members_team_id_teams"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_team_members_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_team_members_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("team_id", "user_id", name=op.f("pk_team_members")),
    )
    op.create_index("ix_team_members_user", "team_members", ["tenant_id", "user_id"], unique=False)
    op.create_table(
        "tool_servers",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=True),
        sa.Column("slug", postgresql.CITEXT(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("owner_team_id", sa.UUID(), nullable=True),
        sa.Column("owner_user_id", sa.UUID(), nullable=True),
        sa.Column("status", sa.Text(), server_default=sa.text("'draft'"), nullable=False),
        sa.Column("disabled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("disabled_reason", sa.Text(), nullable=True),
        sa.Column("current_version_id", sa.UUID(), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "kind IN ('remote_mcp','openapi','sql','builtin','sandbox')",
            name=op.f("ck_tool_servers_kind"),
        ),
        sa.CheckConstraint("slug ~ '^[a-z][a-z0-9_]{1,30}$'", name=op.f("ck_tool_servers_slug")),
        sa.CheckConstraint(
            "status IN ('draft','pending_review','approved','deprecated','rejected')",
            name=op.f("ck_tool_servers_status"),
        ),
        sa.ForeignKeyConstraint(
            ["current_version_id"],
            ["tool_server_versions.id"],
            name="fk_ts_current",
            initially="DEFERRED",
            deferrable=True,
            use_alter=True,
        ),
        sa.ForeignKeyConstraint(
            ["owner_team_id"],
            ["teams.id"],
            name=op.f("fk_tool_servers_owner_team_id_teams"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id"],
            ["users.id"],
            name=op.f("fk_tool_servers_owner_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_tool_servers_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tool_servers")),
    )
    op.create_index(
        "ux_tool_servers_slug",
        "tool_servers",
        [
            sa.literal_column("coalesce(tenant_id, '00000000-0000-0000-0000-000000000000'::uuid)"),
            "slug",
        ],
        unique=True,
    )
    op.create_table(
        "webhook_deliveries",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("webhook_id", sa.UUID(), nullable=True),
        sa.Column("target_url", sa.Text(), nullable=True),
        sa.Column("outbox_event_id", sa.UUID(), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'pending'"), nullable=False),
        sa.Column("attempts", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("last_status_code", sa.Integer(), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('pending','succeeded','failed','dead')",
            name=op.f("ck_webhook_deliveries_status"),
        ),
        sa.CheckConstraint(
            "(webhook_id IS NOT NULL) <> (target_url IS NOT NULL)",
            name=op.f("ck_webhook_deliveries_target"),
        ),
        sa.ForeignKeyConstraint(
            ["outbox_event_id"],
            ["outbox_events.id"],
            name=op.f("fk_webhook_deliveries_outbox_event_id_outbox_events"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_webhook_deliveries_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["webhook_id"],
            ["outbound_webhooks.id"],
            name=op.f("fk_webhook_deliveries_webhook_id_outbound_webhooks"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_webhook_deliveries")),
        sa.UniqueConstraint("outbox_event_id", "target_url", name="uq_webhook_delivery_url"),
    )
    op.create_index(
        "ix_webhook_deliveries_tenant",
        "webhook_deliveries",
        ["tenant_id", "webhook_id", sa.literal_column("created_at DESC")],
        unique=False,
    )
    op.create_table(
        "agent_api_keys",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("agent_id", sa.UUID(), nullable=False),
        sa.Column("created_by_user_id", sa.UUID(), nullable=False),
        sa.Column("label", sa.Text(), nullable=False),
        sa.Column("prefix", sa.Text(), nullable=False),
        sa.Column("secret_hash", sa.Text(), nullable=False),
        sa.Column("scope", sa.Text(), server_default=sa.text("'agent'"), nullable=False),
        sa.Column("rate_limit_rpm", sa.Integer(), server_default=sa.text("60"), nullable=False),
        sa.Column("monthly_quota", sa.Integer(), server_default=sa.text("10000"), nullable=False),
        sa.Column("month_stamp", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("month_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rotated_from_id", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("scope IN ('agent','workspace')", name=op.f("ck_agent_api_keys_scope")),
        sa.ForeignKeyConstraint(
            ["agent_id"],
            ["agents.id"],
            name=op.f("fk_agent_api_keys_agent_id_agents"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name=op.f("fk_agent_api_keys_created_by_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_agent_api_keys_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_agent_api_keys")),
    )
    op.create_index(
        "ix_agent_api_keys_agent", "agent_api_keys", ["tenant_id", "agent_id"], unique=False
    )
    op.create_index("ux_agent_api_keys_prefix", "agent_api_keys", ["prefix"], unique=True)
    op.create_table(
        "agent_versions",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("agent_id", sa.UUID(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("state", sa.Text(), server_default=sa.text("'draft'"), nullable=False),
        sa.Column("definition", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("definition_hash", sa.Text(), nullable=False),
        sa.Column("change_note", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("published_by", sa.UUID(), nullable=True),
        sa.CheckConstraint(
            "state IN ('draft','published','superseded')", name=op.f("ck_agent_versions_state")
        ),
        sa.ForeignKeyConstraint(
            ["agent_id"],
            ["agents.id"],
            name=op.f("fk_agent_versions_agent_id_agents"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_agent_versions_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["published_by"],
            ["users.id"],
            name=op.f("fk_agent_versions_published_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_agent_versions_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_agent_versions")),
        sa.UniqueConstraint("agent_id", "version", name="uq_agent_versions_version"),
    )
    op.create_index(
        "ix_agent_versions_tenant", "agent_versions", ["tenant_id", "agent_id"], unique=False
    )
    op.create_table(
        "channel_integrations",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column(
            "config",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("secret_ref_id", sa.UUID(), nullable=True),
        sa.Column("default_agent_id", sa.UUID(), nullable=True),
        sa.Column(
            "agent_routing",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("status", sa.Text(), server_default=sa.text("'active'"), nullable=False),
        sa.Column("status_detail", sa.Text(), nullable=True),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "kind IN ('slack','teams','email','widget')", name=op.f("ck_channel_integrations_kind")
        ),
        sa.CheckConstraint(
            "status IN ('active','disabled','error')", name=op.f("ck_channel_integrations_status")
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_channel_integrations_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["default_agent_id"],
            ["agents.id"],
            name=op.f("fk_channel_integrations_default_agent_id_agents"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["secret_ref_id"],
            ["secret_refs.id"],
            name=op.f("fk_channel_integrations_secret_ref_id_secret_refs"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_channel_integrations_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_channel_integrations")),
        sa.UniqueConstraint("tenant_id", "kind", "name", name="uq_channel_integrations_kind_name"),
    )
    op.create_table(
        "credential_grants",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("provider_id", sa.UUID(), nullable=False),
        sa.Column(
            "scopes",
            postgresql.ARRAY(sa.Text()),
            server_default=sa.text("'{}'::text[]"),
            nullable=False,
        ),
        sa.Column("secret_ref_id", sa.UUID(), nullable=True),
        sa.Column(
            "access_ciphertext",
            sa.LargeBinary(),
            server_default=sa.text("'\\x'::bytea"),
            nullable=False,
        ),
        sa.Column(
            "refresh_ciphertext",
            sa.LargeBinary(),
            server_default=sa.text("'\\x'::bytea"),
            nullable=False,
        ),
        sa.Column("status", sa.Text(), server_default=sa.text("'active'"), nullable=False),
        sa.Column("external_account_label", sa.Text(), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('active','expired','revoked','error')",
            name=op.f("ck_credential_grants_status"),
        ),
        sa.ForeignKeyConstraint(
            ["provider_id"],
            ["credential_providers.id"],
            name=op.f("fk_credential_grants_provider_id_credential_providers"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["secret_ref_id"],
            ["secret_refs.id"],
            name=op.f("fk_credential_grants_secret_ref_id_secret_refs"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_credential_grants_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_credential_grants_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_credential_grants")),
        sa.UniqueConstraint("tenant_id", "user_id", "provider_id", name="uq_credential_grants"),
    )
    op.create_table(
        "eval_suites",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("agent_id", sa.UUID(), nullable=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("kind", sa.Text(), server_default=sa.text("'functional'"), nullable=False),
        sa.Column(
            "gate",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "kind IN ('functional','retrieval','safety','red_team')",
            name=op.f("ck_eval_suites_kind"),
        ),
        sa.ForeignKeyConstraint(
            ["agent_id"],
            ["agents.id"],
            name=op.f("fk_eval_suites_agent_id_agents"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_eval_suites_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_eval_suites_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_eval_suites")),
        sa.UniqueConstraint("tenant_id", "name", name="uq_eval_suites_name"),
    )
    op.create_table(
        "guest_grants",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("guest_id", sa.UUID(), nullable=False),
        sa.Column("portal", sa.Text(), nullable=False),
        sa.Column("scope", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("watermark", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "portal ~ '^[a-z][a-z0-9_]{0,40}$'", name=op.f("ck_guest_grants_portal")
        ),
        sa.ForeignKeyConstraint(
            ["guest_id"],
            ["guest_principals.id"],
            name=op.f("fk_guest_grants_guest_id_guest_principals"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_guest_grants_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_guest_grants")),
    )
    op.create_index(
        "ix_guest_grants_guest", "guest_grants", ["tenant_id", "guest_id"], unique=False
    )
    op.create_table(
        "guest_login_challenges",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("guest_id", sa.UUID(), nullable=False),
        sa.Column("token_hash", sa.Text(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["guest_id"],
            ["guest_principals.id"],
            name=op.f("fk_guest_login_challenges_guest_id_guest_principals"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_guest_login_challenges_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_guest_login_challenges")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_guest_login_challenges_token_hash")),
    )
    op.create_index(
        "ix_guest_login_challenges_guest",
        "guest_login_challenges",
        ["tenant_id", "guest_id"],
        unique=False,
    )
    op.create_table(
        "models",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=True),
        sa.Column("provider_id", sa.UUID(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("upstream_model", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column(
            "capabilities",
            postgresql.ARRAY(sa.Text()),
            server_default=sa.text("'{}'::text[]"),
            nullable=False,
        ),
        sa.Column("context_window", sa.Integer(), nullable=True),
        sa.Column("max_output_tokens", sa.Integer(), nullable=True),
        sa.Column("embedding_dimensions", sa.Integer(), nullable=True),
        sa.Column(
            "price_input_micros_per_mtok",
            sa.BigInteger(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "price_output_micros_per_mtok",
            sa.BigInteger(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column("licence", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'active'"), nullable=False),
        sa.Column(
            "request_options",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("kind IN ('chat','embedding','rerank')", name=op.f("ck_models_kind")),
        sa.CheckConstraint(
            "status IN ('active','disabled','deprecated')", name=op.f("ck_models_status")
        ),
        sa.ForeignKeyConstraint(
            ["provider_id"],
            ["model_providers.id"],
            name=op.f("fk_models_provider_id_model_providers"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_models_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_models")),
    )
    op.create_index("ix_models_tenant", "models", ["tenant_id"], unique=False)
    op.create_table(
        "oauth_states",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("provider_id", sa.UUID(), nullable=True),
        sa.Column("connection_id", sa.UUID(), nullable=True),
        sa.Column("kind", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column(
            "verifier", sa.LargeBinary(), server_default=sa.text("'\\x'::bytea"), nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["connection_id"],
            ["service_connections.id"],
            name=op.f("fk_oauth_states_connection_id_service_connections"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["provider_id"],
            ["credential_providers.id"],
            name=op.f("fk_oauth_states_provider_id_credential_providers"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_oauth_states_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_oauth_states_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_oauth_states")),
    )
    op.create_index("ix_oauth_states_tenant", "oauth_states", ["tenant_id"], unique=False)
    op.create_table(
        "skill_versions",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("skill_id", sa.UUID(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("instructions_md", sa.Text(), nullable=False),
        sa.Column(
            "assets",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "required_tools",
            postgresql.ARRAY(sa.Text()),
            server_default=sa.text("'{}'::text[]"),
            nullable=False,
        ),
        sa.Column("hash", sa.Text(), nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "length(instructions_md) <= 50000", name=op.f("ck_skill_versions_instructions_len")
        ),
        sa.CheckConstraint("version >= 0", name=op.f("ck_skill_versions_version_non_negative")),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_skill_versions_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["skill_id"],
            ["skills.id"],
            name=op.f("fk_skill_versions_skill_id_skills"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_skill_versions_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_skill_versions")),
        sa.UniqueConstraint("skill_id", "version", name="uq_skill_versions_skill_version"),
    )
    op.create_table(
        "tool_server_versions",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=True),
        sa.Column("tool_server_id", sa.UUID(), nullable=False),
        sa.Column("version", sa.Text(), nullable=False),
        sa.Column("endpoint_url", sa.Text(), nullable=True),
        sa.Column(
            "config",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("auth_mode", sa.Text(), server_default=sa.text("'none'"), nullable=False),
        sa.Column("secret_ref_id", sa.UUID(), nullable=True),
        sa.Column("credential_provider_id", sa.UUID(), nullable=True),
        sa.Column(
            "manifest",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("manifest_hash", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("review_status", sa.Text(), server_default=sa.text("'pending'"), nullable=False),
        sa.Column("review_notes", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("reviewed_by", sa.UUID(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("discovered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("discovery_error", sa.Text(), nullable=True),
        sa.Column("upstream_hash", sa.Text(), nullable=True),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "auth_mode IN ('none','static_secret','user_oauth','token_exchange','internal_jwt')",
            name=op.f("ck_tool_server_versions_auth_mode"),
        ),
        sa.CheckConstraint(
            "review_status IN ('pending','approved','rejected')",
            name=op.f("ck_tool_server_versions_review_status"),
        ),
        sa.CheckConstraint(
            "version ~ '^\\d+\\.\\d+\\.\\d+$'", name=op.f("ck_tool_server_versions_version")
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_tool_server_versions_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["credential_provider_id"],
            ["credential_providers.id"],
            name=op.f("fk_tool_server_versions_credential_provider_id_credential_providers"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["reviewed_by"],
            ["users.id"],
            name=op.f("fk_tool_server_versions_reviewed_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["secret_ref_id"],
            ["secret_refs.id"],
            name=op.f("fk_tool_server_versions_secret_ref_id_secret_refs"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_tool_server_versions_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tool_server_id"],
            ["tool_servers.id"],
            name=op.f("fk_tool_server_versions_tool_server_id_tool_servers"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tool_server_versions")),
        sa.UniqueConstraint("tool_server_id", "version", name="uq_tool_server_versions"),
    )
    op.create_index(
        "ix_tsv_tenant", "tool_server_versions", ["tenant_id", "tool_server_id"], unique=False
    )
    op.create_table(
        "tools",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=True),
        sa.Column("tool_server_id", sa.UUID(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("qualified_name", sa.Text(), nullable=False),
        sa.Column("disabled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("disabled_reason", sa.Text(), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("name ~ '^[a-z][a-z0-9_]{0,47}$'", name=op.f("ck_tools_name")),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_tools_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tool_server_id"],
            ["tool_servers.id"],
            name=op.f("fk_tools_tool_server_id_tool_servers"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tools")),
        sa.UniqueConstraint("tool_server_id", "name", name="uq_tools_name"),
    )
    op.create_index("ix_tools_tenant", "tools", ["tenant_id"], unique=False)
    op.create_table(
        "a2a_tasks",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("agent_id", sa.UUID(), nullable=False),
        sa.Column("key_id", sa.UUID(), nullable=False),
        sa.Column("conversation_id", sa.UUID(), nullable=False),
        sa.Column("run_id", sa.UUID(), nullable=True),
        sa.Column("state", sa.Text(), server_default=sa.text("'submitted'"), nullable=False),
        sa.Column("output_text", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column(
            "artifacts",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "state IN ('submitted','working','completed','failed','canceled','input-required')",
            name=op.f("ck_a2a_tasks_state"),
        ),
        sa.ForeignKeyConstraint(
            ["agent_id"],
            ["agents.id"],
            name=op.f("fk_a2a_tasks_agent_id_agents"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["key_id"],
            ["agent_api_keys.id"],
            name=op.f("fk_a2a_tasks_key_id_agent_api_keys"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_a2a_tasks_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_a2a_tasks")),
    )
    op.create_index("ix_a2a_tasks_agent", "a2a_tasks", ["tenant_id", "agent_id"], unique=False)
    op.create_table(
        "agent_api_grants",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("key_id", sa.UUID(), nullable=False),
        sa.Column("agent_id", sa.UUID(), nullable=False),
        sa.Column("conversation_id", sa.UUID(), nullable=False),
        sa.Column("run_id", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["agent_id"],
            ["agents.id"],
            name=op.f("fk_agent_api_grants_agent_id_agents"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["key_id"],
            ["agent_api_keys.id"],
            name=op.f("fk_agent_api_grants_key_id_agent_api_keys"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_agent_api_grants_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_agent_api_grants")),
    )
    op.create_index(
        "ix_agent_api_grants_run",
        "agent_api_grants",
        ["tenant_id", "key_id", "run_id"],
        unique=False,
    )
    op.create_table(
        "agent_api_idempotency",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("key_id", sa.UUID(), nullable=False),
        sa.Column("idempotency_key", sa.Text(), nullable=False),
        sa.Column("request_hash", sa.Text(), nullable=False),
        sa.Column("status_code", sa.Integer(), server_default=sa.text("200"), nullable=False),
        sa.Column(
            "response",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("run_id", sa.UUID(), nullable=True),
        sa.Column("state", sa.Text(), server_default=sa.text("'completed'"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "state IN ('in_flight','completed')", name=op.f("ck_agent_api_idempotency_state")
        ),
        sa.ForeignKeyConstraint(
            ["key_id"],
            ["agent_api_keys.id"],
            name=op.f("fk_agent_api_idempotency_key_id_agent_api_keys"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_agent_api_idempotency_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_agent_api_idempotency")),
    )
    op.create_index(
        "ux_agent_api_idempotency_key",
        "agent_api_idempotency",
        ["key_id", "idempotency_key"],
        unique=True,
    )
    op.create_table(
        "agent_version_bindings",
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("agent_version_id", sa.UUID(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column(
            "target_id",
            sa.UUID(),
            server_default=sa.text("'00000000-0000-0000-0000-000000000000'::uuid"),
            nullable=False,
        ),
        sa.Column("target_key", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.CheckConstraint(
            "kind IN ('tool','tool_server','knowledge_collection','skill','subagent','sandbox_template','model_alias')",
            name=op.f("ck_agent_version_bindings_kind"),
        ),
        sa.ForeignKeyConstraint(
            ["agent_version_id"],
            ["agent_versions.id"],
            name=op.f("fk_agent_version_bindings_agent_version_id_agent_versions"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_agent_version_bindings_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "agent_version_id",
            "kind",
            "target_id",
            "target_key",
            name=op.f("pk_agent_version_bindings"),
        ),
    )
    op.create_index(
        "ix_avb_target", "agent_version_bindings", ["tenant_id", "kind", "target_id"], unique=False
    )
    op.create_table(
        "channel_identities",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("integration_id", sa.UUID(), nullable=False),
        sa.Column("external_user_id", sa.Text(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("match_method", sa.Text(), nullable=False),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "match_method IN ('email','scim','manual_link')",
            name=op.f("ck_channel_identities_match_method"),
        ),
        sa.ForeignKeyConstraint(
            ["integration_id"],
            ["channel_integrations.id"],
            name=op.f("fk_channel_identities_integration_id_channel_integrations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_channel_identities_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_channel_identities_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_channel_identities")),
        sa.UniqueConstraint(
            "integration_id", "external_user_id", name="uq_channel_identities_external"
        ),
    )
    op.create_table(
        "conversations",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("agent_id", sa.UUID(), nullable=False),
        sa.Column("agent_version_id", sa.UUID(), nullable=True),
        sa.Column("model_alias", sa.Text(), nullable=True),
        sa.Column("channel", sa.Text(), server_default=sa.text("'web'"), nullable=False),
        sa.Column("title", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'active'"), nullable=False),
        sa.Column("pinned", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("is_preview", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("rolling_summary", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("summary_through_message_id", sa.UUID(), nullable=True),
        sa.Column(
            "plan",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "loaded_skills",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "retention_class", sa.Text(), server_default=sa.text("'standard'"), nullable=False
        ),
        sa.Column(
            "classification", sa.Text(), server_default=sa.text("'internal'"), nullable=False
        ),
        sa.Column("active_run_id", sa.UUID(), nullable=True),
        sa.Column("last_message_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "channel IN ('web','slack','teams','email','api','routine','widget','eval')",
            name=op.f("ck_conversations_channel"),
        ),
        sa.CheckConstraint(
            "classification IN ('public','internal','confidential','restricted')",
            name=op.f("ck_conversations_classification"),
        ),
        sa.CheckConstraint(
            "retention_class IN ('standard','extended','legal_hold','ephemeral')",
            name=op.f("ck_conversations_retention_class"),
        ),
        sa.CheckConstraint("status IN ('active','archived')", name=op.f("ck_conversations_status")),
        sa.ForeignKeyConstraint(
            ["active_run_id"],
            ["runs.id"],
            name="fk_conv_active_run",
            ondelete="SET NULL",
            use_alter=True,
        ),
        sa.ForeignKeyConstraint(
            ["agent_id"],
            ["agents.id"],
            name=op.f("fk_conversations_agent_id_agents"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["agent_version_id"],
            ["agent_versions.id"],
            name=op.f("fk_conversations_agent_version_id_agent_versions"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_conversations_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_conversations_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_conversations")),
    )
    op.create_index(
        "ix_conversations_agent", "conversations", ["tenant_id", "agent_id"], unique=False
    )
    op.create_index(
        "ix_conversations_caller_page",
        "conversations",
        [
            "tenant_id",
            "user_id",
            sa.literal_column("updated_at DESC"),
            sa.literal_column("id DESC"),
        ],
        unique=False,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index(
        "ix_conversations_title_trgm",
        "conversations",
        ["title"],
        unique=False,
        postgresql_using="gin",
        postgresql_ops={"title": "gin_trgm_ops"},
    )
    op.create_index(
        "ix_conversations_user",
        "conversations",
        ["tenant_id", "user_id", sa.literal_column("last_message_at DESC")],
        unique=False,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.create_table(
        "eval_cases",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("suite_id", sa.UUID(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("input", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("assertions", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "tool_mocks",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "tags",
            postgresql.ARRAY(sa.Text()),
            server_default=sa.text("'{}'::text[]"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["suite_id"],
            ["eval_suites.id"],
            name=op.f("fk_eval_cases_suite_id_eval_suites"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_eval_cases_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_eval_cases")),
    )
    op.create_index("ix_eval_cases_suite", "eval_cases", ["tenant_id", "suite_id"], unique=False)
    op.create_table(
        "eval_runs",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("suite_id", sa.UUID(), nullable=False),
        sa.Column("agent_version_id", sa.UUID(), nullable=True),
        sa.Column("model_alias_override", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), server_default=sa.text("'queued'"), nullable=False),
        sa.Column(
            "summary",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("baseline_eval_run_id", sa.UUID(), nullable=True),
        sa.Column("temporal_workflow_id", sa.Text(), nullable=False),
        sa.Column("triggered_by", sa.UUID(), nullable=True),
        sa.Column("trigger", sa.Text(), server_default=sa.text("'manual'"), nullable=False),
        sa.Column(
            "tags",
            postgresql.ARRAY(sa.Text()),
            server_default=sa.text("'{}'::text[]"),
            nullable=False,
        ),
        sa.Column("mock_all_tools", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "case_ids",
            postgresql.ARRAY(sa.UUID()),
            server_default=sa.text("'{}'::uuid[]"),
            nullable=False,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('queued','running','completed','failed','cancelled')",
            name=op.f("ck_eval_runs_status"),
        ),
        sa.CheckConstraint(
            "trigger IN ('manual','publish_gate','schedule','ci')",
            name=op.f("ck_eval_runs_trigger"),
        ),
        sa.ForeignKeyConstraint(
            ["agent_version_id"],
            ["agent_versions.id"],
            name=op.f("fk_eval_runs_agent_version_id_agent_versions"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["baseline_eval_run_id"],
            ["eval_runs.id"],
            name=op.f("fk_eval_runs_baseline_eval_run_id_eval_runs"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["suite_id"],
            ["eval_suites.id"],
            name=op.f("fk_eval_runs_suite_id_eval_suites"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_eval_runs_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["triggered_by"],
            ["users.id"],
            name=op.f("fk_eval_runs_triggered_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_eval_runs")),
    )
    op.create_index(
        "ix_eval_runs_suite",
        "eval_runs",
        ["tenant_id", "suite_id", sa.literal_column("created_at DESC")],
        unique=False,
    )
    op.create_table(
        "knowledge_collections",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("slug", postgresql.CITEXT(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("owner_team_id", sa.UUID(), nullable=True),
        sa.Column("visibility", sa.Text(), server_default=sa.text("'tenant'"), nullable=False),
        sa.Column("acl_mode", sa.Text(), server_default=sa.text("'source'"), nullable=False),
        sa.Column("sensitivity", sa.Text(), server_default=sa.text("'normal'"), nullable=False),
        sa.Column(
            "classification", sa.Text(), server_default=sa.text("'internal'"), nullable=False
        ),
        sa.Column("embedding_alias", sa.Text(), server_default=sa.text("'embed'"), nullable=False),
        sa.Column("embedding_model", sa.Text(), nullable=True),
        sa.Column("embedding_model_id", sa.UUID(), nullable=True),
        sa.Column("index_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("store_backend", sa.Text(), server_default=sa.text("'pgvector'"), nullable=False),
        sa.Column("store_collection", sa.Text(), nullable=False),
        sa.Column(
            "text_search_config", sa.Text(), server_default=sa.text("'simple'"), nullable=False
        ),
        sa.Column(
            "chunking",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.literal_column(_CHUNKING_DEFAULT),
            nullable=False,
        ),
        sa.Column(
            "stats",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "acl_mode IN ('source','collection')", name=op.f("ck_knowledge_collections_acl_mode")
        ),
        sa.CheckConstraint(
            "classification IN ('public','internal','confidential','restricted')",
            name=op.f("ck_knowledge_collections_classification"),
        ),
        sa.CheckConstraint(
            "sensitivity IN ('normal','high')", name=op.f("ck_knowledge_collections_sensitivity")
        ),
        sa.CheckConstraint(
            "store_backend IN ('pgvector','qdrant')",
            name=op.f("ck_knowledge_collections_store_backend"),
        ),
        sa.CheckConstraint(
            "text_search_config IN ('simple','english')",
            name=op.f("ck_knowledge_collections_text_search_config"),
        ),
        sa.CheckConstraint(
            "visibility IN ('private','team','tenant')",
            name=op.f("ck_knowledge_collections_visibility"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_knowledge_collections_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["embedding_model_id"],
            ["models.id"],
            name=op.f("fk_knowledge_collections_embedding_model_id_models"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["owner_team_id"],
            ["teams.id"],
            name=op.f("fk_knowledge_collections_owner_team_id_teams"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_knowledge_collections_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_knowledge_collections")),
        sa.UniqueConstraint("tenant_id", "slug", name="uq_knowledge_collections_slug"),
    )
    op.create_table(
        "memory_facts",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("scope", sa.Text(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=True),
        sa.Column("agent_id", sa.UUID(), nullable=True),
        sa.Column("team_id", sa.UUID(), nullable=True),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("category", sa.Text(), server_default=sa.text("'fact'"), nullable=False),
        sa.Column("embedding", pgvector.sqlalchemy.vector.VECTOR(dim=1024), nullable=True),
        sa.Column("embedding_model_id", sa.UUID(), nullable=True),
        sa.Column("source_kind", sa.Text(), nullable=False),
        sa.Column(
            "source_ref",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("trust_level", sa.Text(), server_default=sa.text("'high'"), nullable=False),
        sa.Column("confidence", sa.REAL(), server_default=sa.text("1.0"), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'active'"), nullable=False),
        sa.Column("superseded_by_id", sa.UUID(), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_recalled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("recall_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "(scope = 'user' AND user_id IS NOT NULL) OR (scope = 'agent' AND agent_id IS NOT NULL) OR (scope = 'team' AND team_id IS NOT NULL) OR (scope = 'agent_user' AND agent_id IS NOT NULL AND user_id IS NOT NULL) OR (scope = 'workspace')",
            name=op.f("ck_memory_facts_scope_shape"),
        ),
        sa.CheckConstraint(
            "category IN ('preference','fact','instruction','lesson','contact','glossary')",
            name=op.f("ck_memory_facts_category"),
        ),
        sa.CheckConstraint(
            "scope IN ('user','agent','team','agent_user','workspace')",
            name=op.f("ck_memory_facts_scope"),
        ),
        sa.CheckConstraint(
            "source_kind IN ('explicit','extracted','tool_output','admin','import')",
            name=op.f("ck_memory_facts_source_kind"),
        ),
        sa.CheckConstraint(
            "status IN ('active','pending_review','superseded','deleted')",
            name=op.f("ck_memory_facts_status"),
        ),
        sa.CheckConstraint(
            "trust_level IN ('high','low')", name=op.f("ck_memory_facts_trust_level")
        ),
        sa.CheckConstraint("confidence BETWEEN 0 AND 1", name=op.f("ck_memory_facts_confidence")),
        sa.CheckConstraint("length(content) <= 1000", name=op.f("ck_memory_facts_content_len")),
        sa.ForeignKeyConstraint(
            ["agent_id"],
            ["agents.id"],
            name=op.f("fk_memory_facts_agent_id_agents"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_memory_facts_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["embedding_model_id"],
            ["models.id"],
            name=op.f("fk_memory_facts_embedding_model_id_models"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["superseded_by_id"],
            ["memory_facts.id"],
            name=op.f("fk_memory_facts_superseded_by_id_memory_facts"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["team_id"],
            ["teams.id"],
            name=op.f("fk_memory_facts_team_id_teams"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_memory_facts_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_memory_facts_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_memory_facts")),
    )
    op.create_index(
        "ix_memory_agent",
        "memory_facts",
        ["tenant_id", "agent_id"],
        unique=False,
        postgresql_where=sa.text("status = 'active'"),
    )
    op.create_index(
        "ix_memory_embedding",
        "memory_facts",
        ["embedding"],
        unique=False,
        postgresql_using="hnsw",
        postgresql_with={"m": 16, "ef_construction": 64},
        postgresql_ops={"embedding": "vector_cosine_ops"},
        postgresql_where=sa.text("status = 'active'"),
    )
    op.create_index(
        "ix_memory_team",
        "memory_facts",
        ["tenant_id", "team_id"],
        unique=False,
        postgresql_where=sa.text("status = 'active'"),
    )
    op.create_index(
        "ix_memory_user",
        "memory_facts",
        ["tenant_id", "user_id"],
        unique=False,
        postgresql_where=sa.text("status = 'active'"),
    )
    op.create_table(
        "model_aliases",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=True),
        sa.Column("alias", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("primary_model_id", sa.UUID(), nullable=False),
        sa.Column(
            "fallback_model_ids",
            postgresql.ARRAY(sa.UUID()),
            server_default=sa.text("'{}'::uuid[]"),
            nullable=False,
        ),
        sa.Column(
            "traffic_split",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "default_params",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("status", sa.Text(), server_default=sa.text("'active'"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "alias ~ '^[a-z][a-z0-9_-]{1,40}$'", name=op.f("ck_model_aliases_alias")
        ),
        sa.CheckConstraint(
            "kind IN ('chat','embedding','rerank')", name=op.f("ck_model_aliases_kind")
        ),
        sa.CheckConstraint("status IN ('active','disabled')", name=op.f("ck_model_aliases_status")),
        sa.ForeignKeyConstraint(
            ["primary_model_id"],
            ["models.id"],
            name=op.f("fk_model_aliases_primary_model_id_models"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_model_aliases_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_model_aliases")),
    )
    op.create_index(
        "ux_model_aliases",
        "model_aliases",
        [
            sa.literal_column("coalesce(tenant_id, '00000000-0000-0000-0000-000000000000'::uuid)"),
            "alias",
        ],
        unique=True,
    )
    op.create_table(
        "routines",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("owner_user_id", sa.UUID(), nullable=False),
        sa.Column("run_as", sa.Text(), server_default=sa.text("'owner'"), nullable=False),
        sa.Column("service_account_id", sa.UUID(), nullable=True),
        sa.Column("agent_id", sa.UUID(), nullable=False),
        sa.Column("agent_version_id", sa.UUID(), nullable=True),
        sa.Column("instructions", sa.Text(), nullable=False),
        sa.Column("trigger_type", sa.Text(), nullable=False),
        sa.Column("trigger_config", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("event_filter", sa.Text(), nullable=True),
        sa.Column(
            "delivery",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("budget", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("max_runs_per_day", sa.Integer(), server_default=sa.text("48"), nullable=False),
        sa.Column(
            "concurrency_policy", sa.Text(), server_default=sa.text("'skip'"), nullable=False
        ),
        sa.Column("status", sa.Text(), server_default=sa.text("'active'"), nullable=False),
        sa.Column("paused_reason", sa.Text(), nullable=True),
        sa.Column("temporal_schedule_id", sa.Text(), nullable=True),
        sa.Column("webhook_path_token", sa.Text(), nullable=True),
        sa.Column("webhook_secret_ref_id", sa.UUID(), nullable=True),
        sa.Column(
            "consecutive_failures", sa.Integer(), server_default=sa.text("0"), nullable=False
        ),
        sa.Column("last_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("next_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "concurrency_policy IN ('skip','buffer_one','allow')",
            name=op.f("ck_routines_concurrency"),
        ),
        sa.CheckConstraint(
            "run_as = 'owner' OR service_account_id IS NOT NULL",
            name=op.f("ck_routines_service_account"),
        ),
        sa.CheckConstraint(
            "run_as IN ('owner','service_account')", name=op.f("ck_routines_run_as")
        ),
        sa.CheckConstraint(
            "status IN ('active','paused','needs_review','disabled')",
            name=op.f("ck_routines_status"),
        ),
        sa.CheckConstraint(
            "trigger_type IN ('schedule','webhook','channel_event','email','file_arrival','db_change','manual')",
            name=op.f("ck_routines_trigger_type"),
        ),
        sa.CheckConstraint(
            "length(instructions) <= 20000", name=op.f("ck_routines_instructions_len")
        ),
        sa.CheckConstraint(
            "max_runs_per_day BETWEEN 1 AND 10000", name=op.f("ck_routines_max_runs")
        ),
        sa.ForeignKeyConstraint(
            ["agent_id"],
            ["agents.id"],
            name=op.f("fk_routines_agent_id_agents"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["agent_version_id"],
            ["agent_versions.id"],
            name=op.f("fk_routines_agent_version_id_agent_versions"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id"],
            ["users.id"],
            name=op.f("fk_routines_owner_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["service_account_id"],
            ["service_accounts.id"],
            name=op.f("fk_routines_service_account_id_service_accounts"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_routines_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["webhook_secret_ref_id"],
            ["secret_refs.id"],
            name=op.f("fk_routines_webhook_secret_ref_id_secret_refs"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_routines")),
        sa.UniqueConstraint("webhook_path_token", name="uq_routines_webhook_token"),
    )
    op.create_index("ix_routines_owner", "routines", ["tenant_id", "owner_user_id"], unique=False)
    op.create_index("ix_routines_tenant", "routines", ["tenant_id", "status"], unique=False)
    op.create_table(
        "tool_versions",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=True),
        sa.Column("tool_id", sa.UUID(), nullable=False),
        sa.Column("tool_server_version_id", sa.UUID(), nullable=False),
        sa.Column("title", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("description_hash", sa.Text(), nullable=False),
        sa.Column("input_schema", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("output_schema", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "annotations",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("risk_class", sa.Text(), nullable=False),
        sa.Column(
            "data_classification", sa.Text(), server_default=sa.text("'internal'"), nullable=False
        ),
        sa.Column(
            "required_scopes",
            postgresql.ARRAY(sa.Text()),
            server_default=sa.text("'{}'::text[]"),
            nullable=False,
        ),
        sa.Column("timeout_s", sa.Integer(), server_default=sa.text("60"), nullable=False),
        sa.Column(
            "rate_limit_per_minute", sa.Integer(), server_default=sa.text("60"), nullable=False
        ),
        sa.Column(
            "max_result_bytes", sa.Integer(), server_default=sa.text("65536"), nullable=False
        ),
        sa.Column("idempotent", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "approval_preview",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "data_classification IN ('public','internal','confidential','restricted')",
            name=op.f("ck_tool_versions_data_classification"),
        ),
        sa.CheckConstraint(
            "risk_class IN ('R0','R1','W1','W2','W3')", name=op.f("ck_tool_versions_risk_class")
        ),
        sa.CheckConstraint("timeout_s BETWEEN 1 AND 900", name=op.f("ck_tool_versions_timeout_s")),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_tool_versions_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tool_id"],
            ["tools.id"],
            name=op.f("fk_tool_versions_tool_id_tools"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tool_server_version_id"],
            ["tool_server_versions.id"],
            name=op.f("fk_tool_versions_tool_server_version_id_tool_server_versions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tool_versions")),
        sa.UniqueConstraint("tool_id", "tool_server_version_id", name="uq_tool_versions"),
    )
    op.create_index(
        "ix_tool_versions_tenant", "tool_versions", ["tenant_id", "tool_id"], unique=False
    )
    op.create_table(
        "a2a_push_configs",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("task_id", sa.UUID(), nullable=False),
        sa.Column("key_id", sa.UUID(), nullable=False),
        sa.Column("config_id", sa.Text(), server_default=sa.text("'default'"), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("token", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["key_id"],
            ["agent_api_keys.id"],
            name=op.f("fk_a2a_push_configs_key_id_agent_api_keys"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["task_id"],
            ["a2a_tasks.id"],
            name=op.f("fk_a2a_push_configs_task_id_a2a_tasks"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_a2a_push_configs_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_a2a_push_configs")),
    )
    op.create_index(
        "ix_a2a_push_configs_task", "a2a_push_configs", ["tenant_id", "task_id"], unique=False
    )
    op.create_index(
        "uq_a2a_push_configs_task_config", "a2a_push_configs", ["task_id", "config_id"], unique=True
    )
    op.create_table(
        "channel_threads",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("integration_id", sa.UUID(), nullable=False),
        sa.Column("external_channel_id", sa.Text(), nullable=False),
        sa.Column("external_thread_id", sa.Text(), nullable=False),
        sa.Column("conversation_id", sa.UUID(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["conversations.id"],
            name=op.f("fk_channel_threads_conversation_id_conversations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["integration_id"],
            ["channel_integrations.id"],
            name=op.f("fk_channel_threads_integration_id_channel_integrations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_channel_threads_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_channel_threads")),
        sa.UniqueConstraint(
            "integration_id",
            "external_channel_id",
            "external_thread_id",
            name="uq_channel_threads_external",
        ),
    )
    op.create_table(
        "conversation_shares",
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("conversation_id", sa.UUID(), nullable=False),
        sa.Column("principal_type", sa.Text(), nullable=False),
        sa.Column("principal_id", sa.UUID(), nullable=False),
        sa.Column("permission", sa.Text(), server_default=sa.text("'view'"), nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "permission IN ('view')", name=op.f("ck_conversation_shares_permission")
        ),
        sa.CheckConstraint(
            "principal_type IN ('user','group','team')",
            name=op.f("ck_conversation_shares_principal_type"),
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["conversations.id"],
            name=op.f("fk_conversation_shares_conversation_id_conversations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_conversation_shares_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_conversation_shares_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "conversation_id", "principal_type", "principal_id", name=op.f("pk_conversation_shares")
        ),
    )
    op.create_table(
        "conversation_summaries",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("conversation_id", sa.UUID(), nullable=False),
        sa.Column("summary", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("through_message_id", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["conversations.id"],
            name=op.f("fk_conversation_summaries_conversation_id_conversations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_conversation_summaries_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_conversation_summaries")),
        sa.UniqueConstraint("conversation_id", name="uq_conversation_summaries_conversation_id"),
    )
    op.create_table(
        "knowledge_sources",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("collection_id", sa.UUID(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column(
            "config",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("secret_ref_id", sa.UUID(), nullable=True),
        sa.Column("data_connection_id", sa.UUID(), nullable=True),
        sa.Column("sync_schedule", sa.Text(), nullable=True),
        sa.Column("acl_sync_schedule", sa.Text(), nullable=True),
        sa.Column("temporal_schedule_id", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), server_default=sa.text("'active'"), nullable=False),
        sa.Column("last_sync_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_sync_status", sa.Text(), nullable=True),
        sa.Column(
            "cursor",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "kind IN ('upload','web','s3','sharepoint','confluence','google_drive','database','mcp_resource')",
            name=op.f("ck_knowledge_sources_kind"),
        ),
        sa.CheckConstraint(
            "status IN ('active','paused','error')", name=op.f("ck_knowledge_sources_status")
        ),
        sa.ForeignKeyConstraint(
            ["collection_id"],
            ["knowledge_collections.id"],
            name=op.f("fk_knowledge_sources_collection_id_knowledge_collections"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_knowledge_sources_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["data_connection_id"],
            ["data_connections.id"],
            name=op.f("fk_knowledge_sources_data_connection_id_data_connections"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["secret_ref_id"],
            ["secret_refs.id"],
            name=op.f("fk_knowledge_sources_secret_ref_id_secret_refs"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_knowledge_sources_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_knowledge_sources")),
    )
    op.create_index(
        "ix_knowledge_sources_collection",
        "knowledge_sources",
        ["tenant_id", "collection_id"],
        unique=False,
    )
    op.create_table(
        "runs",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("conversation_id", sa.UUID(), nullable=True),
        sa.Column("agent_id", sa.UUID(), nullable=False),
        sa.Column("agent_version_id", sa.UUID(), nullable=False),
        sa.Column("parent_run_id", sa.UUID(), nullable=True),
        sa.Column("root_run_id", sa.UUID(), nullable=False),
        sa.Column("depth", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("trigger", sa.Text(), nullable=False),
        sa.Column("routine_id", sa.UUID(), nullable=True),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("initiator_type", sa.Text(), nullable=False),
        sa.Column("initiator_id", sa.UUID(), nullable=True),
        sa.Column("input_message_id", sa.UUID(), nullable=True),
        sa.Column("status", sa.Text(), server_default=sa.text("'queued'"), nullable=False),
        sa.Column("temporal_workflow_id", sa.Text(), nullable=False),
        sa.Column("budget", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("callback_url", sa.Text(), nullable=True),
        sa.Column(
            "notify_on_complete", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("eval_context", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "usage",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("result_summary", sa.Text(), nullable=True),
        sa.Column("error", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("checkpoint", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("request", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("workspace_ref", sa.Text(), nullable=True),
        sa.Column("trace_id", sa.Text(), nullable=True),
        sa.Column("last_event_seq", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "initiator_type IN ('user','service_account','routine','system')",
            name=op.f("ck_runs_initiator_type"),
        ),
        sa.CheckConstraint(
            "status IN ('queued','running','waiting_approval','waiting_input','completed','failed','cancelled','budget_exceeded')",
            name=op.f("ck_runs_status"),
        ),
        sa.CheckConstraint(
            "trigger IN ('chat', 'api', 'channel', 'routine', 'subagent', 'eval', 'research')",
            name=op.f("ck_runs_trigger"),
        ),
        sa.CheckConstraint("depth BETWEEN 0 AND 3", name=op.f("ck_runs_depth")),
        sa.ForeignKeyConstraint(
            ["agent_id"], ["agents.id"], name=op.f("fk_runs_agent_id_agents"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["agent_version_id"],
            ["agent_versions.id"],
            name=op.f("fk_runs_agent_version_id_agent_versions"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["conversations.id"],
            name=op.f("fk_runs_conversation_id_conversations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["input_message_id"],
            ["messages.id"],
            name="fk_runs_input_msg",
            ondelete="SET NULL",
            use_alter=True,
        ),
        sa.ForeignKeyConstraint(
            ["parent_run_id"],
            ["runs.id"],
            name=op.f("fk_runs_parent_run_id_runs"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["routine_id"], ["routines.id"], name="fk_runs_routine", ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_runs_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_runs_user_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_runs")),
        sa.UniqueConstraint("temporal_workflow_id", name=op.f("uq_runs_temporal_workflow_id")),
    )
    op.create_index(
        "ix_runs_active",
        "runs",
        ["tenant_id", "status"],
        unique=False,
        postgresql_where=sa.text(
            "status IN ('queued','running','waiting_approval','waiting_input')"
        ),
    )
    op.create_index(
        "ix_runs_caller_page",
        "runs",
        [
            "tenant_id",
            "user_id",
            sa.literal_column("created_at DESC"),
            sa.literal_column("id DESC"),
        ],
        unique=False,
    )
    op.create_index(
        "ix_runs_conversation",
        "runs",
        ["tenant_id", "conversation_id", sa.literal_column("created_at DESC")],
        unique=False,
    )
    op.create_index("ix_runs_parent", "runs", ["parent_run_id"], unique=False)
    op.create_index(
        "ix_runs_routine",
        "runs",
        ["tenant_id", "routine_id", sa.literal_column("created_at DESC")],
        unique=False,
    )
    op.create_table(
        "standing_approvals",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("granted_by_user_id", sa.UUID(), nullable=False),
        sa.Column("agent_id", sa.UUID(), nullable=True),
        sa.Column("routine_id", sa.UUID(), nullable=True),
        sa.Column("tool_id", sa.UUID(), nullable=False),
        sa.Column(
            "argument_constraints",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("max_uses", sa.Integer(), nullable=True),
        sa.Column("uses", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "agent_id IS NOT NULL OR routine_id IS NOT NULL",
            name=op.f("ck_standing_approvals_target"),
        ),
        sa.ForeignKeyConstraint(
            ["agent_id"],
            ["agents.id"],
            name=op.f("fk_standing_approvals_agent_id_agents"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["granted_by_user_id"],
            ["users.id"],
            name=op.f("fk_standing_approvals_granted_by_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["routine_id"], ["routines.id"], name="fk_sa_routine", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_standing_approvals_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tool_id"],
            ["tools.id"],
            name=op.f("fk_standing_approvals_tool_id_tools"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_standing_approvals")),
    )
    op.create_index(
        "ix_standing_approvals_lookup",
        "standing_approvals",
        ["tenant_id", "tool_id"],
        unique=False,
        postgresql_where=sa.text("revoked_at IS NULL"),
    )
    op.create_table(
        "channel_posts",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("integration_id", sa.UUID(), nullable=True),
        sa.Column("thread_id", sa.UUID(), nullable=True),
        sa.Column("direction", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("external_message_id", sa.Text(), nullable=True),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'posted'"), nullable=False),
        sa.Column(
            "detail",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "direction IN ('inbound','outbound')", name=op.f("ck_channel_posts_direction")
        ),
        sa.CheckConstraint(
            "kind IN ('slack','teams','email','widget','webhook')",
            name=op.f("ck_channel_posts_kind"),
        ),
        sa.CheckConstraint(
            "status IN ('posted','failed','pending')", name=op.f("ck_channel_posts_status")
        ),
        sa.ForeignKeyConstraint(
            ["integration_id"],
            ["channel_integrations.id"],
            name=op.f("fk_channel_posts_integration_id_channel_integrations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_channel_posts_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["thread_id"],
            ["channel_threads.id"],
            name=op.f("fk_channel_posts_thread_id_channel_threads"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_channel_posts")),
    )
    op.create_index(
        "ix_channel_posts_tenant", "channel_posts", ["tenant_id", "created_at"], unique=False
    )
    op.create_table(
        "eval_results",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("eval_run_id", sa.UUID(), nullable=False),
        sa.Column("case_id", sa.UUID(), nullable=False),
        sa.Column("run_id", sa.UUID(), nullable=True),
        sa.Column("passed", sa.Boolean(), nullable=False),
        sa.Column(
            "scores",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("output_text", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("cost_micros", sa.BigInteger(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["case_id"],
            ["eval_cases.id"],
            name=op.f("fk_eval_results_case_id_eval_cases"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["eval_run_id"],
            ["eval_runs.id"],
            name=op.f("fk_eval_results_eval_run_id_eval_runs"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["run_id"], ["runs.id"], name=op.f("fk_eval_results_run_id_runs"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_eval_results_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_eval_results")),
        sa.UniqueConstraint("eval_run_id", "case_id", name="uq_eval_results_case"),
    )
    op.create_table(
        "files",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("owner_user_id", sa.UUID(), nullable=True),
        sa.Column("conversation_id", sa.UUID(), nullable=True),
        sa.Column("run_id", sa.UUID(), nullable=True),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("mime_type", sa.Text(), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), server_default=sa.text("0"), nullable=False),
        sa.Column("sha256", sa.Text(), nullable=True),
        sa.Column("object_key", sa.Text(), nullable=False),
        sa.Column(
            "classification", sa.Text(), server_default=sa.text("'internal'"), nullable=False
        ),
        sa.Column("status", sa.Text(), server_default=sa.text("'pending_upload'"), nullable=False),
        sa.Column("scan_status", sa.Text(), server_default=sa.text("'pending'"), nullable=False),
        sa.Column(
            "preview",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("retention_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "classification IN ('public','internal','confidential','restricted')",
            name=op.f("ck_files_classification"),
        ),
        sa.CheckConstraint(
            "kind IN ('upload','artifact','tool_result','sandbox_snapshot','knowledge_raw','knowledge_parsed','skill_asset','avatar','export','openapi_spec','eval_dataset','event_payload')",
            name=op.f("ck_files_kind"),
        ),
        sa.CheckConstraint(
            "scan_status IN ('pending','clean','infected','skipped','error')",
            name=op.f("ck_files_scan_status"),
        ),
        sa.CheckConstraint(
            "status IN ('pending_upload','ready','quarantined','deleted')",
            name=op.f("ck_files_status"),
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["conversations.id"],
            name=op.f("fk_files_conversation_id_conversations"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id"],
            ["users.id"],
            name=op.f("fk_files_owner_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["run_id"], ["runs.id"], name=op.f("fk_files_run_id_runs"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_files_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_files")),
        sa.UniqueConstraint("object_key", name=op.f("uq_files_object_key")),
    )
    op.create_index(
        "ix_files_conversation", "files", ["tenant_id", "conversation_id"], unique=False
    )
    op.create_index(
        "ix_files_owner",
        "files",
        ["tenant_id", "owner_user_id", sa.literal_column("created_at DESC")],
        unique=False,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index(
        "ix_files_retention",
        "files",
        ["retention_until"],
        unique=False,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index(
        "uq_files_durable_sha",
        "files",
        ["tenant_id", "sha256"],
        unique=True,
        postgresql_where=sa.text(
            "deleted_at IS NULL AND retention_until IS NULL AND sha256 IS NOT NULL AND kind = 'upload'"
        ),
    )
    op.create_table(
        "human_questions",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("run_id", sa.UUID(), nullable=False),
        sa.Column("requested_by_user_id", sa.UUID(), nullable=False),
        sa.Column("assignee_user_id", sa.UUID(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column(
            "options",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("answer", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), server_default=sa.text("'pending'"), nullable=False),
        sa.Column("call_id", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("answered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("kind IN ('question','approval')", name=op.f("ck_human_questions_kind")),
        sa.CheckConstraint(
            "status IN ('pending','answered','cancelled')", name=op.f("ck_human_questions_status")
        ),
        sa.ForeignKeyConstraint(
            ["assignee_user_id"],
            ["users.id"],
            name=op.f("fk_human_questions_assignee_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["requested_by_user_id"],
            ["users.id"],
            name=op.f("fk_human_questions_requested_by_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["run_id"], ["runs.id"], name=op.f("fk_human_questions_run_id_runs"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_human_questions_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_human_questions")),
    )
    op.create_index(
        "ix_human_questions_assignee",
        "human_questions",
        ["tenant_id", "assignee_user_id", "status"],
        unique=False,
    )
    op.create_table(
        "ingestion_jobs",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("source_id", sa.UUID(), nullable=True),
        sa.Column("collection_id", sa.UUID(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'queued'"), nullable=False),
        sa.Column("temporal_workflow_id", sa.Text(), nullable=False),
        sa.Column(
            "stats",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("triggered_by", sa.Text(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "kind IN ('full_sync','incremental_sync','acl_sync','reindex','single_document')",
            name=op.f("ck_ingestion_jobs_kind"),
        ),
        sa.CheckConstraint(
            "status IN ('queued','running','succeeded','partially_failed','failed','cancelled')",
            name=op.f("ck_ingestion_jobs_status"),
        ),
        sa.CheckConstraint(
            "triggered_by IN ('schedule','manual','webhook','upload','system')",
            name=op.f("ck_ingestion_jobs_triggered_by"),
        ),
        sa.ForeignKeyConstraint(
            ["collection_id"],
            ["knowledge_collections.id"],
            name=op.f("fk_ingestion_jobs_collection_id_knowledge_collections"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["knowledge_sources.id"],
            name=op.f("fk_ingestion_jobs_source_id_knowledge_sources"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_ingestion_jobs_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ingestion_jobs")),
    )
    op.create_index(
        "ix_ingestion_jobs_source",
        "ingestion_jobs",
        ["tenant_id", "source_id", sa.literal_column("created_at DESC")],
        unique=False,
    )
    op.create_table(
        "job_progress",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("run_id", sa.UUID(), nullable=True),
        sa.Column("conversation_id", sa.UUID(), nullable=True),
        sa.Column("tool_name", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("label", sa.Text(), nullable=False),
        sa.Column("completed", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("total", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'running'"), nullable=False),
        sa.Column("detail", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "kind IN ('ocr','pdf','query','workspace')", name=op.f("ck_job_progress_kind")
        ),
        sa.CheckConstraint(
            "status IN ('running','completed','interrupted','failed')",
            name=op.f("ck_job_progress_status"),
        ),
        sa.ForeignKeyConstraint(
            ["run_id"], ["runs.id"], name=op.f("fk_job_progress_run_id_runs"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_job_progress_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_job_progress")),
    )
    op.create_index(
        "ix_job_progress_conversation",
        "job_progress",
        ["tenant_id", "conversation_id"],
        unique=False,
    )
    op.create_table(
        "messages",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("conversation_id", sa.UUID(), nullable=False),
        sa.Column("run_id", sa.UUID(), nullable=True),
        sa.Column("parent_message_id", sa.UUID(), nullable=True),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'completed'"), nullable=False),
        sa.Column("is_active_branch", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("scope", sa.Text(), server_default=sa.text("'conversation'"), nullable=False),
        sa.Column("model_alias", sa.Text(), nullable=True),
        sa.Column("model_id", sa.UUID(), nullable=True),
        sa.Column("answered_model", sa.Text(), nullable=True),
        sa.Column("tool_calls", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("tokens_in", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("tokens_out", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("author_user_id", sa.UUID(), nullable=True),
        sa.Column("external_ref", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "role IN ('user','assistant','tool','system')", name=op.f("ck_messages_role")
        ),
        sa.CheckConstraint("scope IN ('conversation','run')", name=op.f("ck_messages_scope")),
        sa.CheckConstraint(
            "status IN ('streaming','completed','failed','cancelled')",
            name=op.f("ck_messages_status"),
        ),
        sa.ForeignKeyConstraint(
            ["author_user_id"],
            ["users.id"],
            name=op.f("fk_messages_author_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["conversations.id"],
            name=op.f("fk_messages_conversation_id_conversations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["model_id"],
            ["models.id"],
            name=op.f("fk_messages_model_id_models"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["parent_message_id"],
            ["messages.id"],
            name=op.f("fk_messages_parent_message_id_messages"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["run_id"], ["runs.id"], name=op.f("fk_messages_run_id_runs"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_messages_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_messages")),
    )
    op.create_index(
        "ix_messages_conversation",
        "messages",
        ["tenant_id", "conversation_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_messages_fts",
        "messages",
        [sa.literal_column("to_tsvector('simple', content::text)")],
        unique=False,
        postgresql_using="gin",
    )
    op.create_index("ix_messages_run", "messages", ["run_id"], unique=False)
    op.create_table(
        "run_events",
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("run_id", sa.UUID(), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("type", sa.Text(), nullable=False),
        sa.Column("data", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["run_id"], ["runs.id"], name=op.f("fk_run_events_run_id_runs"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_run_events_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("run_id", "seq", name=op.f("pk_run_events")),
    )
    op.create_index("ix_run_events_tenant", "run_events", ["tenant_id", "run_id"], unique=False)
    op.create_table(
        "run_steps",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("run_id", sa.UUID(), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("model_alias", sa.Text(), nullable=True),
        sa.Column("model_id", sa.UUID(), nullable=True),
        sa.Column("tokens_in", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("tokens_out", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("cached_tokens", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column(
            "detail",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "kind IN ('model_call','tool_batch','compaction','delegation','approval_wait','memory_recall','finalize')",
            name=op.f("ck_run_steps_kind"),
        ),
        sa.CheckConstraint(
            "status IN ('running','succeeded','failed','skipped','cancelled')",
            name=op.f("ck_run_steps_status"),
        ),
        sa.ForeignKeyConstraint(
            ["model_id"],
            ["models.id"],
            name=op.f("fk_run_steps_model_id_models"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["run_id"], ["runs.id"], name=op.f("fk_run_steps_run_id_runs"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_run_steps_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_run_steps")),
        sa.UniqueConstraint("run_id", "seq", name="uq_run_steps_seq"),
    )
    op.create_index("ix_run_steps_tenant", "run_steps", ["tenant_id", "run_id"], unique=False)
    op.create_table(
        "workspace_files",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("run_id", sa.UUID(), nullable=False),
        sa.Column("path", sa.Text(), nullable=False),
        sa.Column("body", sa.LargeBinary(), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["run_id"], ["runs.id"], name=op.f("fk_workspace_files_run_id_runs"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_workspace_files_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_workspace_files")),
    )
    op.create_index(
        "ix_workspace_files_run", "workspace_files", ["tenant_id", "run_id"], unique=False
    )
    op.create_index(
        "uq_workspace_files_run_path", "workspace_files", ["run_id", "path"], unique=True
    )
    op.create_table(
        "documents",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("collection_id", sa.UUID(), nullable=True),
        sa.Column("source_id", sa.UUID(), nullable=True),
        sa.Column("external_id", sa.Text(), nullable=False),
        sa.Column("uri", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("mime_type", sa.Text(), nullable=False),
        sa.Column("version_hash", sa.Text(), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), server_default=sa.text("0"), nullable=False),
        sa.Column("language", sa.Text(), nullable=True),
        sa.Column(
            "classification", sa.Text(), server_default=sa.text("'internal'"), nullable=False
        ),
        sa.Column(
            "acl_principals",
            postgresql.ARRAY(sa.Text()),
            server_default=sa.text("'{}'::text[]"),
            nullable=False,
        ),
        sa.Column("acl_hash", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("raw_file_id", sa.UUID(), nullable=True),
        sa.Column("filename", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("content_hash", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("object_key", sa.Text(), nullable=True),
        sa.Column("owner_user_id", sa.UUID(), nullable=True),
        sa.Column("page_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "passages",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "tables",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "outline",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("source", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("source_ref", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("error_code", sa.Text(), nullable=True),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("parsed_file_id", sa.UUID(), nullable=True),
        sa.Column("summary", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'pending'"), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("source_modified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("indexed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "classification IN ('public','internal','confidential','restricted')",
            name=op.f("ck_documents_classification"),
        ),
        sa.CheckConstraint(
            "source IN ('', 'upload', 'workspace', 'connection')", name=op.f("ck_documents_source")
        ),
        sa.CheckConstraint(
            "status IN ('pending','parsing','embedding','indexed','failed','deleted')",
            name=op.f("ck_documents_status"),
        ),
        sa.ForeignKeyConstraint(
            ["collection_id"],
            ["knowledge_collections.id"],
            name=op.f("fk_documents_collection_id_knowledge_collections"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id"],
            ["users.id"],
            name=op.f("fk_documents_owner_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["parsed_file_id"], ["files.id"], name="fk_documents_parsed", ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["raw_file_id"], ["files.id"], name="fk_documents_raw", ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["knowledge_sources.id"],
            name=op.f("fk_documents_source_id_knowledge_sources"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_documents_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_documents")),
        sa.UniqueConstraint("source_id", "external_id", name="uq_documents_source_external"),
    )
    op.create_index(
        "ix_documents_collection",
        "documents",
        ["tenant_id", "collection_id", "status"],
        unique=False,
    )
    op.create_index(
        "ix_documents_title_trgm",
        "documents",
        ["title"],
        unique=False,
        postgresql_using="gin",
        postgresql_ops={"title": "gin_trgm_ops"},
    )
    op.create_index(
        "uq_documents_content_hash",
        "documents",
        ["tenant_id", "content_hash"],
        unique=True,
        postgresql_where=sa.text("content_hash <> ''"),
    )
    op.create_table(
        "message_feedback",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("message_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("rating", sa.Text(), nullable=False),
        sa.Column(
            "reasons",
            postgresql.ARRAY(sa.Text()),
            server_default=sa.text("'{}'::text[]"),
            nullable=False,
        ),
        sa.Column("comment", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("rating IN ('up','down')", name=op.f("ck_message_feedback_rating")),
        sa.ForeignKeyConstraint(
            ["message_id"],
            ["messages.id"],
            name=op.f("fk_message_feedback_message_id_messages"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_message_feedback_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_message_feedback_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_message_feedback")),
        sa.UniqueConstraint("message_id", "user_id", name="uq_message_feedback_user"),
    )
    op.create_table(
        "routine_events",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("routine_id", sa.UUID(), nullable=False),
        sa.Column("idempotency_key", sa.Text(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("envelope", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("payload_file_id", sa.UUID(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column(
            "detail",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("run_id", sa.UUID(), nullable=True),
        sa.Column(
            "received_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "source IN ('schedule','webhook','slack','teams','email','s3','db','manual')",
            name=op.f("ck_routine_events_source"),
        ),
        sa.CheckConstraint(
            "status IN ('accepted','duplicate','filtered','rate_limited','skipped_concurrency','started','failed')",
            name=op.f("ck_routine_events_status"),
        ),
        sa.ForeignKeyConstraint(
            ["payload_file_id"],
            ["files.id"],
            name=op.f("fk_routine_events_payload_file_id_files"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["routine_id"],
            ["routines.id"],
            name=op.f("fk_routine_events_routine_id_routines"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["run_id"], ["runs.id"], name=op.f("fk_routine_events_run_id_runs"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_routine_events_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_routine_events")),
        sa.UniqueConstraint("routine_id", "idempotency_key", name="uq_routine_events_idempotency"),
    )
    op.create_index(
        "ix_routine_events_routine",
        "routine_events",
        ["tenant_id", "routine_id", sa.literal_column("received_at DESC")],
        unique=False,
    )
    op.create_table(
        "sandboxes",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("template_id", sa.UUID(), nullable=False),
        sa.Column("scope", sa.Text(), nullable=False),
        sa.Column("scope_key", sa.Text(), nullable=False),
        sa.Column("conversation_id", sa.UUID(), nullable=True),
        sa.Column("agent_id", sa.UUID(), nullable=True),
        sa.Column("user_id", sa.UUID(), nullable=True),
        sa.Column("status", sa.Text(), server_default=sa.text("'pending'"), nullable=False),
        sa.Column("driver", sa.Text(), nullable=False),
        sa.Column("driver_ref", sa.Text(), nullable=True),
        sa.Column("endpoint_url", sa.Text(), nullable=True),
        sa.Column("auth_token_hash", sa.Text(), nullable=True),
        sa.Column("workspace_volume", sa.Text(), nullable=True),
        sa.Column("snapshot_file_id", sa.UUID(), nullable=True),
        sa.Column("cpu_seconds", sa.BigInteger(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "last_active_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("terminated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("driver IN ('docker')", name=op.f("ck_sandboxes_driver")),
        sa.CheckConstraint(
            "scope IN ('conversation','agent_user','agent')", name=op.f("ck_sandboxes_scope")
        ),
        sa.CheckConstraint(
            "status IN ('pending','starting','ready','suspending','suspended','resuming','terminating','terminated','failed')",
            name=op.f("ck_sandboxes_status"),
        ),
        sa.ForeignKeyConstraint(
            ["agent_id"],
            ["agents.id"],
            name=op.f("fk_sandboxes_agent_id_agents"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["conversations.id"],
            name=op.f("fk_sandboxes_conversation_id_conversations"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["snapshot_file_id"], ["files.id"], name="fk_sandboxes_snapshot", ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["template_id"],
            ["sandbox_templates.id"],
            name=op.f("fk_sandboxes_template_id_sandbox_templates"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_sandboxes_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_sandboxes_user_id_users"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sandboxes")),
    )
    op.create_index("ix_sandboxes_idle", "sandboxes", ["status", "last_active_at"], unique=False)
    op.create_index(
        "ux_sandboxes_live_scope",
        "sandboxes",
        ["tenant_id", "scope_key"],
        unique=True,
        postgresql_where=sa.text("status NOT IN ('terminated','failed')"),
    )
    op.create_table(
        "tool_calls",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("run_id", sa.UUID(), nullable=False),
        sa.Column("run_step_id", sa.UUID(), nullable=True),
        sa.Column("message_id", sa.UUID(), nullable=True),
        sa.Column("tool_id", sa.UUID(), nullable=True),
        sa.Column("tool_version_id", sa.UUID(), nullable=True),
        sa.Column("qualified_name", sa.Text(), nullable=False),
        sa.Column("model_call_id", sa.Text(), nullable=False),
        sa.Column("arguments_redacted", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("args_hash", sa.Text(), nullable=False),
        sa.Column("risk_class", sa.Text(), nullable=False),
        sa.Column("policy_decision", sa.Text(), nullable=True),
        sa.Column(
            "policy_reasons",
            postgresql.ARRAY(sa.Text()),
            server_default=sa.text("'{}'::text[]"),
            nullable=False,
        ),
        sa.Column("approval_id", sa.UUID(), nullable=True),
        sa.Column("status", sa.Text(), server_default=sa.text("'pending'"), nullable=False),
        sa.Column("idempotency_key", sa.Text(), nullable=False),
        sa.Column("result_preview", sa.Text(), nullable=True),
        sa.Column("retrieval", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("result_file_id", sa.UUID(), nullable=True),
        sa.Column("is_error", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("error", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "policy_decision IN ('allow','deny','require_approval')",
            name=op.f("ck_tool_calls_policy_decision"),
        ),
        sa.CheckConstraint(
            "status IN ('pending','awaiting_approval','running','succeeded','failed','denied','rejected','expired','cancelled')",
            name=op.f("ck_tool_calls_status"),
        ),
        sa.ForeignKeyConstraint(
            ["approval_id"],
            ["approvals.id"],
            name="fk_tool_calls_approval",
            ondelete="SET NULL",
            use_alter=True,
        ),
        sa.ForeignKeyConstraint(
            ["message_id"],
            ["messages.id"],
            name=op.f("fk_tool_calls_message_id_messages"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["result_file_id"],
            ["files.id"],
            name="fk_tool_calls_result",
            ondelete="SET NULL",
            use_alter=True,
        ),
        sa.ForeignKeyConstraint(
            ["run_id"], ["runs.id"], name=op.f("fk_tool_calls_run_id_runs"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["run_step_id"],
            ["run_steps.id"],
            name=op.f("fk_tool_calls_run_step_id_run_steps"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_tool_calls_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tool_id"], ["tools.id"], name=op.f("fk_tool_calls_tool_id_tools"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["tool_version_id"],
            ["tool_versions.id"],
            name=op.f("fk_tool_calls_tool_version_id_tool_versions"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tool_calls")),
        sa.UniqueConstraint("tenant_id", "idempotency_key", name="uq_tool_calls_idempotency"),
    )
    op.create_index("ix_tool_calls_run", "tool_calls", ["tenant_id", "run_id"], unique=False)
    op.create_index(
        "ix_tool_calls_tool", "tool_calls", ["tenant_id", "tool_id", "created_at"], unique=False
    )
    op.create_table(
        "approvals",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("tool_call_id", sa.UUID(), nullable=True),
        sa.Column("run_id", sa.UUID(), nullable=True),
        sa.Column("requested_for_user_id", sa.UUID(), nullable=False),
        sa.Column("agent_id", sa.UUID(), nullable=True),
        sa.Column("qualified_name", sa.Text(), nullable=False),
        sa.Column("risk_class", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'pending'"), nullable=False),
        sa.Column("args_hash", sa.Text(), nullable=False),
        sa.Column(
            "arguments",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "preview",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("justification", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column(
            "approver_rule",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("required_approvals", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column(
            "step_up_required", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column(
            "policy_reasons",
            postgresql.ARRAY(sa.Text()),
            server_default=sa.text("'{}'::text[]"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('pending','approved','rejected','expired','cancelled')",
            name=op.f("ck_approvals_status"),
        ),
        sa.CheckConstraint(
            "required_approvals BETWEEN 1 AND 5", name=op.f("ck_approvals_required_approvals")
        ),
        sa.ForeignKeyConstraint(
            ["agent_id"],
            ["agents.id"],
            name=op.f("fk_approvals_agent_id_agents"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["requested_for_user_id"],
            ["users.id"],
            name=op.f("fk_approvals_requested_for_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["run_id"], ["runs.id"], name=op.f("fk_approvals_run_id_runs"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_approvals_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tool_call_id"],
            ["tool_calls.id"],
            name=op.f("fk_approvals_tool_call_id_tool_calls"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_approvals")),
        sa.UniqueConstraint("tool_call_id", name="uq_approvals_tool_call_id"),
    )
    op.create_index(
        "ix_approvals_pending",
        "approvals",
        ["tenant_id", "status", "expires_at"],
        unique=False,
        postgresql_where=sa.text("status = 'pending'"),
    )
    op.create_index("ix_approvals_run", "approvals", ["run_id"], unique=False)
    op.create_table(
        "document_checks",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("document_id", sa.UUID(), nullable=False),
        sa.Column("standard_document_id", sa.UUID(), nullable=True),
        sa.Column("label", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column(
            "rows",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_document_checks_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            name=op.f("fk_document_checks_document_id_documents"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["standard_document_id"],
            ["documents.id"],
            name=op.f("fk_document_checks_standard_document_id_documents"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_document_checks_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_document_checks")),
    )
    op.create_index(
        "ix_document_checks_document", "document_checks", ["tenant_id", "document_id"], unique=False
    )
    op.create_table(
        "document_chunks",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("document_id", sa.UUID(), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("context_prefix", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column(
            "heading_path",
            postgresql.ARRAY(sa.Text()),
            server_default=sa.text("'{}'::text[]"),
            nullable=False,
        ),
        sa.Column("page_from", sa.Integer(), nullable=True),
        sa.Column("page_to", sa.Integer(), nullable=True),
        sa.Column("token_count", sa.Integer(), nullable=False),
        sa.Column("index_version", sa.Integer(), nullable=False),
        sa.Column("embedding_model_id", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            name=op.f("fk_document_chunks_document_id_documents"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["embedding_model_id"],
            ["models.id"],
            name=op.f("fk_document_chunks_embedding_model_id_models"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_document_chunks_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_document_chunks")),
        sa.UniqueConstraint(
            "document_id", "ordinal", "index_version", name="uq_document_chunks_ordinal"
        ),
    )
    op.create_index(
        "ix_document_chunks_doc", "document_chunks", ["tenant_id", "document_id"], unique=False
    )
    op.create_table(
        "document_comparisons",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("left_id", sa.UUID(), nullable=False),
        sa.Column("right_id", sa.UUID(), nullable=False),
        sa.Column(
            "changes",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_document_comparisons_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["left_id"],
            ["documents.id"],
            name=op.f("fk_document_comparisons_left_id_documents"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["right_id"],
            ["documents.id"],
            name=op.f("fk_document_comparisons_right_id_documents"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_document_comparisons_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_document_comparisons")),
    )
    op.create_table(
        "document_revisions",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("document_id", sa.UUID(), nullable=False),
        sa.Column("file_id", sa.UUID(), nullable=True),
        sa.Column("version_hash", sa.Text(), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "captured_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            name=op.f("fk_document_revisions_document_id_documents"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["file_id"],
            ["files.id"],
            name=op.f("fk_document_revisions_file_id_files"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_document_revisions_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_document_revisions")),
    )
    op.create_index(
        "ix_document_revisions_document",
        "document_revisions",
        ["tenant_id", "document_id", sa.literal_column("captured_at DESC")],
        unique=False,
    )
    op.create_table(
        "document_rewrites",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("document_id", sa.UUID(), nullable=False),
        sa.Column("anchor", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column(
            "passage_anchors",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("instruction", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("original", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("proposed", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column(
            "hunks",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("status", sa.Text(), server_default=sa.text("'proposed'"), nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('proposed','accepted','rejected')", name=op.f("ck_document_rewrites_status")
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_document_rewrites_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            name=op.f("fk_document_rewrites_document_id_documents"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_document_rewrites_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_document_rewrites")),
    )
    op.create_table(
        "judgements",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("document_id", sa.UUID(), nullable=False),
        sa.Column("rule_set_id", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("rule_set_version", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("item_id", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("verdict", sa.Text(), nullable=False),
        sa.Column("passage_id", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("quote", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("model_id", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("prompt_hash", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "verdict IN ('supported','not_supported','not_judged','failed')",
            name=op.f("ck_judgements_verdict"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_judgements_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            name=op.f("fk_judgements_document_id_documents"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_judgements_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_judgements")),
    )
    op.create_index(
        "ix_judgements_document", "judgements", ["tenant_id", "document_id"], unique=False
    )
    op.create_table(
        "rule_sets",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("set_id", sa.Text(), nullable=False),
        sa.Column("version", sa.Text(), nullable=False),
        sa.Column(
            "items",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("source_file_id", sa.UUID(), nullable=True),
        sa.Column("sha256", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_rule_sets_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["source_file_id"],
            ["documents.id"],
            name=op.f("fk_rule_sets_source_file_id_documents"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_rule_sets_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_rule_sets")),
        sa.UniqueConstraint("tenant_id", "set_id", "version", name="uq_rule_sets_version"),
    )
    op.create_index("ix_rule_sets_tenant", "rule_sets", ["tenant_id", "set_id"], unique=False)
    op.create_table(
        "approval_decisions",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("approval_id", sa.UUID(), nullable=False),
        sa.Column("approver_user_id", sa.UUID(), nullable=False),
        sa.Column("decision", sa.Text(), nullable=False),
        sa.Column("args_hash", sa.Text(), nullable=False),
        sa.Column("comment", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column(
            "step_up_verified", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("channel", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "channel IN ('web','slack','teams','email','api')",
            name=op.f("ck_approval_decisions_channel"),
        ),
        sa.CheckConstraint(
            "decision IN ('approve','reject')", name=op.f("ck_approval_decisions_decision")
        ),
        sa.ForeignKeyConstraint(
            ["approval_id"],
            ["approvals.id"],
            name=op.f("fk_approval_decisions_approval_id_approvals"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["approver_user_id"],
            ["users.id"],
            name=op.f("fk_approval_decisions_approver_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_approval_decisions_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_approval_decisions")),
        sa.UniqueConstraint(
            "approval_id", "approver_user_id", name="uq_approval_decisions_approver"
        ),
    )
    op.create_table(
        "chunk_embeddings",
        sa.Column("chunk_id", sa.UUID(), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("collection_id", sa.UUID(), nullable=False),
        sa.Column("document_id", sa.UUID(), nullable=False),
        sa.Column("source_id", sa.UUID(), nullable=False),
        sa.Column("index_version", sa.Integer(), nullable=False),
        sa.Column("acl", sa.ARRAY(sa.Text()), nullable=False),
        sa.Column("classification", sa.Text(), nullable=False),
        sa.Column("dims", sa.SmallInteger(), nullable=False),
        sa.Column("embedding", pgvector.sqlalchemy.halfvec.HALFVEC(), nullable=False),
        sa.Column(
            "text_search_config",
            postgresql.REGCONFIG(),
            server_default=sa.text("'simple'"),
            nullable=False,
        ),
        sa.Column("lexical_text", sa.Text(), nullable=False),
        sa.Column(
            "tsv",
            postgresql.TSVECTOR(),
            sa.Computed("to_tsvector(text_search_config, lexical_text)", persisted=True),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "classification IN ('public','internal','confidential','restricted')",
            name=op.f("ck_chunk_embeddings_classification"),
        ),
        sa.CheckConstraint(
            "dims IN (384, 768, 1024, 1536, 3072)", name=op.f("ck_chunk_embeddings_dims")
        ),
        sa.CheckConstraint(
            "vector_dims(embedding) = dims", name=op.f("ck_chunk_embeddings_vector_dims")
        ),
        sa.ForeignKeyConstraint(
            ["chunk_id"],
            ["document_chunks.id"],
            name=op.f("fk_chunk_embeddings_chunk_id_document_chunks"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["collection_id"],
            ["knowledge_collections.id"],
            name=op.f("fk_chunk_embeddings_collection_id_knowledge_collections"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            name=op.f("fk_chunk_embeddings_document_id_documents"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_chunk_embeddings_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("chunk_id", name=op.f("pk_chunk_embeddings")),
    )
    op.create_index(
        "ix_chunk_emb_acl", "chunk_embeddings", ["acl"], unique=False, postgresql_using="gin"
    )
    op.create_index("ix_chunk_emb_document", "chunk_embeddings", ["document_id"], unique=False)
    op.create_index(
        "ix_chunk_emb_hnsw_1024",
        "chunk_embeddings",
        [sa.literal_column("(embedding::halfvec(1024))")],
        unique=False,
        postgresql_using="hnsw",
        postgresql_ops={"(embedding::halfvec(1024))": "halfvec_cosine_ops"},
        postgresql_where=sa.text("dims = 1024"),
        postgresql_with={"m": 16, "ef_construction": 64},
    )
    op.create_index(
        "ix_chunk_emb_hnsw_1536",
        "chunk_embeddings",
        [sa.literal_column("(embedding::halfvec(1536))")],
        unique=False,
        postgresql_using="hnsw",
        postgresql_ops={"(embedding::halfvec(1536))": "halfvec_cosine_ops"},
        postgresql_where=sa.text("dims = 1536"),
        postgresql_with={"m": 16, "ef_construction": 64},
    )
    op.create_index(
        "ix_chunk_emb_hnsw_3072",
        "chunk_embeddings",
        [sa.literal_column("(embedding::halfvec(3072))")],
        unique=False,
        postgresql_using="hnsw",
        postgresql_ops={"(embedding::halfvec(3072))": "halfvec_cosine_ops"},
        postgresql_where=sa.text("dims = 3072"),
        postgresql_with={"m": 16, "ef_construction": 64},
    )
    op.create_index(
        "ix_chunk_emb_hnsw_384",
        "chunk_embeddings",
        [sa.literal_column("(embedding::halfvec(384))")],
        unique=False,
        postgresql_using="hnsw",
        postgresql_ops={"(embedding::halfvec(384))": "halfvec_cosine_ops"},
        postgresql_where=sa.text("dims = 384"),
        postgresql_with={"m": 16, "ef_construction": 64},
    )
    op.create_index(
        "ix_chunk_emb_hnsw_768",
        "chunk_embeddings",
        [sa.literal_column("(embedding::halfvec(768))")],
        unique=False,
        postgresql_using="hnsw",
        postgresql_ops={"(embedding::halfvec(768))": "halfvec_cosine_ops"},
        postgresql_where=sa.text("dims = 768"),
        postgresql_with={"m": 16, "ef_construction": 64},
    )
    op.create_index(
        "ix_chunk_emb_target",
        "chunk_embeddings",
        ["tenant_id", "collection_id", "index_version"],
        unique=False,
    )
    op.create_index(
        "ix_chunk_emb_tsv", "chunk_embeddings", ["tsv"], unique=False, postgresql_using="gin"
    )


def downgrade() -> None:
    for table, name in _CROSS_KEYS:
        op.execute(f"ALTER TABLE {table} DROP CONSTRAINT IF EXISTS {name}")
    op.drop_index("ix_chunk_emb_tsv", table_name="chunk_embeddings", postgresql_using="gin")
    op.drop_index("ix_chunk_emb_target", table_name="chunk_embeddings")
    op.drop_index(
        "ix_chunk_emb_hnsw_768",
        table_name="chunk_embeddings",
        postgresql_using="hnsw",
        postgresql_ops={"(embedding::halfvec(768))": "halfvec_cosine_ops"},
        postgresql_where=sa.text("dims = 768"),
        postgresql_with={"m": 16, "ef_construction": 64},
    )
    op.drop_index(
        "ix_chunk_emb_hnsw_384",
        table_name="chunk_embeddings",
        postgresql_using="hnsw",
        postgresql_ops={"(embedding::halfvec(384))": "halfvec_cosine_ops"},
        postgresql_where=sa.text("dims = 384"),
        postgresql_with={"m": 16, "ef_construction": 64},
    )
    op.drop_index(
        "ix_chunk_emb_hnsw_3072",
        table_name="chunk_embeddings",
        postgresql_using="hnsw",
        postgresql_ops={"(embedding::halfvec(3072))": "halfvec_cosine_ops"},
        postgresql_where=sa.text("dims = 3072"),
        postgresql_with={"m": 16, "ef_construction": 64},
    )
    op.drop_index(
        "ix_chunk_emb_hnsw_1536",
        table_name="chunk_embeddings",
        postgresql_using="hnsw",
        postgresql_ops={"(embedding::halfvec(1536))": "halfvec_cosine_ops"},
        postgresql_where=sa.text("dims = 1536"),
        postgresql_with={"m": 16, "ef_construction": 64},
    )
    op.drop_index(
        "ix_chunk_emb_hnsw_1024",
        table_name="chunk_embeddings",
        postgresql_using="hnsw",
        postgresql_ops={"(embedding::halfvec(1024))": "halfvec_cosine_ops"},
        postgresql_where=sa.text("dims = 1024"),
        postgresql_with={"m": 16, "ef_construction": 64},
    )
    op.drop_index("ix_chunk_emb_document", table_name="chunk_embeddings")
    op.drop_index("ix_chunk_emb_acl", table_name="chunk_embeddings", postgresql_using="gin")
    op.drop_table("chunk_embeddings")
    op.drop_table("approval_decisions")
    op.drop_index("ix_rule_sets_tenant", table_name="rule_sets")
    op.drop_table("rule_sets")
    op.drop_index("ix_judgements_document", table_name="judgements")
    op.drop_table("judgements")
    op.drop_table("document_rewrites")
    op.drop_index("ix_document_revisions_document", table_name="document_revisions")
    op.drop_table("document_revisions")
    op.drop_table("document_comparisons")
    op.drop_index("ix_document_chunks_doc", table_name="document_chunks")
    op.drop_table("document_chunks")
    op.drop_index("ix_document_checks_document", table_name="document_checks")
    op.drop_table("document_checks")
    op.drop_index("ix_approvals_run", table_name="approvals")
    op.drop_index(
        "ix_approvals_pending",
        table_name="approvals",
        postgresql_where=sa.text("status = 'pending'"),
    )
    op.drop_table("approvals")
    op.drop_index("ix_tool_calls_tool", table_name="tool_calls")
    op.drop_index("ix_tool_calls_run", table_name="tool_calls")
    op.drop_table("tool_calls")
    op.drop_index(
        "ux_sandboxes_live_scope",
        table_name="sandboxes",
        postgresql_where=sa.text("status NOT IN ('terminated','failed')"),
    )
    op.drop_index("ix_sandboxes_idle", table_name="sandboxes")
    op.drop_table("sandboxes")
    op.drop_index("ix_routine_events_routine", table_name="routine_events")
    op.drop_table("routine_events")
    op.drop_table("message_feedback")
    op.drop_index(
        "uq_documents_content_hash",
        table_name="documents",
        postgresql_where=sa.text("content_hash <> ''"),
    )
    op.drop_index(
        "ix_documents_title_trgm",
        table_name="documents",
        postgresql_using="gin",
        postgresql_ops={"title": "gin_trgm_ops"},
    )
    op.drop_index("ix_documents_collection", table_name="documents")
    op.drop_table("documents")
    op.drop_index("uq_workspace_files_run_path", table_name="workspace_files")
    op.drop_index("ix_workspace_files_run", table_name="workspace_files")
    op.drop_table("workspace_files")
    op.drop_index("ix_run_steps_tenant", table_name="run_steps")
    op.drop_table("run_steps")
    op.drop_index("ix_run_events_tenant", table_name="run_events")
    op.drop_table("run_events")
    op.drop_index("ix_messages_run", table_name="messages")
    op.drop_index("ix_messages_fts", table_name="messages", postgresql_using="gin")
    op.drop_index("ix_messages_conversation", table_name="messages")
    op.drop_table("messages")
    op.drop_index("ix_job_progress_conversation", table_name="job_progress")
    op.drop_table("job_progress")
    op.drop_index("ix_ingestion_jobs_source", table_name="ingestion_jobs")
    op.drop_table("ingestion_jobs")
    op.drop_index("ix_human_questions_assignee", table_name="human_questions")
    op.drop_table("human_questions")
    op.drop_index(
        "uq_files_durable_sha",
        table_name="files",
        postgresql_where=sa.text(
            "deleted_at IS NULL AND retention_until IS NULL AND sha256 IS NOT NULL AND kind = 'upload'"
        ),
    )
    op.drop_index(
        "ix_files_retention", table_name="files", postgresql_where=sa.text("deleted_at IS NULL")
    )
    op.drop_index(
        "ix_files_owner", table_name="files", postgresql_where=sa.text("deleted_at IS NULL")
    )
    op.drop_index("ix_files_conversation", table_name="files")
    op.drop_table("files")
    op.drop_table("eval_results")
    op.drop_index("ix_channel_posts_tenant", table_name="channel_posts")
    op.drop_table("channel_posts")
    op.drop_index(
        "ix_standing_approvals_lookup",
        table_name="standing_approvals",
        postgresql_where=sa.text("revoked_at IS NULL"),
    )
    op.drop_table("standing_approvals")
    op.drop_index("ix_runs_routine", table_name="runs")
    op.drop_index("ix_runs_parent", table_name="runs")
    op.drop_index("ix_runs_conversation", table_name="runs")
    op.drop_index("ix_runs_caller_page", table_name="runs")
    op.drop_index(
        "ix_runs_active",
        table_name="runs",
        postgresql_where=sa.text(
            "status IN ('queued','running','waiting_approval','waiting_input')"
        ),
    )
    op.drop_table("runs")
    op.drop_index("ix_knowledge_sources_collection", table_name="knowledge_sources")
    op.drop_table("knowledge_sources")
    op.drop_table("conversation_summaries")
    op.drop_table("conversation_shares")
    op.drop_table("channel_threads")
    op.drop_index("uq_a2a_push_configs_task_config", table_name="a2a_push_configs")
    op.drop_index("ix_a2a_push_configs_task", table_name="a2a_push_configs")
    op.drop_table("a2a_push_configs")
    op.drop_index("ix_tool_versions_tenant", table_name="tool_versions")
    op.drop_table("tool_versions")
    op.drop_index("ix_routines_tenant", table_name="routines")
    op.drop_index("ix_routines_owner", table_name="routines")
    op.drop_table("routines")
    op.drop_index("ux_model_aliases", table_name="model_aliases")
    op.drop_table("model_aliases")
    op.drop_index(
        "ix_memory_user", table_name="memory_facts", postgresql_where=sa.text("status = 'active'")
    )
    op.drop_index(
        "ix_memory_team", table_name="memory_facts", postgresql_where=sa.text("status = 'active'")
    )
    op.drop_index(
        "ix_memory_embedding",
        table_name="memory_facts",
        postgresql_using="hnsw",
        postgresql_with={"m": 16, "ef_construction": 64},
        postgresql_ops={"embedding": "vector_cosine_ops"},
        postgresql_where=sa.text("status = 'active'"),
    )
    op.drop_index(
        "ix_memory_agent", table_name="memory_facts", postgresql_where=sa.text("status = 'active'")
    )
    op.drop_table("memory_facts")
    op.drop_table("knowledge_collections")
    op.drop_index("ix_eval_runs_suite", table_name="eval_runs")
    op.drop_table("eval_runs")
    op.drop_index("ix_eval_cases_suite", table_name="eval_cases")
    op.drop_table("eval_cases")
    op.drop_index(
        "ix_conversations_user",
        table_name="conversations",
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.drop_index(
        "ix_conversations_title_trgm",
        table_name="conversations",
        postgresql_using="gin",
        postgresql_ops={"title": "gin_trgm_ops"},
    )
    op.drop_index(
        "ix_conversations_caller_page",
        table_name="conversations",
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.drop_index("ix_conversations_agent", table_name="conversations")
    op.drop_table("conversations")
    op.drop_table("channel_identities")
    op.drop_index("ix_avb_target", table_name="agent_version_bindings")
    op.drop_table("agent_version_bindings")
    op.drop_index("ux_agent_api_idempotency_key", table_name="agent_api_idempotency")
    op.drop_table("agent_api_idempotency")
    op.drop_index("ix_agent_api_grants_run", table_name="agent_api_grants")
    op.drop_table("agent_api_grants")
    op.drop_index("ix_a2a_tasks_agent", table_name="a2a_tasks")
    op.drop_table("a2a_tasks")
    op.drop_index("ix_tools_tenant", table_name="tools")
    op.drop_table("tools")
    op.drop_index("ix_tsv_tenant", table_name="tool_server_versions")
    op.drop_table("tool_server_versions")
    op.drop_table("skill_versions")
    op.drop_index("ix_oauth_states_tenant", table_name="oauth_states")
    op.drop_table("oauth_states")
    op.drop_index("ix_models_tenant", table_name="models")
    op.drop_table("models")
    op.drop_index("ix_guest_login_challenges_guest", table_name="guest_login_challenges")
    op.drop_table("guest_login_challenges")
    op.drop_index("ix_guest_grants_guest", table_name="guest_grants")
    op.drop_table("guest_grants")
    op.drop_table("eval_suites")
    op.drop_table("credential_grants")
    op.drop_table("channel_integrations")
    op.drop_index("ix_agent_versions_tenant", table_name="agent_versions")
    op.drop_table("agent_versions")
    op.drop_index("ux_agent_api_keys_prefix", table_name="agent_api_keys")
    op.drop_index("ix_agent_api_keys_agent", table_name="agent_api_keys")
    op.drop_table("agent_api_keys")
    op.drop_index("ix_webhook_deliveries_tenant", table_name="webhook_deliveries")
    op.drop_table("webhook_deliveries")
    op.drop_index("ux_tool_servers_slug", table_name="tool_servers")
    op.drop_table("tool_servers")
    op.drop_index("ix_team_members_user", table_name="team_members")
    op.drop_table("team_members")
    op.drop_table("skills")
    op.drop_index("ix_signoffs_item", table_name="signoffs")
    op.drop_table("signoffs")
    op.drop_table("policy_versions")
    op.drop_index("ix_model_providers_tenant", table_name="model_providers")
    op.drop_table("model_providers")
    op.drop_index("ix_installed_pack_resources_tenant", table_name="installed_pack_resources")
    op.drop_table("installed_pack_resources")
    op.drop_index("ix_guest_principals_tenant", table_name="guest_principals")
    op.drop_table("guest_principals")
    op.drop_table("data_connections")
    op.drop_table("credential_providers")
    op.drop_index("ux_connector_installs_owner_slug", table_name="connector_installs")
    op.drop_table("connector_installs")
    op.drop_index("ix_api_keys_tenant", table_name="api_keys")
    op.drop_table("api_keys")
    op.drop_index("ix_agents_tenant_status", table_name="agents")
    op.drop_table("agents")
    op.drop_table("teams")
    op.drop_index(
        "ix_support_grants_active",
        table_name="support_access_grants",
        postgresql_where=sa.text("revoked_at IS NULL"),
    )
    op.drop_table("support_access_grants")
    op.drop_index("ux_service_connections_name", table_name="service_connections")
    op.drop_table("service_connections")
    op.drop_table("service_accounts")
    op.drop_table("secret_refs")
    op.drop_index("ix_scim_tokens_tenant", table_name="scim_tokens")
    op.drop_table("scim_tokens")
    op.drop_index("ix_role_assignments_principal", table_name="role_assignments")
    op.drop_table("role_assignments")
    op.drop_index("ix_review_items_subject", table_name="review_items")
    op.drop_index("ix_review_items_queue", table_name="review_items")
    op.drop_table("review_items")
    op.drop_table("push_subscriptions")
    op.drop_table("policies")
    op.drop_table("password_resets")
    op.drop_table("outbound_webhooks")
    op.drop_index("ix_notifications_user", table_name="notifications")
    op.drop_index(
        "ix_notifications_unread",
        table_name="notifications",
        postgresql_where=sa.text("read_at IS NULL"),
    )
    op.drop_table("notifications")
    op.drop_index("ix_invitations_tenant_email", table_name="invitations")
    op.drop_table("invitations")
    op.drop_index("ix_installed_packs_tenant", table_name="installed_packs")
    op.drop_table("installed_packs")
    op.drop_index("ix_group_members_user", table_name="group_members")
    op.drop_table("group_members")
    op.drop_index("ix_users_tenant_status", table_name="users")
    op.drop_table("users")
    op.drop_index("ix_usage_events_time", table_name="usage_events")
    op.drop_index(
        "ix_usage_events_api_key",
        table_name="usage_events",
        postgresql_where=sa.text("api_key_id IS NOT NULL"),
    )
    op.drop_table("usage_events")
    op.drop_table("usage_daily")
    op.drop_index("uq_tool_search_vectors_text", table_name="tool_search_vectors")
    op.drop_table("tool_search_vectors")
    op.drop_table("tenant_pack_flags")
    op.drop_index("ix_tenant_domains_tenant", table_name="tenant_domains")
    op.drop_table("tenant_domains")
    op.drop_index("ix_sod_constraints_tenant", table_name="sod_constraints")
    op.drop_table("sod_constraints")
    op.drop_index("ix_saved_queries_tenant", table_name="saved_queries")
    op.drop_table("saved_queries")
    op.drop_index("ux_sandbox_templates_slug", table_name="sandbox_templates")
    op.drop_table("sandbox_templates")
    op.drop_index("ux_roles_key", table_name="roles")
    op.drop_table("roles")
    op.drop_index("ix_review_queues_tenant", table_name="review_queues")
    op.drop_table("review_queues")
    op.drop_table("resource_settings")
    op.drop_table("quotas")
    op.drop_table("pack_registrations")
    op.drop_index(
        "ix_outbox_unpublished",
        table_name="outbox_events",
        postgresql_where=sa.text("published_at IS NULL"),
    )
    op.drop_index("ix_outbox_tenant", table_name="outbox_events")
    op.drop_table("outbox_events")
    op.drop_index("ux_named_secrets_name", table_name="named_secrets")
    op.drop_table("named_secrets")
    op.drop_index("ix_identity_providers_tenant", table_name="identity_providers")
    op.drop_table("identity_providers")
    op.drop_index("ix_idempotency_created", table_name="idempotency_keys")
    op.drop_table("idempotency_keys")
    op.drop_table("groups")
    op.drop_index("ix_file_blob_payloads_tenant", table_name="file_blob_payloads")
    op.drop_table("file_blob_payloads")
    op.drop_index("ix_extension_row_versions_row", table_name="extension_row_versions")
    op.drop_table("extension_row_versions")
    op.drop_index("ix_encrypted_secrets_tenant", table_name="encrypted_secrets")
    op.drop_table("encrypted_secrets")
    op.drop_index("ix_document_extractions_document", table_name="document_extractions")
    op.drop_table("document_extractions")
    op.drop_index("ix_audit_tenant_time", table_name="audit_events")
    op.drop_index("ix_audit_actor", table_name="audit_events")
    op.drop_index("ix_audit_action", table_name="audit_events")
    op.drop_table("audit_events")
    op.drop_table("tenants")
    op.drop_table("plans")
    op.drop_index("ix_extension_rows_tenant_pack", table_name="extension_rows")
    op.drop_table("extension_rows")
    op.execute("DROP FUNCTION IF EXISTS forbid_approved_tool_version_change CASCADE")
    op.execute("DROP FUNCTION IF EXISTS forbid_published_agent_version_update CASCADE")
    op.execute("DROP FUNCTION IF EXISTS purge_audit_events CASCADE")
    op.execute("DROP FUNCTION IF EXISTS skill_versions_immutable CASCADE")
    op.execute("DROP FUNCTION IF EXISTS forbid_update_delete CASCADE")
    op.execute("DROP FUNCTION IF EXISTS app_user_id CASCADE")
    op.execute("DROP FUNCTION IF EXISTS app_tenant_id CASCADE")
    op.execute("DROP FUNCTION IF EXISTS set_updated_at CASCADE")
    for name in reversed(_EXTENSIONS):
        op.execute(f"DROP EXTENSION IF EXISTS {name}")
