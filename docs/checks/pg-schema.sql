## calib 表结构

[calib.calibration_run]
  id                         uuid                   null=NO 
  org_id                     uuid                   null=NO 
  version_id                 uuid                   null=NO 
  kind                       character varying      null=NO 
  started_on                 date                   null=NO 
  planned_days               integer                null=NO 
  days_completed             integer                null=NO 
  status                     character varying      null=NO 
  stop_reason                character varying      null=YES
  stopped_on                 date                   null=YES
  last_run_on                date                   null=YES
  summary                    json                   null=YES
  created_at                 timestamp with time zone null=NO 
  updated_at                 timestamp with time zone null=NO 

[calib.scoring_version]
  id                         uuid                   null=NO 
  org_id                     uuid                   null=NO 
  kind                       character varying      null=NO 
  version_label              character varying      null=NO 
  status                     character varying      null=NO 
  weights                    json                   null=NO 
  thresholds                 json                   null=NO 
  shadow_started_on          date                   null=YES
  shadow_days                integer                null=YES
  notes                      character varying      null=NO 
  created_at                 timestamp with time zone null=NO 
  updated_at                 timestamp with time zone null=NO 

[calib.shadow_daily_diff]
  id                         uuid                   null=NO 
  run_id                     uuid                   null=NO 
  version_id                 uuid                   null=NO 
  org_id                     uuid                   null=NO 
  run_date                   date                   null=NO 
  kind                       character varying      null=NO 
  company_count              integer                null=NO 
  health_mad                 double precision       null=YES
  delta_p50                  double precision       null=YES
  delta_p90                  double precision       null=YES
  delta_max                  double precision       null=YES
  status_changed_count       integer                null=NO 
  status_changed_ratio       double precision       null=YES
  status_up_count            integer                null=NO 
  status_down_count          integer                null=NO 
  demand_count               integer                null=NO 
  match_overlap_ratio        double precision       null=YES
  kendall_tau_median         double precision       null=YES
  top1_changed_ratio         double precision       null=YES
  duration_ms                integer                null=NO 
  detail                     json                   null=NO 
  created_at                 timestamp with time zone null=NO 

[calib.shadow_health_score]
  id                         uuid                   null=NO 
  run_id                     uuid                   null=NO 
  version_id                 uuid                   null=NO 
  org_id                     uuid                   null=NO 
  run_date                   date                   null=NO 
  company_id                 uuid                   null=NO 
  score                      double precision       null=NO 
  base_score                 double precision       null=NO 
  delta                      double precision       null=NO 
  lifecycle_state            character varying      null=NO 
  base_lifecycle_state       character varying      null=NO 
  status_changed             boolean                null=NO 
  direction                  character varying      null=NO 
  created_at                 timestamp with time zone null=NO 

[calib.shadow_job]
  id                         uuid                   null=NO 
  run_id                     uuid                   null=NO 
  org_id                     uuid                   null=NO 
  run_date                   date                   null=NO 
  status                     character varying      null=NO 
  attempts                   integer                null=NO 
  error                      character varying      null=YES
  requested_at               timestamp with time zone null=NO 
  claimed_at                 timestamp with time zone null=YES
  finished_at                timestamp with time zone null=YES

[calib.shadow_match_result]
  id                         uuid                   null=NO 
  run_id                     uuid                   null=NO 
  version_id                 uuid                   null=NO 
  org_id                     uuid                   null=NO 
  run_date                   date                   null=NO 
  demand_card_id             uuid                   null=NO 
  rank                       integer                null=NO 
  company_id                 uuid                   null=NO 
  score                      double precision       null=NO 
  base_rank                  integer                null=YES
  base_company_id            uuid                   null=YES
  in_base_top_n              boolean                null=NO 
  top1_changed               boolean                null=NO 
  created_at                 timestamp with time zone null=NO 

