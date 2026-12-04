-- Schema of a fresh leo.db made by main at 6b5c198 (before versioned migrations): schema version 1.
CREATE TABLE connections (
	id VARCHAR(36) NOT NULL, 
	user_id VARCHAR(36), 
	config JSON NOT NULL, 
	secret TEXT, 
	cooldown_until FLOAT NOT NULL, 
	PRIMARY KEY (id)
);
CREATE INDEX ix_connections_user_id ON connections (user_id);
CREATE TABLE settings (
	id INTEGER NOT NULL, 
	config JSON NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE quotas (
	name VARCHAR(200) NOT NULL, 
	request_limit INTEGER, 
	reset_at FLOAT NOT NULL, 
	PRIMARY KEY (name)
);
CREATE TABLE conversations (
	id VARCHAR(36) NOT NULL, 
	user_id VARCHAR(36), 
	title TEXT NOT NULL, 
	updated_at FLOAT NOT NULL, 
	active_run VARCHAR(36), 
	PRIMARY KEY (id)
);
CREATE INDEX ix_conversations_user_id ON conversations (user_id);
CREATE TABLE messages (
	id VARCHAR(36) NOT NULL, 
	conversation_id VARCHAR(36) NOT NULL, 
	role VARCHAR(20) NOT NULL, 
	content TEXT NOT NULL, 
	created_at FLOAT NOT NULL, 
	run_id VARCHAR(36), 
	PRIMARY KEY (id)
);
CREATE INDEX ix_messages_conversation_id ON messages (conversation_id);
CREATE TABLE runs (
	id VARCHAR(36) NOT NULL, 
	user_id VARCHAR(36), 
	request_id VARCHAR(100) NOT NULL, 
	conversation_id VARCHAR(36) NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	phase VARCHAR(40) NOT NULL, 
	mode VARCHAR(20) NOT NULL, 
	prompt TEXT NOT NULL, 
	created_at FLOAT NOT NULL, 
	updated_at FLOAT NOT NULL, 
	lease_owner VARCHAR(36), 
	lease_until FLOAT NOT NULL, 
	cancel_requested BOOLEAN NOT NULL, 
	state JSON NOT NULL, 
	output TEXT NOT NULL, 
	error TEXT, 
	usage JSON NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (request_id)
);
CREATE INDEX ix_runs_user_id ON runs (user_id);
CREATE INDEX ix_runs_conversation_id ON runs (conversation_id);
CREATE TABLE events (
	id INTEGER NOT NULL, 
	run_id VARCHAR(36) NOT NULL, 
	kind VARCHAR(40) NOT NULL, 
	data JSON NOT NULL, 
	created_at FLOAT NOT NULL, 
	PRIMARY KEY (id)
);
CREATE INDEX ix_events_run_id ON events (run_id);
CREATE TABLE calls (
	id VARCHAR(36) NOT NULL, 
	run_id VARCHAR(36) NOT NULL, 
	stage VARCHAR(80) NOT NULL, 
	provider VARCHAR(80) NOT NULL, 
	model VARCHAR(160) NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	input_tokens INTEGER NOT NULL, 
	output_tokens INTEGER NOT NULL, 
	reserved_tokens INTEGER NOT NULL, 
	reserved_cost FLOAT NOT NULL, 
	cost FLOAT NOT NULL, 
	estimated BOOLEAN NOT NULL, 
	created_at FLOAT NOT NULL, 
	elapsed_ms INTEGER, 
	PRIMARY KEY (id)
);
CREATE INDEX ix_calls_run_id ON calls (run_id);
CREATE TABLE skills (
	id VARCHAR(40) NOT NULL, 
	config JSON NOT NULL, 
	position INTEGER NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE users (
	id VARCHAR(36) NOT NULL, 
	username VARCHAR(80) NOT NULL, 
	password_hash VARCHAR(255) NOT NULL, 
	created_at FLOAT NOT NULL, 
	email VARCHAR(255), 
	display_name VARCHAR(120), 
	avatar_url TEXT, 
	PRIMARY KEY (id), 
	UNIQUE (username)
);
CREATE TABLE identities (
	id VARCHAR(36) NOT NULL, 
	user_id VARCHAR(36) NOT NULL, 
	provider VARCHAR(20) NOT NULL, 
	subject VARCHAR(255) NOT NULL, 
	email VARCHAR(255), 
	created_at FLOAT NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_identities_provider_subject UNIQUE (provider, subject)
);
CREATE INDEX ix_identities_user_id ON identities (user_id);
CREATE TABLE connectors (
	id VARCHAR(36) NOT NULL, 
	user_id VARCHAR(36) NOT NULL, 
	config JSON NOT NULL, 
	secret TEXT, 
	created_at FLOAT NOT NULL, 
	PRIMARY KEY (id)
);
CREATE INDEX ix_connectors_user_id ON connectors (user_id);
CREATE TABLE cli_logins (
	id VARCHAR(64) NOT NULL, 
	user_code VARCHAR(16) NOT NULL, 
	device_name VARCHAR(80) NOT NULL, 
	status VARCHAR(10) NOT NULL, 
	user_id VARCHAR(36), 
	token TEXT, 
	created_at FLOAT NOT NULL, 
	expires_at FLOAT NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (user_code)
);
CREATE TABLE cli_devices (
	id VARCHAR(36) NOT NULL, 
	user_id VARCHAR(36) NOT NULL, 
	name VARCHAR(80) NOT NULL, 
	token_hash VARCHAR(64) NOT NULL, 
	created_at FLOAT NOT NULL, 
	last_used_at FLOAT, 
	revoked_at FLOAT, 
	PRIMARY KEY (id), 
	UNIQUE (token_hash)
);
CREATE INDEX ix_cli_devices_user_id ON cli_devices (user_id);
CREATE TABLE cli_usage (
	id INTEGER NOT NULL, 
	user_id VARCHAR(36) NOT NULL, 
	device_id VARCHAR(36) NOT NULL, 
	session VARCHAR(64) NOT NULL, 
	model VARCHAR(160) NOT NULL, 
	connection VARCHAR(120) NOT NULL, 
	calls INTEGER NOT NULL, 
	input_tokens INTEGER NOT NULL, 
	output_tokens INTEGER NOT NULL, 
	cost FLOAT NOT NULL, 
	estimated BOOLEAN NOT NULL, 
	at FLOAT NOT NULL, 
	PRIMARY KEY (id)
);
CREATE INDEX ix_cli_usage_user_id ON cli_usage (user_id);
CREATE TABLE routers (
	user_id VARCHAR(36) NOT NULL, 
	url VARCHAR(255) NOT NULL, 
	secret TEXT NOT NULL, 
	created_at FLOAT NOT NULL, 
	PRIMARY KEY (user_id)
);
CREATE TABLE workspaces (
	id VARCHAR(36) NOT NULL, 
	user_id VARCHAR(36), 
	config JSON NOT NULL, 
	secret TEXT, 
	created_at FLOAT NOT NULL, 
	PRIMARY KEY (id)
);
CREATE INDEX ix_workspaces_user_id ON workspaces (user_id);
CREATE TABLE user_sessions (
	id VARCHAR(36) NOT NULL, 
	user_id VARCHAR(36) NOT NULL, 
	token_hash VARCHAR(255) NOT NULL, 
	expires_at FLOAT NOT NULL, 
	created_at FLOAT NOT NULL, 
	PRIMARY KEY (id)
);
CREATE UNIQUE INDEX ix_user_sessions_token_hash ON user_sessions (token_hash);
CREATE INDEX ix_user_sessions_user_id ON user_sessions (user_id);
CREATE UNIQUE INDEX ix_users_email ON users (email);
