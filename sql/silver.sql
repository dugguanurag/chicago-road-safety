-- Source columns are projected as text by the reader. Preserve the raw payload in Bronze.
CREATE OR REPLACE MACRO clean(x) AS nullif(trim(x), '');
CREATE OR REPLACE MACRO category(x) AS coalesce(upper(clean(x)), 'UNKNOWN');
CREATE OR REPLACE MACRO day_of(x) AS coalesce(try_cast(x AS DATE),
    try_strptime(x,'%m/%d/%Y %I:%M:%S %p')::DATE);
CREATE OR REPLACE MACRO numeric_id(x) AS regexp_full_match(clean(x), '[0-9]+');

CREATE VIEW checked_vehicles AS
SELECT *, CASE
  WHEN NOT coalesce(numeric_id(crash_unit_id),false) THEN 'invalid unit ID'
  WHEN clean(crash_record_id) IS NULL THEN 'missing crash ID'
  WHEN day_of(crash_date) IS NULL THEN 'invalid date'
  WHEN clean(vehicle_id) IS NOT NULL AND NOT numeric_id(vehicle_id) THEN 'invalid vehicle ID'
  END AS reason
FROM raw_vehicles;

CREATE VIEW checked_people AS
SELECT *, CASE
  WHEN clean(person_id) IS NULL THEN 'missing person ID'
  WHEN clean(crash_record_id) IS NULL THEN 'missing crash ID'
  WHEN day_of(crash_date) IS NULL THEN 'invalid date'
  WHEN clean(vehicle_id) IS NOT NULL AND NOT numeric_id(vehicle_id) THEN 'invalid vehicle ID'
  WHEN clean(age) IS NOT NULL AND (NOT numeric_id(age) OR NOT coalesce(try_cast(age AS INT) BETWEEN 0 AND 110,false))
    THEN 'invalid age'
  WHEN category(injury_classification) NOT IN ('NO INDICATION OF INJURY','REPORTED, NOT EVIDENT',
    'NONINCAPACITATING INJURY','INCAPACITATING INJURY','FATAL','UNKNOWN') THEN 'unrecognized injury'
  END AS reason
FROM raw_people;

CREATE VIEW valid_vehicles AS
SELECT clean(crash_unit_id) AS unit_id, clean(crash_record_id) AS crash_id,
  day_of(crash_date) AS day, category(unit_type) AS unit_type, clean(vehicle_id) AS vehicle_id,
  category(vehicle_type) AS vehicle_type, category(maneuver) AS maneuver
FROM checked_vehicles WHERE reason IS NULL;

CREATE VIEW valid_people AS
SELECT clean(person_id) AS person_id, clean(crash_record_id) AS crash_id,
  day_of(crash_date) AS day, category(person_type) AS person_type, clean(vehicle_id) AS vehicle_id,
  try_cast(age AS INTEGER) AS age, category(safety_equipment) AS equipment,
  CASE category(injury_classification)
    WHEN 'NO INDICATION OF INJURY' THEN 'None'
    WHEN 'REPORTED, NOT EVIDENT' THEN 'Reported'
    WHEN 'NONINCAPACITATING INJURY' THEN 'Minor'
    WHEN 'INCAPACITATING INJURY' THEN 'Severe'
    WHEN 'FATAL' THEN 'Fatal'
    ELSE 'Unknown' END AS severity
FROM checked_people WHERE reason IS NULL;
