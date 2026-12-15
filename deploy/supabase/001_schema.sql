-- gimi on Supabase. Applied to the project as migration "create_gimi_schema_and_tables".
--
-- Before this, run once (not in a migration, so the password is not stored in history):
--   create role gimi_app with login password '<a long random password>'
--     nosuperuser nocreatedb nocreaterole noinherit;
--   grant gimi_app to postgres;
--
-- gimi keeps its tables in a schema of its own. Supabase's Data API exposes
-- only the "public" schema, so these tables are not reachable through it.
create schema if not exists gimi;

create table gimi.access_requests (
	id serial not null, 
	created_at timestamp with time zone not null, 
	email varchar(254) not null, 
	firm varchar(120) default '' not null, 
	note varchar(1000) default '' not null, 
	primary key (id)
);

create table gimi.api_keys (
	id varchar(40) not null, 
	name varchar(80) not null, 
	prefix varchar(16) not null, 
	key_hash varchar(64) not null, 
	role varchar(10) default 'user' not null, 
	rate_per_min integer, 
	created_at timestamp with time zone not null, 
	revoked_at timestamp with time zone, 
	primary key (id), 
	unique (key_hash)
);

create table gimi.scans (
	id varchar(40) not null, 
	key_id varchar(40), 
	created_at timestamp with time zone not null, 
	is_demo boolean default false not null, 
	source_url varchar(2048), 
	source_domain varchar(255), 
	trust_tier varchar(10) not null, 
	verdict varchar(8) not null, 
	risk float not null, 
	latency_ms float not null, 
	reasons json not null, 
	findings json not null, 
	claims json not null, 
	content_sha256 varchar(64) not null, 
	preview varchar(600) default '' not null, 
	policy_version varchar(20) not null, 
	primary key (id)
);

create index ix_gimi_scans_created_at on gimi.scans (created_at);

create index ix_gimi_scans_key_id on gimi.scans (key_id);

create index ix_gimi_scans_source_domain on gimi.scans (source_domain);

create index ix_gimi_scans_verdict on gimi.scans (verdict);

-- The application connects as gimi_app, which owns the schema and tables and nothing else.
alter schema gimi owner to gimi_app;
alter table gimi.access_requests owner to gimi_app;
alter table gimi.api_keys owner to gimi_app;
alter table gimi.scans owner to gimi_app;

-- Defence in depth: row level security on, with no policies. The owner (gimi_app)
-- is not subject to it; every other role is denied even if it is later granted access.
alter table gimi.access_requests enable row level security;
alter table gimi.api_keys enable row level security;
alter table gimi.scans enable row level security;

revoke all on schema gimi from public;
revoke all on all tables in schema gimi from public, anon, authenticated;
