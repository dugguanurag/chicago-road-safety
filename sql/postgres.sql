-- Append-friendly raw source. Business keys are validated in Silver.
CREATE TABLE IF NOT EXISTS vehicles (
  crash_unit_id text, crash_record_id text, crash_date text, unit_type text,
  vehicle_id text, vehicle_type text, maneuver text
);
CREATE TABLE IF NOT EXISTS source_revision (
  singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
  revision bigint NOT NULL, seeded boolean NOT NULL DEFAULT false
);
INSERT INTO source_revision (revision) VALUES (0) ON CONFLICT DO NOTHING;
CREATE OR REPLACE FUNCTION bump_revision() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    UPDATE source_revision SET revision = revision + 1;
    RETURN NULL;
END $$;
CREATE OR REPLACE TRIGGER vehicle_change
AFTER INSERT OR UPDATE OR DELETE OR TRUNCATE ON vehicles
FOR EACH STATEMENT EXECUTE FUNCTION bump_revision();
