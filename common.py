"""Shared native widgets, paths and global SDR appearance controls."""
import math
import os
from pathlib import Path
import gi
gi.require_version('Gtk','4.0')
gi.require_version('Adw','1')
from gi.repository import Adw,Gdk,Gio,GLib,Gtk

APP_ID='com.neg-zero.ColorMixer'
STATE=Path(os.environ.get('XDG_STATE_HOME',GLib.get_user_state_dir()))/'color-mixer'
SPECS=[
 ('Exposure','Stops',-2,2,.01,0),
 ('Contrast','Midpoint contrast',.5,2,.01,1),
 ('Gamma','Higher values brighten midtones',.5,2,.01,1),
 ('Saturation','Global color strength',0,2,.01,1),
 ('Shadows','Lift or lower dark values',-.2,.2,.005,0),
 ('Red gain','Linear red channel',.5,1.5,.01,1),
 ('Green gain','Linear green channel',.5,1.5,.01,1),
 ('Blue gain','Linear blue channel',.5,1.5,.01,1),
 ('SDR White','Base reference white · custom brightness curve overrides this',80,400,.01,203),
 ('Hue','Shift all colors',-45,45,.01,0),
]
COLORS=('Red','Yellow','Green','Cyan','Blue','Magenta')
CONTROLS=[('Hue','Degrees',-30,30,.01,0),('Saturation','Color strength · 1.00 is unchanged',0,2,.01,1),('Brightness','Stops · 0.00 is unchanged',-1,1,.01,0)]
DEFAULTS=[float(s[5]) for s in SPECS]
DEFAULT_MIXER=[float(s[5]) for _ in COLORS for s in CONTROLS]
KEY='sdr-hdr-grading'
MIXER_KEY='sdr-hdr-color-mixer'

def checked(values,specs=SPECS):
 if len(values)!=len(specs) or not all(isinstance(v,(float,int)) and not isinstance(v,bool) and math.isfinite(v) and s[2]<=v<=s[3] for v,s in zip(values,specs)):
  raise ValueError('Profile contains invalid values')
 return [float(v) for v in values]

def checked_mixer(values):return checked(values,CONTROLS*6)

def replace_profile(entries,target,replacement):
 return [e for e in entries if tuple(e[:4])!=tuple(target)]+([replacement] if replacement is not None else [])

def precision(step):return 3 if step<.01 else 2
