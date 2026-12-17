-- A vehicle can have several occupants. Build one row per vehicle BEFORE counting vehicles.
CREATE TEMP TABLE occupants AS
SELECT crash_id, vehicle_id, count(*) AS linked,
       count(*) FILTER (WHERE severity <> 'Unknown') AS known,
       count(*) FILTER (WHERE severity IN ('Severe','Fatal')) AS serious,
       count(*) FILTER (WHERE severity='Fatal') AS fatalities
FROM people WHERE vehicle_id IS NOT NULL GROUP BY 1,2;

CREATE TEMP TABLE motors AS
SELECT v.day, v.crash_id, v.vehicle_type, v.maneuver, coalesce(o.known,0) AS known,
       coalesce(o.serious,0) AS serious, coalesce(o.fatalities,0) AS fatalities
FROM vehicles v LEFT JOIN occupants o USING (crash_id,vehicle_id)
WHERE v.vehicle_id IS NOT NULL;

CREATE VIEW vehicle_daily AS
SELECT day,vehicle_type,maneuver,count(*) AS units,sum(known)::BIGINT AS known,
       sum(serious)::BIGINT AS serious,sum(fatalities)::BIGINT AS fatalities
FROM motors GROUP BY 1,2,3;

-- Count each crash only once for a selected type and once for the all-types view.
CREATE VIEW crash_daily AS
SELECT day, CASE WHEN grouping(vehicle_type)=1 THEN '*' ELSE vehicle_type END AS vehicle_type,
       count(DISTINCT crash_id) AS crashes
FROM motors GROUP BY GROUPING SETS ((day, vehicle_type), (day));

-- Keep pedestrians and cyclists even when they have no motor-vehicle ID.
CREATE VIEW people_daily AS
WITH enriched AS (
  SELECT p.day, p.person_type, p.severity,
    CASE WHEN age IS NULL THEN 'Unknown' WHEN age<18 THEN '0–17'
         WHEN age<25 THEN '18–24' WHEN age<35 THEN '25–34' WHEN age<45 THEN '35–44'
         WHEN age<55 THEN '45–54' WHEN age<65 THEN '55–64' ELSE '65+' END AS age_group,
    CASE
      WHEN v.vehicle_id IS NOT NULL AND p.person_type IN ('DRIVER','PASSENGER')
           AND equipment IN ('SAFETY BELT USED','SAFETY BELT NOT USED') THEN 'Seat belt'
      WHEN equipment IN ('HELMET USED','HELMET NOT USED','BICYCLE HELMET (PEDACYCLIST INVOLVED ONLY)',
                         'DOT COMPLIANT MOTORCYCLE HELMET','NOT DOT COMPLIANT MOTORCYCLE HELMET')
           THEN 'Helmet'
      WHEN starts_with(equipment,'CHILD RESTRAINT') AND equipment NOT LIKE '%IMPROPERLY%'
           THEN 'Child restraint'
      ELSE NULL END AS gear,
    CASE WHEN equipment LIKE '%NOT USED' THEN 'Not used' ELSE 'Used' END AS use_status
  FROM people p LEFT JOIN vehicles v USING(crash_id,vehicle_id)
)
SELECT day,person_type,age_group,severity,gear,IF(gear IS NULL,NULL,use_status) AS use_status,
       count(*) AS persons FROM enriched GROUP BY ALL;
