from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch,MagicMock

import numpy as np

import blend
from forecast_log import KST,snapshot,write_snapshot,read_prices
from test_forecast_log import sample


class TestBlend(unittest.TestCase):
    def test_disjoint_contexts(self):
        train=np.arange(0,24000,2)
        sample_ids,middle,older=blend.contexts(train,10000)
        self.assertEqual(len(set(sample_ids)),800)
        self.assertEqual((sample_ids[0],sample_ids[-1]),(8000,23998))
        self.assertEqual((middle[0],middle[-1]),(4000,7998))
        self.assertEqual((older[0],older[-1]),(0,3998))
        joined=np.concatenate((older,middle,sample_ids))
        self.assertTrue(np.all(np.diff(joined)>0))
        self.assertTrue(np.isin(joined,train).all())
        self.assertEqual(len(joined),2400)
        np.testing.assert_array_equal(sample_ids,train[-8000:][np.linspace(0,7999,800,dtype=int)])
        with self.assertRaises(ValueError):
            blend.context(np.arange(50))
        for invalid in (8200,11999):
            with self.assertRaises(ValueError):
                blend.contexts(train,invalid)
        with self.assertRaises(ValueError):
            blend.contexts(train[::-1],10000)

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
        data=np.arange(12600*112,dtype=np.float32).reshape(12600,112)
        target=np.zeros(12600)
        target[12000:]=100
        models=[MagicMock() for _ in range(3)]
        for model,value in zip(models,[.1,0.,-.1]):
            model.predict.side_effect=lambda rows,output_type,v=value:np.full(len(rows),v)
        tab=MagicMock()
        tab.TabPFNRegressor.side_effect=models
        with patch('blend.checkpoint'),patch('blend.verified'),patch.dict('sys.modules',{'tabpfn':tab,'torch':MagicMock()}):
            prices=blend.tab_prices(data,np.full(len(data),np.log(10000)),target,np.arange(12000),
                                    np.arange(12000,12600),recent=10000)
            for model in models:
                self.assertEqual(model.predict.call_count,2)
                self.assertEqual(model.fit.call_args.args[0].shape,(800,12))
                self.assertTrue(np.all(model.fit.call_args.args[1]==0))
            self.assertTrue(np.all(prices==round(10000*np.exp(.03))))
