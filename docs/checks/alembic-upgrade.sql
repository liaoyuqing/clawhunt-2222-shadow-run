BEGIN;

CREATE TABLE alembic_version (
    version_num VARCHAR(32) NOT NULL, 
    CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)
);

-- Running upgrade  -> 0001_calib_shadow

CREATE SCHEMA IF NOT EXISTS calib;

CREATE TABLE calib.scoring_version (
    id UUID NOT NULL, 
    org_id UUID NOT NULL, 
    kind VARCHAR(20) NOT NULL, 
    version_label VARCHAR(40) NOT NULL, 
    status VARCHAR(20) NOT NULL, 
    weights JSON NOT NULL, 
    thresholds JSON NOT NULL, 
    shadow_started_on DATE, 
    shadow_days INTEGER, 
    notes VARCHAR(240) NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT uq_scoring_version_label UNIQUE (org_id, kind, version_label)
);

CREATE INDEX ix_scoring_version_org_id ON calib.scoring_version (org_id);

CREATE INDEX ix_scoring_version_status ON calib.scoring_version (status);

CREATE TABLE calib.calibration_run (
    id UUID NOT NULL, 
    org_id UUID NOT NULL, 
    version_id UUID NOT NULL, 
    kind VARCHAR(20) NOT NULL, 
    started_on DATE NOT NULL, 
    planned_days INTEGER NOT NULL, 
    days_completed INTEGER NOT NULL, 
    status VARCHAR(20) NOT NULL, 
    stop_reason VARCHAR(60), 
    stopped_on DATE, 
    last_run_on DATE, 
    summary JSON, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT fk_calibration_run_version FOREIGN KEY(version_id) REFERENCES calib.scoring_version (id), 
    CONSTRAINT uq_calibration_run_version_start UNIQUE (version_id, started_on)
);

CREATE INDEX ix_calibration_run_org_id ON calib.calibration_run (org_id);

CREATE INDEX ix_calibration_run_version_id ON calib.calibration_run (version_id);

CREATE INDEX ix_calibration_run_status ON calib.calibration_run (status);

CREATE TABLE calib.shadow_health_score (
    id UUID NOT NULL, 
    run_id UUID NOT NULL, 
    version_id UUID NOT NULL, 
    org_id UUID NOT NULL, 
    run_date DATE NOT NULL, 
    company_id UUID NOT NULL, 
    score FLOAT NOT NULL, 
    base_score FLOAT NOT NULL, 
    delta FLOAT NOT NULL, 
    lifecycle_state VARCHAR(20) NOT NULL, 
    base_lifecycle_state VARCHAR(20) NOT NULL, 
    status_changed BOOLEAN NOT NULL, 
    direction VARCHAR(10) NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT fk_shadow_health_run FOREIGN KEY(run_id) REFERENCES calib.calibration_run (id), 
    CONSTRAINT uq_shadow_health_run_date_company UNIQUE (run_id, run_date, company_id)
);

CREATE INDEX ix_shadow_health_score_run_id ON calib.shadow_health_score (run_id);

CREATE INDEX ix_shadow_health_score_run_date ON calib.shadow_health_score (run_date);

CREATE INDEX ix_shadow_health_score_company_id ON calib.shadow_health_score (company_id);

CREATE TABLE calib.shadow_match_result (
    id UUID NOT NULL, 
    run_id UUID NOT NULL, 
    version_id UUID NOT NULL, 
    org_id UUID NOT NULL, 
    run_date DATE NOT NULL, 
    demand_card_id UUID NOT NULL, 
    rank INTEGER NOT NULL, 
    company_id UUID NOT NULL, 
    score FLOAT NOT NULL, 
    base_rank INTEGER, 
    base_company_id UUID, 
    in_base_top_n BOOLEAN NOT NULL, 
    top1_changed BOOLEAN NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT fk_shadow_match_run FOREIGN KEY(run_id) REFERENCES calib.calibration_run (id), 
    CONSTRAINT uq_shadow_match_run_card_rank UNIQUE (run_id, run_date, demand_card_id, rank)
);

CREATE INDEX ix_shadow_match_result_run_id ON calib.shadow_match_result (run_id);

CREATE INDEX ix_shadow_match_result_run_date ON calib.shadow_match_result (run_date);

CREATE INDEX ix_shadow_match_result_demand_card_id ON calib.shadow_match_result (demand_card_id);

CREATE TABLE calib.shadow_daily_diff (
    id UUID NOT NULL, 
    run_id UUID NOT NULL, 
    version_id UUID NOT NULL, 
    org_id UUID NOT NULL, 
    run_date DATE NOT NULL, 
    kind VARCHAR(20) NOT NULL, 
    company_count INTEGER NOT NULL, 
    health_mad FLOAT, 
    delta_p50 FLOAT, 
    delta_p90 FLOAT, 
    delta_max FLOAT, 
    status_changed_count INTEGER NOT NULL, 
    status_changed_ratio FLOAT, 
    status_up_count INTEGER NOT NULL, 
    status_down_count INTEGER NOT NULL, 
    demand_count INTEGER NOT NULL, 
    match_overlap_ratio FLOAT, 
    kendall_tau_median FLOAT, 
    top1_changed_ratio FLOAT, 
    duration_ms INTEGER NOT NULL, 
    detail JSON NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT fk_shadow_daily_diff_run FOREIGN KEY(run_id) REFERENCES calib.calibration_run (id), 
    CONSTRAINT uq_shadow_daily_diff_run_date UNIQUE (run_id, run_date)
);

CREATE INDEX ix_shadow_daily_diff_run_id ON calib.shadow_daily_diff (run_id);

CREATE INDEX ix_shadow_daily_diff_run_date ON calib.shadow_daily_diff (run_date);

CREATE TABLE calib.shadow_job (
    id UUID NOT NULL, 
    run_id UUID NOT NULL, 
    org_id UUID NOT NULL, 
    run_date DATE NOT NULL, 
    status VARCHAR(20) NOT NULL, 
    attempts INTEGER NOT NULL, 
    error VARCHAR(400), 
    requested_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    claimed_at TIMESTAMP WITH TIME ZONE, 
    finished_at TIMESTAMP WITH TIME ZONE, 
    PRIMARY KEY (id), 
    CONSTRAINT fk_shadow_job_run FOREIGN KEY(run_id) REFERENCES calib.calibration_run (id), 
    CONSTRAINT uq_shadow_job_run_date UNIQUE (run_id, run_date)
);

CREATE INDEX ix_shadow_job_status ON calib.shadow_job (status);

CREATE INDEX ix_shadow_job_run_date ON calib.shadow_job (run_date);

CREATE INDEX ix_shadow_job_run_id ON calib.shadow_job (run_id);

INSERT INTO alembic_version (version_num) VALUES ('0001_calib_shadow') RETURNING alembic_version.version_num;

COMMIT;

