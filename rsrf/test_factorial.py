import unittest
import numpy as np
from run_factorial import reweight, weighted_summary


class FactorialTests(unittest.TestCase):
    def test_event_mass_and_fallback(self):
        events=np.array([[1,1,0,0],[0,0,0,0],[1,1,1,1]],dtype=bool)
        p=np.array([.7,.3,.4])
        w,ok=reweight(events,p)
        np.testing.assert_allclose(w.sum(1),1)
        np.testing.assert_array_equal(ok,[True,False,False])
        np.testing.assert_allclose((w*events).sum(1),[.7,0,1])
        np.testing.assert_allclose(w[1:],.25)

    def test_weighted_crps_against_pairwise(self):
        sc=np.array([[[0.,4.],[3.,1.],[5.,2.]]])
        w=np.array([[.1,.6,.3]])
        y=np.array([[2.,3.]])
        mean,median,lo,hi,crps=weighted_summary(sc,w,y)
        brute=(w[:,:,None]*np.abs(sc-y[:,None,:])).sum(1)-.5*(w[:,:,None,None]*w[:,None,:,None]*np.abs(sc[:,:,None,:]-sc[:,None,:,:])).sum((1,2))
        np.testing.assert_allclose(crps,brute)
        np.testing.assert_allclose(mean,[[3.3,1.6]])
        np.testing.assert_allclose(median,[[3.,1.]])
        self.assertTrue(np.all(lo<=median))
        self.assertTrue(np.all(median<=hi))

if __name__=='__main__':unittest.main()
