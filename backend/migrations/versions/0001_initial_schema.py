"""initial schema

Revision ID: 0001
Revises:
Create Date: 2026-12-21 22:37:48.090475
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "audit_logs",
        sa.Column("actor", sa.String(length=64), nullable=False),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("target_type", sa.String(length=64), nullable=False),
        sa.Column("target_id", sa.String(length=64), nullable=True),
        sa.Column("detail", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("client_ip", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_audit_logs")),
    )
    op.create_index(op.f("ix_audit_logs_action"), "audit_logs", ["action"], unique=False)
    op.create_index(op.f("ix_audit_logs_actor"), "audit_logs", ["actor"], unique=False)
    op.create_index(op.f("ix_audit_logs_created_at"), "audit_logs", ["created_at"], unique=False)
    op.create_table(
        "content_categories",
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("parent_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["parent_id"],
            ["content_categories.id"],
            name=op.f("fk_content_categories_parent_id_content_categories"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_content_categories")),
        sa.UniqueConstraint("code", name=op.f("uq_content_categories_code")),
    )
    op.create_table(
        "permissions",
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_permissions")),
        sa.UniqueConstraint("code", name=op.f("uq_permissions_code")),
    )
    op.create_table(
        "roles",
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_roles")),
        sa.UniqueConstraint("name", name=op.f("uq_roles_name")),
    )
    op.create_table(
        "source_registry",
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column(
            "source_type",
            sa.Enum(
                "telegram_bot",
                "telegram_export",
                "rest_api",
                "mock",
                "upload",
                name="source_type",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("connector_type", sa.String(length=64), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "authorization_status",
            sa.Enum(
                "pending",
                "authorized",
                "revoked",
                "not_required",
                name="authorization_status",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("authorization_note", sa.Text(), nullable=True),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_source_registry")),
        sa.UniqueConstraint("name", name=op.f("uq_source_registry_name")),
    )
    op.create_table(
        "users",
        sa.Column("username", sa.String(length=64), nullable=False),
        sa.Column("display_name", sa.String(length=128), nullable=True),
        sa.Column("password_hash", sa.String(length=255), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint("username", name=op.f("uq_users_username")),
    )
    op.create_table(
        "connector_configs",
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("config", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["source_registry.id"],
            name=op.f("fk_connector_configs_source_id_source_registry"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_connector_configs")),
        sa.UniqueConstraint("source_id", name=op.f("uq_connector_configs_source_id")),
    )
    op.create_table(
        "evidence_files",
        sa.Column("source_id", sa.Uuid(), nullable=True),
        sa.Column("file_name", sa.String(length=255), nullable=False),
        sa.Column("mime_type", sa.String(length=128), nullable=True),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("storage_uri", sa.String(length=512), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "stored",
                "quarantined",
                "integrity_failed",
                name="evidence_status",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("uploaded_by", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["source_registry.id"],
            name=op.f("fk_evidence_files_source_id_source_registry"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_evidence_files")),
        sa.UniqueConstraint("sha256", name=op.f("uq_evidence_files_sha256")),
    )
    op.create_index(
        op.f("ix_evidence_files_source_id"), "evidence_files", ["source_id"], unique=False
    )
    op.create_table(
        "role_permissions",
        sa.Column("role_id", sa.Uuid(), nullable=False),
        sa.Column("permission_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["permission_id"],
            ["permissions.id"],
            name=op.f("fk_role_permissions_permission_id_permissions"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["role_id"],
            ["roles.id"],
            name=op.f("fk_role_permissions_role_id_roles"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("role_id", "permission_id", name=op.f("pk_role_permissions")),
    )
    op.create_table(
        "sync_tasks",
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column(
            "trigger_type",
            sa.Enum(
                "interval",
                "manual",
                name="task_trigger_type",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("interval_seconds", sa.Integer(), nullable=True),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("max_retries", sa.Integer(), nullable=False),
        sa.Column("max_pages_per_run", sa.Integer(), nullable=False),
        sa.Column("last_success_time", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_external_id", sa.String(length=255), nullable=True),
        sa.Column("last_checkpoint", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "last_sync_status",
            sa.Enum(
                "pending",
                "running",
                "success",
                "partial_success",
                "failed",
                "cancelled",
                name="last_sync_status",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=True,
        ),
        sa.Column("last_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["source_registry.id"],
            name=op.f("fk_sync_tasks_source_id_source_registry"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sync_tasks")),
    )
    op.create_index(op.f("ix_sync_tasks_source_id"), "sync_tasks", ["source_id"], unique=False)
    op.create_table(
        "user_roles",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("role_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["role_id"], ["roles.id"], name=op.f("fk_user_roles_role_id_roles"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_user_roles_user_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("user_id", "role_id", name=op.f("pk_user_roles")),
    )
    op.create_table(
        "sync_runs",
        sa.Column("task_id", sa.Uuid(), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "pending",
                "running",
                "success",
                "partial_success",
                "failed",
                "cancelled",
                name="sync_status",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column(
            "trigger",
            sa.Enum(
                "scheduled",
                "manual",
                "retry",
                "webhook",
                "import",
                name="sync_trigger",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("retry_of", sa.Uuid(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("pages_processed", sa.Integer(), nullable=False),
        sa.Column("fetched_count", sa.Integer(), nullable=False),
        sa.Column("inserted_count", sa.Integer(), nullable=False),
        sa.Column("updated_count", sa.Integer(), nullable=False),
        sa.Column("duplicate_count", sa.Integer(), nullable=False),
        sa.Column("failed_count", sa.Integer(), nullable=False),
        sa.Column("checkpoint_before", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("checkpoint_after", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("log", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("params", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["retry_of"],
            ["sync_runs.id"],
            name=op.f("fk_sync_runs_retry_of_sync_runs"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["source_registry.id"],
            name=op.f("fk_sync_runs_source_id_source_registry"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["task_id"],
            ["sync_tasks.id"],
            name=op.f("fk_sync_runs_task_id_sync_tasks"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sync_runs")),
    )
    op.create_index(op.f("ix_sync_runs_source_id"), "sync_runs", ["source_id"], unique=False)
    op.create_index(op.f("ix_sync_runs_status"), "sync_runs", ["status"], unique=False)
    op.create_index(
        "ix_sync_runs_task_started", "sync_runs", ["task_id", "started_at"], unique=False
    )
    op.create_table(
        "raw_documents",
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("sync_run_id", sa.Uuid(), nullable=True),
        sa.Column("external_id", sa.String(length=255), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("payload_sha256", sa.String(length=64), nullable=False),
        sa.Column("storage_uri", sa.String(length=512), nullable=True),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["source_registry.id"],
            name=op.f("fk_raw_documents_source_id_source_registry"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["sync_run_id"],
            ["sync_runs.id"],
            name=op.f("fk_raw_documents_sync_run_id_sync_runs"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_raw_documents")),
        sa.UniqueConstraint(
            "source_id",
            "external_id",
            "payload_sha256",
            name=op.f("uq_raw_documents_source_id_external_id_payload_sha256"),
        ),
    )
    op.create_index(
        op.f("ix_raw_documents_source_id"), "raw_documents", ["source_id"], unique=False
    )
    op.create_index(
        op.f("ix_raw_documents_sync_run_id"), "raw_documents", ["sync_run_id"], unique=False
    )
    op.create_table(
        "normalized_documents",
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column(
            "source_type",
            sa.Enum(
                "telegram_bot",
                "telegram_export",
                "rest_api",
                "mock",
                "upload",
                name="doc_source_type",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("external_id", sa.String(length=255), nullable=False),
        sa.Column(
            "content_type",
            sa.Enum(
                "text",
                "photo",
                "video",
                "audio",
                "voice",
                "document",
                "sticker",
                "location",
                "poll",
                "service",
                "other",
                name="content_type",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("event_time", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ingestion_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column(
            "verification_status",
            sa.Enum(
                "unverified",
                "under_review",
                "corroborated",
                "disputed",
                "excluded",
                name="verification_status",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column(
            "processing_status",
            sa.Enum(
                "pending",
                "processing",
                "completed",
                "failed",
                name="processing_status",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("metadata", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("category_id", sa.Uuid(), nullable=True),
        sa.Column("raw_document_id", sa.Uuid(), nullable=True),
        sa.Column("last_sync_run_id", sa.Uuid(), nullable=True),
        sa.ForeignKeyConstraint(
            ["category_id"],
            ["content_categories.id"],
            name=op.f("fk_normalized_documents_category_id_content_categories"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["last_sync_run_id"],
            ["sync_runs.id"],
            name=op.f("fk_normalized_documents_last_sync_run_id_sync_runs"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["raw_document_id"],
            ["raw_documents.id"],
            name=op.f("fk_normalized_documents_raw_document_id_raw_documents"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["source_registry.id"],
            name=op.f("fk_normalized_documents_source_id_source_registry"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("document_id", name=op.f("pk_normalized_documents")),
        sa.UniqueConstraint(
            "source_id", "external_id", name=op.f("uq_normalized_documents_source_id_external_id")
        ),
    )
    op.create_index(
        op.f("ix_normalized_documents_content_hash"),
        "normalized_documents",
        ["content_hash"],
        unique=False,
    )
    op.create_index(
        "ix_normalized_documents_event_time", "normalized_documents", ["event_time"], unique=False
    )
    op.create_index(
        "ix_normalized_documents_ingestion_time",
        "normalized_documents",
        ["ingestion_time"],
        unique=False,
    )
    op.create_index(
        op.f("ix_normalized_documents_source_id"),
        "normalized_documents",
        ["source_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_normalized_documents_verification_status"),
        "normalized_documents",
        ["verification_status"],
        unique=False,
    )
    op.create_table(
        "analysis_results",
        sa.Column("input_document_id", sa.Uuid(), nullable=False),
        sa.Column("analysis_type", sa.String(length=32), nullable=False),
        sa.Column("model_provider", sa.String(length=64), nullable=False),
        sa.Column("model_name", sa.String(length=128), nullable=False),
        sa.Column("prompt_version", sa.String(length=32), nullable=False),
        sa.Column("analysis_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("analysis_result", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column(
            "human_review_status",
            sa.Enum(
                "not_reviewed",
                "accepted",
                "rejected",
                name="human_review_status",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["input_document_id"],
            ["normalized_documents.document_id"],
            name=op.f("fk_analysis_results_input_document_id_normalized_documents"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_analysis_results")),
    )
    op.create_index(
        op.f("ix_analysis_results_input_document_id"),
        "analysis_results",
        ["input_document_id"],
        unique=False,
    )
    op.create_table(
        "claims_registry",
        sa.Column("statement", sa.Text(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=True),
        sa.Column(
            "verification_status",
            sa.Enum(
                "unverified",
                "under_review",
                "corroborated",
                "disputed",
                "excluded",
                name="claim_verification_status",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("created_by", sa.String(length=64), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["normalized_documents.document_id"],
            name=op.f("fk_claims_registry_document_id_normalized_documents"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_claims_registry")),
    )
    op.create_index(
        op.f("ix_claims_registry_document_id"), "claims_registry", ["document_id"], unique=False
    )
    op.create_table(
        "document_versions",
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column(
            "content_type",
            sa.Enum(
                "text",
                "photo",
                "video",
                "audio",
                "voice",
                "document",
                "sticker",
                "location",
                "poll",
                "service",
                "other",
                name="version_content_type",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("metadata", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("event_time", sa.DateTime(timezone=True), nullable=True),
        sa.Column("raw_document_id", sa.Uuid(), nullable=True),
        sa.Column("sync_run_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["normalized_documents.document_id"],
            name=op.f("fk_document_versions_document_id_normalized_documents"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["raw_document_id"],
            ["raw_documents.id"],
            name=op.f("fk_document_versions_raw_document_id_raw_documents"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["sync_run_id"],
            ["sync_runs.id"],
            name=op.f("fk_document_versions_sync_run_id_sync_runs"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_document_versions")),
        sa.UniqueConstraint(
            "document_id", "version", name=op.f("uq_document_versions_document_id_version")
        ),
    )
    op.create_table(
        "review_records",
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("reviewer", sa.String(length=64), nullable=False),
        sa.Column(
            "from_status",
            sa.Enum(
                "unverified",
                "under_review",
                "corroborated",
                "disputed",
                "excluded",
                name="review_from_status",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column(
            "to_status",
            sa.Enum(
                "unverified",
                "under_review",
                "corroborated",
                "disputed",
                "excluded",
                name="review_to_status",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["normalized_documents.document_id"],
            name=op.f("fk_review_records_document_id_normalized_documents"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_review_records")),
    )
    op.create_index(
        op.f("ix_review_records_document_id"), "review_records", ["document_id"], unique=False
    )
    op.create_table(
        "evidence_relations",
        sa.Column("evidence_file_id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=True),
        sa.Column("claim_id", sa.Uuid(), nullable=True),
        sa.Column("relation_type", sa.String(length=32), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_by", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "document_id IS NOT NULL OR claim_id IS NOT NULL",
            name=op.f("ck_evidence_relations_has_target"),
        ),
        sa.ForeignKeyConstraint(
            ["claim_id"],
            ["claims_registry.id"],
            name=op.f("fk_evidence_relations_claim_id_claims_registry"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["normalized_documents.document_id"],
            name=op.f("fk_evidence_relations_document_id_normalized_documents"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["evidence_file_id"],
            ["evidence_files.id"],
            name=op.f("fk_evidence_relations_evidence_file_id_evidence_files"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_evidence_relations")),
    )
    op.create_index(
        op.f("ix_evidence_relations_claim_id"), "evidence_relations", ["claim_id"], unique=False
    )
    op.create_index(
        op.f("ix_evidence_relations_document_id"),
        "evidence_relations",
        ["document_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_evidence_relations_evidence_file_id"),
        "evidence_relations",
        ["evidence_file_id"],
        unique=False,
    )


def downgrade() -> None:

    op.drop_index(op.f("ix_evidence_relations_evidence_file_id"), table_name="evidence_relations")
    op.drop_index(op.f("ix_evidence_relations_document_id"), table_name="evidence_relations")
    op.drop_index(op.f("ix_evidence_relations_claim_id"), table_name="evidence_relations")
    op.drop_table("evidence_relations")
    op.drop_index(op.f("ix_review_records_document_id"), table_name="review_records")
    op.drop_table("review_records")
    op.drop_table("document_versions")
    op.drop_index(op.f("ix_claims_registry_document_id"), table_name="claims_registry")
    op.drop_table("claims_registry")
    op.drop_index(op.f("ix_analysis_results_input_document_id"), table_name="analysis_results")
    op.drop_table("analysis_results")
    op.drop_index(
        op.f("ix_normalized_documents_verification_status"), table_name="normalized_documents"
    )
    op.drop_index(op.f("ix_normalized_documents_source_id"), table_name="normalized_documents")
    op.drop_index("ix_normalized_documents_ingestion_time", table_name="normalized_documents")
    op.drop_index("ix_normalized_documents_event_time", table_name="normalized_documents")
    op.drop_index(op.f("ix_normalized_documents_content_hash"), table_name="normalized_documents")
    op.drop_table("normalized_documents")
    op.drop_index(op.f("ix_raw_documents_sync_run_id"), table_name="raw_documents")
    op.drop_index(op.f("ix_raw_documents_source_id"), table_name="raw_documents")
    op.drop_table("raw_documents")
    op.drop_index("ix_sync_runs_task_started", table_name="sync_runs")
    op.drop_index(op.f("ix_sync_runs_status"), table_name="sync_runs")
    op.drop_index(op.f("ix_sync_runs_source_id"), table_name="sync_runs")
    op.drop_table("sync_runs")
    op.drop_table("user_roles")
    op.drop_index(op.f("ix_sync_tasks_source_id"), table_name="sync_tasks")
    op.drop_table("sync_tasks")
    op.drop_table("role_permissions")
    op.drop_index(op.f("ix_evidence_files_source_id"), table_name="evidence_files")
    op.drop_table("evidence_files")
    op.drop_table("connector_configs")
    op.drop_table("users")
    op.drop_table("source_registry")
    op.drop_table("roles")
    op.drop_table("permissions")
    op.drop_table("content_categories")
    op.drop_index(op.f("ix_audit_logs_created_at"), table_name="audit_logs")
    op.drop_index(op.f("ix_audit_logs_actor"), table_name="audit_logs")
    op.drop_index(op.f("ix_audit_logs_action"), table_name="audit_logs")
    op.drop_table("audit_logs")
