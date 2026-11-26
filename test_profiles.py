import unittest
from common import DEFAULTS,DEFAULT_MIXER,checked,checked_mixer,replace_profile
from backend import parse_monitors

class Profiles(unittest.TestCase):
 def test_validation(self):
  self.assertEqual(checked(DEFAULTS),DEFAULTS)
  self.assertEqual(checked_mixer(DEFAULT_MIXER),DEFAULT_MIXER)
  for value in [float('nan'),float('inf'),True,-3]:
   bad=DEFAULTS.copy();bad[0]=value
   with self.assertRaises(ValueError):checked(bad)
  with self.assertRaises(ValueError):checked_mixer([0]*17)
 def test_isolation(self):
  a=('DP-1','AAA','A','001');b=('DP-2','BBB','B','002')
  entries=[(*a,DEFAULTS),(*b,DEFAULTS)]
  new=(*a,[1]+DEFAULTS[1:])
  self.assertEqual(replace_profile(entries,a,new),[entries[1],new])
  self.assertEqual(replace_profile(entries,a,None),[entries[1]])
 def test_active_monitors(self):
  a=('DP-1','AAA','A','001');b=('DP-2','BBB','B','002')
  state=(1,[(a,[],{'color-mode':1}),(b,[],{})],[(0,0,1,0,True,[a],{})],{})
  self.assertEqual(parse_monitors(state),[{'spec':a,'label':'A · DP-1','hdr':True,'primary':True}])
if __name__=='__main__':unittest.main()
