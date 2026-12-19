from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

import blend
from forecast_log import KST,snapshot,write_snapshot,read_prices
from test_forecast_log import sample


class TestBlend(unittest.TestCase):
    def test_recent_context_only(self):
        sample_ids=blend.context(np.arange(0,24000,2))
        self.assertEqual(len(set(sample_ids)),800)
        self.assertEqual((sample_ids[0],sample_ids[-1]),(8000,23998))
        self.assertTrue(np.all(np.diff(sample_ids)>0))
        with self.assertRaises(ValueError):
            blend.context(np.arange(50))

    def test_incomplete_or_bad_components(self):
        for bad in ([0],[-1],[10,20]):
            with self.assertRaises(ValueError):
                blend.combine(np.array([100]),np.array(bad))
        self.assertEqual(blend.combine(np.array([95000]),np.array([105000]))[0],97000)

    def test_archive(self):
        bundle=sample(97000)
        bundle['meta']['tabPFN']={'weight':20}
        bundle['est']['0'][0].extend([95000,105000])
        now=datetime(2026,12,19,13,tzinfo=KST)
        item=snapshot(bundle,now,1)
        self.assertEqual(item['rows'][0][1],[[84.95,1,97000,95000,105000]])
        with TemporaryDirectory() as tmp:
            lookup,_=read_prices(write_snapshot(item,Path(tmp)))
            self.assertEqual(list(lookup.values()),[97000])
        bundle['est']['0'][0][5]=99999
        with self.assertRaises(ValueError):
            snapshot(bundle,now,1)

    def test_invalid_model_rejected_before_loading(self):
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/blend.NAME
            path.write_bytes(b'invalid')
            with self.assertRaises(ValueError):
                blend.verified(path)

    def test_query_labels_excluded(self):
        data=np.arange(1400*112,dtype=np.float32).reshape(1400,112)
        target=np.zeros(1400)
        target[800:]=100
        with patch('blend.checkpoint'),patch('blend.verified'),patch('tabpfn.TabPFNRegressor') as cls:
            estimator=cls.return_value
            estimator.predict.side_effect=lambda rows,output_type:np.zeros(len(rows))
            prices=blend.tab_prices(data,np.full(1400,np.log(100)),target,np.arange(800),np.arange(800,1400))
            self.assertEqual(estimator.predict.call_count,2)
            self.assertTrue(np.all(estimator.fit.call_args.args[1]==0))
            self.assertTrue(np.all(prices==100))
