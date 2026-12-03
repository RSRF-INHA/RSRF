import unittest
import numpy as np
import pandas as pd
from run_factorial import evaluate
from run_seasonal import make_groups, forecast_arrays, summary

class SeasonalTests(unittest.TestCase):
    def test_calendar_groups(self):
        t=pd.DatetimeIndex(['2024-04-01','2024-06-01','2024-12-01','2025-01-01','2025-02-01','2025-03-01','2025-04-01','2025-05-01','2025-12-01'],tz='Asia/Seoul')
        groups={name:(mask,full) for name,_,mask,_,full in make_groups(t)}
        self.assertEqual(groups['2024_spring'][0].sum(),1)
        self.assertFalse(groups['2024_spring'][1])
        self.assertEqual(groups['2025_winter'][0].sum(),3)
        self.assertTrue(groups['2025_winter'][1])
        self.assertEqual(groups['winter_2024_2025'][0].sum(),3)
        self.assertEqual(groups['2025_AprDec'][0].sum(),3)
    def test_summary_matches_original(self):
        rng=np.random.default_rng(42)
        n,k,h=8,16,6
        current=np.full(n,20.)
        point=rng.normal(22,4,(n,h))
        y=np.maximum(0,rng.normal(22,7,(n,h)))
        y[0,2]=35.;y[1,2]=5.
        event=(y[:,:3].max(1)-current>=9).astype(int)
        residuals=rng.normal(0,8,(32,h));indices=rng.integers(0,32,(n,k));p=rng.uniform(.1,.7,n)
        for gate in (False,True):
            reference,_=evaluate(point,y,current,event,residuals,indices,p,gate,9,3)
            arrays=forecast_arrays(point,y,current,residuals,indices,p,gate,9,3)
            result,_=summary(point,y,current,event,p,arrays,np.ones(n,bool),9,3)
            for key in reference:
                np.testing.assert_allclose(reference[key],result[key],rtol=1e-12,atol=1e-12,err_msg=key)

if __name__=='__main__':unittest.main()
