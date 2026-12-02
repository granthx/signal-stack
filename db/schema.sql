-- Auto-generated schema for Signal Stack (SQLite / PostgreSQL compatible via SQLAlchemy)


CREATE TABLE companies (
	id INTEGER NOT NULL, 
	name VARCHAR(200) NOT NULL, 
	url VARCHAR(500) NOT NULL, 
	created_at DATETIME NOT NULL, 
	context_version INTEGER NOT NULL, 
	stage VARCHAR(40) NOT NULL, 
	research JSON NOT NULL, 
	settings JSON NOT NULL, 
	PRIMARY KEY (id)
)

;


CREATE TABLE job_runs (
	id INTEGER NOT NULL, 
	company_id INTEGER, 
	job_type VARCHAR(40) NOT NULL, 
	"trigger" VARCHAR(20) NOT NULL, 
	started_at DATETIME NOT NULL, 
	finished_at DATETIME, 
	status VARCHAR(20) NOT NULL, 
	stats JSON NOT NULL, 
	error TEXT NOT NULL, 
	PRIMARY KEY (id)
)

;


CREATE TABLE audits (
	id INTEGER NOT NULL, 
	company_id INTEGER NOT NULL, 
	kind VARCHAR(30) NOT NULL, 
	created_at DATETIME NOT NULL, 
	report_md TEXT NOT NULL, 
	data JSON NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(company_id) REFERENCES companies (id) ON DELETE CASCADE
)

;


CREATE TABLE briefs (
	id INTEGER NOT NULL, 
	company_id INTEGER NOT NULL, 
	job_run_id INTEGER, 
	period_start DATETIME NOT NULL, 
	period_end DATETIME NOT NULL, 
	created_at DATETIME NOT NULL, 
	markdown TEXT NOT NULL, 
	data JSON NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(company_id) REFERENCES companies (id) ON DELETE CASCADE
)

;


CREATE TABLE competitors (
	id INTEGER NOT NULL, 
	company_id INTEGER NOT NULL, 
	name VARCHAR(200) NOT NULL, 
	url VARCHAR(500) NOT NULL, 
	kind VARCHAR(40) NOT NULL, 
	description TEXT NOT NULL, 
	why_relevant TEXT NOT NULL, 
	evidence_url VARCHAR(800) NOT NULL, 
	verified BOOLEAN NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(company_id) REFERENCES companies (id) ON DELETE CASCADE
)

;


CREATE TABLE internal_docs (
	id INTEGER NOT NULL, 
	company_id INTEGER NOT NULL, 
	filename VARCHAR(300) NOT NULL, 
	kind VARCHAR(20) NOT NULL, 
	label VARCHAR(200) NOT NULL, 
	uploaded_at DATETIME NOT NULL, 
	text TEXT NOT NULL, 
	analysis JSON NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(company_id) REFERENCES companies (id) ON DELETE CASCADE
)

;


CREATE TABLE interview_qa (
	id INTEGER NOT NULL, 
	company_id INTEGER NOT NULL, 
	q_no INTEGER NOT NULL, 
	theme VARCHAR(80) NOT NULL, 
	question TEXT NOT NULL, 
	rationale TEXT NOT NULL, 
	is_followup BOOLEAN NOT NULL, 
	answer TEXT NOT NULL, 
	skipped BOOLEAN NOT NULL, 
	answered BOOLEAN NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(company_id) REFERENCES companies (id) ON DELETE CASCADE
)

;


CREATE TABLE profile_facts (
	id INTEGER NOT NULL, 
	company_id INTEGER NOT NULL, 
	field VARCHAR(80) NOT NULL, 
	value TEXT NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	source_url VARCHAR(800) NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(company_id) REFERENCES companies (id) ON DELETE CASCADE
)

;


