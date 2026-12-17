import os
import unittest
from unittest.mock import patch
from streamlit.testing.v1 import AppTest
from pipeline.common import ROOT
from pipeline.source import verify_bundle


class Dashboard(unittest.TestCase):
    def test_source_bundle(self):
        verify_bundle()

    @patch.dict(os.environ, {'PREVIEW':'1'})
    def test_business_pages(self):
        app=AppTest.from_file(str(ROOT / 'app.py'),default_timeout=30).run()
        self.assertFalse(app.exception)
        self.assertEqual(len(app.get('plotly_chart')),3)
        self.assertEqual([x.value for x in app.metric],['497,791','989,422','0.66%','418'])
        self.assertEqual(len(app.date_input)+len(app.selectbox),2)
        app.selectbox[0].select('PICKUP').run()
        self.assertFalse(app.exception)
        self.assertNotEqual(app.metric[1].value,'989,422')
        app.segmented_control[0].set_value('Road user vulnerability').run()
        self.assertFalse(app.exception)
        self.assertEqual(len(app.get('plotly_chart')),3)
        self.assertEqual([x.value for x in app.metric],['1,084,112','9.98%','87.84%','72.24%'])
        app.selectbox[0].select('PEDESTRIAN').run()
        self.assertFalse(app.exception)
        self.assertEqual(app.metric[3].value,'—')
