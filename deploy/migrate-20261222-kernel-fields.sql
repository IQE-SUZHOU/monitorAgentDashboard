-- =====================================================================
-- 迁移：D11 落地 —— jenkins_builds 自定义字段 → 上游 kernel 字段
-- 变更：
--   1. 删除自定义 branch / commit_sha / biz_version
--   2. 新增上游 kernel_branch / kernel_osdb_build_id / kernel_commit_id
--   3. 视图 v_dashboard_case_results 补三列（可直接查询）
--   4. trigger_run_id 保留（我方扩展）
-- 幂等可重复执行。执行：
--   docker exec -i monitoragent-postgres psql -U monitoragent -d monitoragent < deploy/migrate-20261222-kernel-fields.sql
-- =====================================================================
BEGIN;

ALTER TABLE jenkins_builds DROP COLUMN IF EXISTS branch;
ALTER TABLE jenkins_builds DROP COLUMN IF EXISTS commit_sha;
ALTER TABLE jenkins_builds DROP COLUMN IF EXISTS biz_version;

ALTER TABLE jenkins_builds ADD COLUMN IF NOT EXISTS kernel_branch TEXT;
ALTER TABLE jenkins_builds ADD COLUMN IF NOT EXISTS kernel_osdb_build_id INTEGER;
ALTER TABLE jenkins_builds ADD COLUMN IF NOT EXISTS kernel_commit_id TEXT;

DROP INDEX IF EXISTS idx_builds_branch_biz;
DROP INDEX IF EXISTS idx_builds_commit;
CREATE INDEX IF NOT EXISTS idx_builds_branch_biz ON jenkins_builds (kernel_branch, kernel_osdb_build_id);
CREATE INDEX IF NOT EXISTS idx_builds_commit ON jenkins_builds (kernel_commit_id);

COMMIT;

-- 视图重建（含三个新列；列序变化不能 CREATE OR REPLACE，先 DROP）
DROP VIEW IF EXISTS v_dashboard_case_results;
CREATE VIEW v_dashboard_case_results AS
SELECT
  e.case_execution_id,
  e.suite_name,
  e.case_name,
  e.case_status,
  e.duration_seconds,
  e.error_details,
  b.build_id,
  b.build_number,
  b.build_result,
  b.kernel_branch,
  b.kernel_osdb_build_id,
  b.kernel_commit_id,
  j.job_id,
  j.job_full_name,
  i.instance_id,
  i.canonical_base_url,
  env.asic_name,
  env.os_name,
  env.sku_name,
  env.device_name,
  a.agent_analysis_id,
  a.analysis_version,
  a.analysis_status,
  a.category_id  AS agent_category_id,
  a.summary,
  a.failure_stage,
  a.next_action,
  r.review_id,
  r.reviewed_agent_analysis_id,
  r.category_id  AS review_category_id,
  r.review_comment,
  r.reviewer_id,
  r.reviewed_at,
  r.blocking_decision,
  r.reviewed_result,
  COALESCE(r.category_id, a.category_id)    AS effective_category_id,
  COALESCE(r.reviewed_result, e.case_status) AS effective_result
FROM jenkins_case_executions e
JOIN jenkins_source_snapshots s ON s.source_snapshot_id = e.source_snapshot_id
JOIN jenkins_fetch_runs fr      ON fr.fetch_run_id = s.fetch_run_id
JOIN jenkins_builds b           ON b.build_id = fr.build_id
JOIN jenkins_jobs j             ON j.job_id = b.job_id
JOIN jenkins_instances i        ON i.instance_id = j.instance_id
LEFT JOIN LATERAL (
  SELECT es.asic_name, es.os_name, es.sku_name, es.device_name
  FROM jenkins_environment_snapshots es
  WHERE es.fetch_run_id = fr.fetch_run_id
) env ON TRUE
LEFT JOIN LATERAL (
  SELECT a2.agent_analysis_id, a2.analysis_version, a2.analysis_status,
         a2.category_id, a2.summary, a2.failure_stage, a2.next_action
  FROM agent_analysis_results a2
  WHERE a2.case_execution_id = e.case_execution_id
    AND a2.agent_analysis_scope = 'TESTCASE'
    AND a2.analysis_status = 'completed'
  ORDER BY a2.analysis_version DESC, a2.agent_analysis_id DESC
  LIMIT 1
) a ON TRUE
LEFT JOIN LATERAL (
  SELECT r2.review_id, r2.reviewed_agent_analysis_id, r2.category_id,
         r2.review_comment, r2.reviewer_id, r2.reviewed_at,
         r2.blocking_decision, r2.reviewed_result
  FROM manual_review_results r2
  WHERE r2.case_execution_id = e.case_execution_id
  ORDER BY r2.reviewed_at DESC, r2.review_id DESC
  LIMIT 1
) r ON TRUE;
