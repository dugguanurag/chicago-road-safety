"""Small test fixtures kept in memory or a temporary folder, never in the two sources."""
import tempfile
import unittest
from pathlib import Path
from dashboard import queries
from pipeline.common import db, export
from pipeline.transform import transform
from pipeline.worker import warnings

VEHICLES = """SELECT * FROM (VALUES
 ('11','a','2022-01-03','DRIVER','20','PASSENGER','TURNING LEFT'),
 ('12','a','2022-01-03','DRIVER','21','PICKUP','STRAIGHT AHEAD'),
 ('13','b','2022-02-02','DRIVER','22','PICKUP','BACKING'))
 AS t(crash_unit_id,crash_record_id,crash_date,unit_type,vehicle_id,vehicle_type,maneuver)"""
PEOPLE = """SELECT * FROM (VALUES
 ('O1','a','2022-01-03','DRIVER','20','30','NO INDICATION OF INJURY','SAFETY BELT USED'),
 ('P2','a','2022-01-03','PASSENGER','20','25','FATAL','SAFETY BELT NOT USED'),
 ('O3','a','2022-01-03','DRIVER','21','18','INCAPACITATING INJURY','USAGE UNKNOWN'),
 ('O4','b','2022-02-02','PEDESTRIAN',NULL,NULL,'REPORTED, NOT EVIDENT',NULL),
 ('O5','b','2022-02-02','DRIVER','22','55',NULL,NULL))
 AS t(person_id,crash_record_id,crash_date,person_type,vehicle_id,age,injury_classification,safety_equipment)"""


class Pipeline(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.parts = self.root / 'bronze' / 'people'
        with db() as c:
            export(c, VEHICLES, self.root / 'bronze' / 'vehicles' / 'v.parquet')
            export(c, PEOPLE, self.parts / 'a.parquet')

    def add(self, query):
        with db() as c:
            export(c, query, self.parts / 'additional.parquet')

    def test_many_occupants_no_cartesian_product(self):
        m = transform(self.root)
        self.assertEqual((m['motor_vehicles'],m['motor_crashes'],m['unknown_injury']),(3,2,1))
        with queries.connect(self.root / 'gold') as c:
            bounds,_ = queries.filters(c,'vehicle')
            k, _, _, trend = queries.vehicle(c,*bounds,'*')
            self.assertEqual(k,(2,3,2/3,1))
            self.assertEqual(len(trend),2)
        with queries.connect(self.root / 'gold') as c:
            k,_,_,_ = queries.vehicle(c,*bounds,'PASSENGER')
            self.assertEqual(k,(1,1,.5,1))
        with queries.connect(self.root / 'gold') as c:
            k,_,sev,gear = queries.people(c,*bounds,'*')
            self.assertEqual(k,(5,.75,1,None))
            self.assertTrue((sev.groupby('person_type').share.sum()==1).all())
            self.assertEqual(gear.n.sum(),2)

    def test_new_column_and_replay(self):
        self.add(f"SELECT *, 'new' AS unexpected FROM ({PEOPLE})")
        m = transform(self.root)
        self.assertIn('unexpected',m['extra_columns']['people'])
        self.assertEqual(m['people']['valid'],5)
        self.assertEqual(m['people']['duplicate_pct'],50)
        self.assertIn('high duplication',' '.join(warnings(m)))

    def test_missing_field(self):
        self.add(f"SELECT * EXCLUDE(age) FROM ({PEOPLE})")
        with self.assertRaisesRegex(ValueError,'missing required columns'):
            transform(self.root)

    def test_bad_values_quarantined(self):
        self.add(f"SELECT * REPLACE('bad' AS age) FROM ({PEOPLE})")
        m=transform(self.root)
        self.assertEqual(m['people']['invalid'],5)
        self.assertEqual(m['people']['valid'],5)

    def test_conflicting_versions_stop_publish(self):
        self.add(f"SELECT * REPLACE('41' AS age) FROM ({PEOPLE})")
        with self.assertRaisesRegex(ValueError,'Conflicting'):
            transform(self.root)

    def test_mismatched_crash_id(self):
        self.add(f"SELECT * REPLACE('new' AS person_id,'b' AS crash_record_id) FROM ({PEOPLE}) WHERE person_id='P2'")
        m=transform(self.root)
        self.assertEqual(m['unmatched_vehicle_links'],1)
        self.assertEqual(m['people']['valid'],6)
        with queries.connect(self.root/'gold') as c:
            bounds,_=queries.filters(c,'vehicle')
            self.assertEqual(queries.vehicle(c,*bounds,'*')[0][3],1)