CREATE TABLE sources (
	id INTEGER NOT NULL, 
	company_id INTEGER NOT NULL, 
	category VARCHAR(20) NOT NULL, 
	type VARCHAR(30) NOT NULL, 
	name VARCHAR(300) NOT NULL, 
	url VARCHAR(1000) NOT NULL, 
	reason TEXT NOT NULL, 
	competitor_name VARCHAR(200) NOT NULL, 
	specificity FLOAT NOT NULL, 
	recency FLOAT NOT NULL, 
	credibility FLOAT NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	discovered_by VARCHAR(20) NOT NULL, 
	validation JSON NOT NULL, 
	last_checked DATETIME, 
	last_success DATETIME, 
	fail_count INTEGER NOT NULL, 
	last_error TEXT NOT NULL, 
	items_total INTEGER NOT NULL, 
	newest_item_at DATETIME, 
	etag VARCHAR(300) NOT NULL, 
	last_modified VARCHAR(300) NOT NULL, 
	page_hash VARCHAR(80) NOT NULL, 
	refresh_days INTEGER NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(company_id) REFERENCES companies (id) ON DELETE CASCADE
)

;


CREATE TABLE actions (
	id INTEGER NOT NULL, 
	company_id INTEGER NOT NULL, 
	brief_id INTEGER NOT NULL, 
	text TEXT NOT NULL, 
	reason TEXT NOT NULL, 
	owner VARCHAR(120) NOT NULL, 
	priority VARCHAR(20) NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(company_id) REFERENCES companies (id) ON DELETE CASCADE, 
	FOREIGN KEY(brief_id) REFERENCES briefs (id) ON DELETE CASCADE
)

;


CREATE TABLE raw_items (
	id INTEGER NOT NULL, 
	company_id INTEGER NOT NULL, 
	source_id INTEGER NOT NULL, 
	crawl_run_id INTEGER, 
	category VARCHAR(20) NOT NULL, 
	url VARCHAR(1500) NOT NULL, 
	url_norm VARCHAR(1500) NOT NULL, 
	title TEXT NOT NULL, 
	published_at DATETIME, 
	discovered_at DATETIME NOT NULL, 
	content_hash VARCHAR(80) NOT NULL, 
	text TEXT NOT NULL, 
	snippet TEXT NOT NULL, 
	duplicate_of INTEGER, 
	version INTEGER NOT NULL, 
	analyzed BOOLEAN NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(company_id) REFERENCES companies (id) ON DELETE CASCADE, 
	FOREIGN KEY(source_id) REFERENCES sources (id) ON DELETE CASCADE
)

;


CREATE TABLE signals (
	id INTEGER NOT NULL, 
	company_id INTEGER NOT NULL, 
	item_id INTEGER NOT NULL, 
	category VARCHAR(20) NOT NULL, 
	competitor_name VARCHAR(200) NOT NULL, 
	what_happened TEXT NOT NULL, 
	happened_at DATETIME, 
	evidence_quote TEXT NOT NULL, 
	evidence_verified BOOLEAN NOT NULL, 
	verification_status VARCHAR(30) NOT NULL, 
	why_it_matters TEXT NOT NULL, 
	business_area VARCHAR(120) NOT NULL, 
	signal_type VARCHAR(20) NOT NULL, 
	suggested_action TEXT NOT NULL, 
	customer_language TEXT NOT NULL, 
	sentiment VARCHAR(20) NOT NULL, 
	alternatives_considered TEXT NOT NULL, 
	relevance FLOAT NOT NULL, 
	impact FLOAT NOT NULL, 
	urgency FLOAT NOT NULL, 
	source_reliability FLOAT NOT NULL, 
	evidence_strength FLOAT NOT NULL, 
	recency FLOAT NOT NULL, 
	novelty FLOAT NOT NULL, 
	score FLOAT NOT NULL, 
	why_ranked TEXT NOT NULL, 
	material BOOLEAN NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(company_id) REFERENCES companies (id) ON DELETE CASCADE, 
	FOREIGN KEY(item_id) REFERENCES raw_items (id) ON DELETE CASCADE
)

;
