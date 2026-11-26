"""Numerical checks for the preview's transfer functions and grading."""
import ctypes as C
import math
from pathlib import Path

lib=C.CDLL(str(Path(__file__).with_name('color.so')))
lib.grade.argtypes=[C.c_void_p,C.c_int,C.c_int,C.c_int,C.c_int,C.c_void_p,C.POINTER(C.c_float),C.c_int]
defaults=[0,1,1,1,0,1,1,1,203,0]
def grade(rgb,values=defaults,hdr=False):
    src=bytes(rgb);out=(C.c_float*4)();p=(C.c_float*10)(*values)
    lib.grade(src,1,1,3,3,out,p,int(hdr));return list(out)[:3]
def pq(nits):
    v=(nits/10000)**(2610/16384)
    return ((3424/4096+2413/128*v)/(1+2392/128*v))**(2523/32)

for v in [0,1,2,4,8,12,16,32,64,128,192,255]:
    actual=grade([v]*3)
    assert all(abs(x-v/255)<1/255 for x in actual),(v,actual)
white=grade([255]*3,hdr=True)
assert all(abs(v-pq(203))<.0002 for v in white),white
black=grade([0]*3,hdr=True)
assert all(v<.00001 for v in black),black
values=defaults.copy();values[3]=0
gray=grade([240,70,20],values)
assert max(gray)-min(gray)<.00001,gray
values=defaults.copy();values[0]=-1
assert grade([128]*3,values)[0]<grade([128]*3)[0]
# Saturation must reach beyond sRGB red in HDR, rather than merely brighten it.
normal_red=grade([255,0,0],hdr=True)
values=defaults.copy();values[3]=2
wide_red=grade([255,0,0],values,True)
assert normal_red[1]>.1 and normal_red[2]>.1,normal_red
assert wide_red[1]<.00001 and wide_red[2]<.00001,wide_red
assert all(abs(x-y)<.0002 for x,y in zip(grade([255]*3,values,True),white))
for index,(lo,hi) in enumerate([(-2,2),(.5,2),(.5,2),(0,2),(-.2,.2),(.5,1.5),(.5,1.5),(.5,1.5),(80,400)]):
    for value in [lo,hi]:
        values=defaults.copy();values[index]=value
        out=grade([255,70,8],values,True)
        assert all(math.isfinite(x) and 0<=x<=pq(1000)+.00001 for x in out),(index,value,out)
print('Neutral SDR, absolute HDR white/black, grayscale, exposure and all slider extremes pass')

lib.grade_hdr.argtypes=[C.c_void_p,C.c_int,C.c_int,C.c_void_p,C.POINTER(C.c_float),C.c_int]
def grade_float(planar,values=defaults):
    src=(C.c_float*len(planar))(*planar);out=(C.c_float*4)();p=(C.c_float*10)(*values)
    lib.grade_hdr(src,1,1,out,p,1);return list(out)[:3]
assert all(abs(x-y)<.0003 for x,y in zip(grade_float([0,0,1]),grade([255,0,0],hdr=True)))
assert all(abs(x-pq(203*4))<.0003 for x in grade_float([4]*3))
low=grade_float([.000001]*3);higher=grade_float([.000002]*3)
assert all(a<b for a,b in zip(low,higher)),(low,higher)
levels=[grade_float([i/1023]*3)[0] for i in range(1024)]
assert len(set(levels))==1024, len(set(levels))
print('Float HDR input preserves highlights, near-black precision and 1024 distinct gray levels')
values=defaults.copy();values[9]=-20
shifted=grade([255,0,0],values)
assert shifted[2]>.05 and shifted[1]<.01,shifted
assert max(grade([128]*3,values))-min(grade([128]*3,values))<.00001
print('Hue changes red toward magenta and leaves gray neutral')