## calib 索引与唯一约束
  calibration_run.calibration_run_pkey: CREATE UNIQUE INDEX calibration_run_pkey ON calib.calibration_run USING btree (id)
  calibration_run.ix_calibration_run_org_id: CREATE INDEX ix_calibration_run_org_id ON calib.calibration_run USING btree (org_id)
  calibration_run.ix_calibration_run_status: CREATE INDEX ix_calibration_run_status ON calib.calibration_run USING btree (status)
  calibration_run.ix_calibration_run_version_id: CREATE INDEX ix_calibration_run_version_id ON calib.calibration_run USING btree (version_id)
  calibration_run.uq_calibration_run_version_start: CREATE UNIQUE INDEX uq_calibration_run_version_start ON calib.calibration_run USING btree (version_id, started_on)
  scoring_version.ix_scoring_version_org_id: CREATE INDEX ix_scoring_version_org_id ON calib.scoring_version USING btree (org_id)
  scoring_version.ix_scoring_version_status: CREATE INDEX ix_scoring_version_status ON calib.scoring_version USING btree (status)
  scoring_version.scoring_version_pkey: CREATE UNIQUE INDEX scoring_version_pkey ON calib.scoring_version USING btree (id)
  scoring_version.uq_scoring_version_label: CREATE UNIQUE INDEX uq_scoring_version_label ON calib.scoring_version USING btree (org_id, kind, version_label)
  shadow_daily_diff.ix_shadow_daily_diff_run_date: CREATE INDEX ix_shadow_daily_diff_run_date ON calib.shadow_daily_diff USING btree (run_date)
  shadow_daily_diff.ix_shadow_daily_diff_run_id: CREATE INDEX ix_shadow_daily_diff_run_id ON calib.shadow_daily_diff USING btree (run_id)
  shadow_daily_diff.shadow_daily_diff_pkey: CREATE UNIQUE INDEX shadow_daily_diff_pkey ON calib.shadow_daily_diff USING btree (id)
  shadow_daily_diff.uq_shadow_daily_diff_run_date: CREATE UNIQUE INDEX uq_shadow_daily_diff_run_date ON calib.shadow_daily_diff USING btree (run_id, run_date)
  shadow_health_score.ix_shadow_health_score_company_id: CREATE INDEX ix_shadow_health_score_company_id ON calib.shadow_health_score USING btree (company_id)
  shadow_health_score.ix_shadow_health_score_run_date: CREATE INDEX ix_shadow_health_score_run_date ON calib.shadow_health_score USING btree (run_date)
  shadow_health_score.ix_shadow_health_score_run_id: CREATE INDEX ix_shadow_health_score_run_id ON calib.shadow_health_score USING btree (run_id)
  shadow_health_score.shadow_health_score_pkey: CREATE UNIQUE INDEX shadow_health_score_pkey ON calib.shadow_health_score USING btree (id)
  shadow_health_score.uq_shadow_health_run_date_company: CREATE UNIQUE INDEX uq_shadow_health_run_date_company ON calib.shadow_health_score USING btree (run_id, run_date, company_id)
  shadow_job.ix_shadow_job_run_date: CREATE INDEX ix_shadow_job_run_date ON calib.shadow_job USING btree (run_date)
  shadow_job.ix_shadow_job_run_id: CREATE INDEX ix_shadow_job_run_id ON calib.shadow_job USING btree (run_id)
  shadow_job.ix_shadow_job_status: CREATE INDEX ix_shadow_job_status ON calib.shadow_job USING btree (status)
  shadow_job.shadow_job_pkey: CREATE UNIQUE INDEX shadow_job_pkey ON calib.shadow_job USING btree (id)
  shadow_job.uq_shadow_job_run_date: CREATE UNIQUE INDEX uq_shadow_job_run_date ON calib.shadow_job USING btree (run_id, run_date)
  shadow_match_result.ix_shadow_match_result_demand_card_id: CREATE INDEX ix_shadow_match_result_demand_card_id ON calib.shadow_match_result USING btree (demand_card_id)
  shadow_match_result.ix_shadow_match_result_run_date: CREATE INDEX ix_shadow_match_result_run_date ON calib.shadow_match_result USING btree (run_date)
  shadow_match_result.ix_shadow_match_result_run_id: CREATE INDEX ix_shadow_match_result_run_id ON calib.shadow_match_result USING btree (run_id)
  shadow_match_result.shadow_match_result_pkey: CREATE UNIQUE INDEX shadow_match_result_pkey ON calib.shadow_match_result USING btree (id)
  shadow_match_result.uq_shadow_match_run_card_rank: CREATE UNIQUE INDEX uq_shadow_match_run_card_rank ON calib.shadow_match_result USING btree (run_id, run_date, demand_card_id, rank)
index_total: 28

