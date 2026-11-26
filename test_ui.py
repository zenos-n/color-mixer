"""Run with private HOME, memory GSettings and COLOR_MIXER_TEST_SCHEMAS."""
import json,sys,time,traceback
from common import *
from backend import settings_schema
from curve import CURVE_KEY,DEFAULT_CURVE
from live import Live

a=('DP-1','AAA','Panel A','001');b=('DP-2','BBB','Panel B','002');c=('DP-3','CCC','Other','003')
monitors=[{'spec':s,'label':s[2],'hdr':True,'primary':i==0} for i,s in enumerate([a,b])]
settings=Gio.Settings.new_full(settings_schema(),None,None)
for key,values in [(KEY,DEFAULTS),(MIXER_KEY,DEFAULT_MIXER)]:settings.set_value(key,GLib.Variant('a(ssssad)',[(*a,values),(*c,values)]))
app=Live(monitors);app.set_application_id(APP_ID+'.Test')
start=time.monotonic();last=start;gaps=[];frames=[];failed=[];stage=0

def row(key,target):return next((x for x in settings.get_value(key).unpack() if tuple(x[:4])==target),None)
def pulse():
 global last
 now=time.monotonic();gaps.append((now-last)*1000);last=now;return True
GLib.timeout_add(16,pulse)
def check():
 global stage
 try:
  if not app.started:return True
  if not frames:
   app.window.add_tick_callback(lambda *_:(frames.append((time.monotonic()-start)*1000),False)[1]);frames.append(None)
  if len(app.controls)!=10 or len(app.mixer_controls)!=18:return True
  if stage==0:
   assert row(KEY,b) is None
   assert app.has_curve
   app.pages.set_visible_child_name('curve')
   app.curve_editor.enable.set_active(True)
   app.curve_editor.spins[0].set_value(10)
   app.apply();assert row(CURVE_KEY,a)[4][0]==10
   app.select(1);app.select(0);assert row(KEY,b) is None
   app.controls[0].set_value(.25);app.mixer_controls[0].set_value(-1.23)
   assert app.controls[9].get_step_increment()==.01 and app.mixer_controls[0].get_step_increment()==.01
   stage=1;return True
  if stage==1:
   if app.pending:return True
   assert row(KEY,a)[4][0]==.25 and row(MIXER_KEY,a)[4][0]==-1.23
   app.select(1);assert app.curve_values is None
   app.curve_editor.enable.set_active(True);app.curve_editor.spins[-1].set_value(500)
   app.controls[2].set_value(1.1);app.apply()
   assert row(CURVE_KEY,b)[4][-1]==500 and row(CURVE_KEY,a)[4][-1]==203
   assert row(KEY,b)[4][2]==1.1 and row(KEY,a)[4][0]==.25
   assert row(KEY,c)[4]==DEFAULTS
   app.select(0);assert app.values[0]==.25
   app.save();stage=2;return True
  if stage==2:
   if app.saving:return True
   saved=json.loads((STATE/'profiles.json').read_text());assert len(saved['profiles'])==2
   assert a in app.kept and b in app.kept
   app.select(1);app.controls[0].set_value(.4);app.apply();app.restore()
   assert row(KEY,b) is None and row(CURVE_KEY,b) is None
   app.select(0);app.controls[0].set_value(.6);app.apply()
   # A concurrent external write must survive closing our unsaved edit.
   external=DEFAULTS.copy();external[0]=.8
   settings.set_value(KEY,GLib.Variant('a(ssssad)',replace_profile(settings.get_value(KEY).unpack(),a,(*a,external))))
   app.close()
   assert row(KEY,a)[4][0]==.8 and row(KEY,b) is None
   assert row(KEY,c)[4]==DEFAULTS and row(MIXER_KEY,a)[4]==DEFAULT_MIXER and row(CURVE_KEY,a) is None
   assert max(gaps)<400,(max(gaps),gaps)
   assert next(x for x in frames if x is not None)<400,frames
   print(json.dumps({'first_frame_ms':frames[1:],'max_ui_gap_ms':max(gaps),'profiles_save_restore_isolation':'pass'}),flush=True)
   return False
 except Exception:
  failed.append(traceback.format_exc());print(failed[-1],flush=True);app.quit();return False
GLib.timeout_add(40,check)
GLib.timeout_add_seconds(15,lambda:(failed.append('timeout'),app.quit(),False)[2])
app.run([sys.argv[0]])
assert not failed,failed
