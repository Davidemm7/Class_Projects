-- Layer 7: Postgres bootstrap (SQLAlchemy also creates these on startup).
-- Kept for DBAs who provision the schema out-of-band.
CREATE TABLE IF NOT EXISTS employees (
  id SERIAL PRIMARY KEY,
  external_id VARCHAR(64) UNIQUE NOT NULL,
  full_name VARCHAR(200) NOT NULL,
  email VARCHAR(200) NOT NULL,
  country VARCHAR(2) DEFAULT 'PL',
  department VARCHAR(120) DEFAULT 'General',
  manager_external_id VARCHAR(64),
  annual_leave_entitlement INTEGER DEFAULT 26
);
CREATE INDEX IF NOT EXISTS ix_employees_email ON employees(email);
