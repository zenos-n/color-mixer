#!/usr/bin/env python3
"""Per-monitor SDR appearance controls for the optional Mutter grading backend."""
import concurrent.futures,json,os,shlex,shutil,signal,sys,tempfile
from pathlib import Path
from common import *
from backend import settings_schema,parse_monitors
from curve import CurveEditor,CURVE_KEY,checked_curve

class Live(Adw.Application):
 def __init__(self,monitors=None):
  super().__init__(application_id=APP_ID,flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
  self.fixture_monitors=monitors;self.pending=0;self.syncing=False;self.target=None
  self.originals={};self.drafts={};self.kept=set();self.mirror=None;self.shortcut=None
  self.pool=concurrent.futures.ThreadPoolExecutor(max_workers=1);self.closing=False;self.dirty=False;self.saving=False;self.close_after_save=False
  self.show_curve_when_ready="--brightness-curve" in sys.argv
  self.started=False;self.controls=[];self.mixer_controls=[];self.reference_windows=[];self.reference_generation=0
  for name,callback in [('toggle-panel',self.toggle_panel),('start-mirror',self.start_mirror),('show-sheet',self.show_sheet),('open-image',self.open_image)]:
   action=Gio.SimpleAction.new(name,None);action.connect('activate',lambda *_args,cb=callback:cb());self.add_action(action)

 def do_activate(self):
  if self.started:self.window.present();return
  self.started=True
  Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_DARK)
  self.window=Adw.ApplicationWindow(application=self,title='Color Mixer',default_width=760,default_height=780)
  self.toast=Adw.ToastOverlay();self.window.set_content(self.toast)
  self.toolbar=Adw.ToolbarView();self.toast.set_child(self.toolbar)
  self.header=Adw.HeaderBar();self.toolbar.add_top_bar(self.header)
  self.status=Gtk.Label(label='Loading display controls…',wrap=True)
  self.toolbar.set_content(self.status)
  self.window.connect('close-request',self.close)
  self.window.add_tick_callback(lambda *_:(GLib.idle_add(self.load),False)[1])
  self.window.present()
  key=Gtk.EventControllerKey();key.connect('key-pressed',lambda _c,k,*_:self.toggle_key(k));self.window.add_controller(key)
  GLib.unix_signal_add(GLib.PRIORITY_DEFAULT,signal.SIGTERM,self.close)

 def load(self):
  def complete(future):
   try:GLib.idle_add(self.loaded,future.result(),None)
   except Exception as error:GLib.idle_add(self.loaded,None,str(error))
  self.pool.submit(settings_schema).add_done_callback(complete)
  return False

 def loaded(self,schema,error):
  if self.closing:return False
  if error or not schema.has_key(KEY) or not schema.has_key(MIXER_KEY):
   self.status.set_label(error or 'The running GNOME compositor needs the optional SDR grading and six-color mixer patches.')
   return False
  self.settings=Gio.Settings.new_full(schema,None,None);self.settings.delay();self.has_curve=schema.has_key(CURVE_KEY);self.curve_values=None
  self.build_controls();self.install_shortcut()
  if self.fixture_monitors is not None:self.set_monitors(self.fixture_monitors)
  else:
   bus=self.get_dbus_connection()
   bus.signal_subscribe('org.gnome.Mutter.DisplayConfig','org.gnome.Mutter.DisplayConfig','MonitorsChanged','/org/gnome/Mutter/DisplayConfig',None,Gio.DBusSignalFlags.NONE,lambda *_:self.discover())
   self.discover()
  return False

 def discover(self):
  def done(bus,result):
   try:self.set_monitors(parse_monitors(bus.call_finish(result).unpack()))
   except (GLib.Error,ValueError,IndexError) as error:self.status.set_label('Could not read displays: '+str(error))
  self.get_dbus_connection().call('org.gnome.Mutter.DisplayConfig','/org/gnome/Mutter/DisplayConfig','org.gnome.Mutter.DisplayConfig','GetCurrentState',None,None,Gio.DBusCallFlags.NONE,3000,None,done)

 def build_controls(self):
  box=Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
  displays=Adw.PreferencesGroup(margin_start=18,margin_end=18,margin_top=12,margin_bottom=12)
  self.display_row=Adw.ComboRow(title='Adjust Display',model=Gtk.StringList.new([]))
  self.display_row.connect('notify::selected',lambda row,*_:self.select(row.get_selected()) if not self.syncing else None)
  displays.add(self.display_row)
  self.reference_row=Adw.ComboRow(title='Mirror To',model=Gtk.StringList.new([]))
  self.reference_row.connect('notify::selected',lambda row,*_:self.set_reference(row.get_selected()) if not self.syncing else None)
  displays.add(self.reference_row);box.append(displays)
  self.pages=Adw.ViewStack(vexpand=True)
  for name,title,icon in [('global','Global','preferences-system-symbolic'),('mixer','Color Mixer','applications-graphics-symbolic'),('curve','Brightness Curve','display-brightness-symbolic')]:
   scroll=Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
   page=Adw.PreferencesPage();scroll.set_child(page)
   self.pages.add_titled(scroll,name,title).set_icon_name(icon)
   if name=='global':
    self.global_group=Adw.PreferencesGroup(title='SDR Appearance',description='These controls affect eligible SDR content on the selected HDR display. Native HDR bypasses the grade. Use SDR White and Gamma to match desktop brightness between monitors.')
    page.add(self.global_group)
   elif name=='mixer':
    self.mixer_group=Adw.PreferencesGroup(title='Six-Color Mixer',description='Neighboring colors blend smoothly; neutral grays are protected.')
    page.add(self.mixer_group)
   else:
    self.curve_editor=CurveEditor(self.curve_changed,self.has_curve);page.add(self.curve_editor)
  if self.show_curve_when_ready:self.pages.set_visible_child_name('curve')
  self.header.set_title_widget(Adw.ViewSwitcher(stack=self.pages,policy=Adw.ViewSwitcherPolicy.WIDE))
  menu=Gio.Menu();menu.append('Show SDR Test Sheet','app.show-sheet');menu.append('Open SDR Image…','app.open-image')
  reference=Gtk.MenuButton(icon_name='image-x-generic-symbolic',menu_model=menu,tooltip_text='Show SDR comparison images on all displays')
  self.header.pack_start(reference)
  box.append(self.pages)
  self.status=Gtk.Label(label='Reading displays…',wrap=True,margin_start=18,margin_end=18,margin_top=8,margin_bottom=8)
  box.append(self.status);self.toolbar.set_content(box)
  buttons=Gtk.Box(spacing=6,margin_start=12,margin_end=12,margin_top=8,margin_bottom=8,homogeneous=True)
  for title,callback in [('Restore',self.restore),('Mirror Window…',self.start_mirror),('Keep Changes',self.save)]:
   button=Gtk.Button(label=title);button.connect('clicked',lambda *_args,cb=callback:cb());buttons.append(button)
   if title=='Keep Changes':button.add_css_class('suggested-action')
  self.toolbar.add_bottom_bar(buttons)
  self.values=DEFAULTS.copy();self.mixer_values=DEFAULT_MIXER.copy();self.sections=[]
  # Build one small group per frame so cold GTK layout never blocks the entire UI.
  work=[('global',i) for i in range(len(SPECS))]+[('band',i) for i in range(6)]
  def add():
   if self.closing:return False
   kind,index=work.pop(0)
   if kind=='global':self.controls.append(self.add_control(self.global_group,SPECS[index],self.values[index],self.changed,index))
   else:
    section=Adw.ExpanderRow(title=COLORS[index]);self.mixer_group.add(section);self.sections.append(section)
    for component,spec in enumerate(CONTROLS):
     i=3*index+component;self.mixer_controls.append(self.add_control(section,spec,self.mixer_values[i],self.mixer_changed,i,COLORS[index]))
   return bool(work)
  GLib.timeout_add(16,add)

 def add_control(self,group,spec,value,callback,index,prefix=''):
  title,description,lo,hi,step,_=spec
  row=Adw.ActionRow(title=title,subtitle=description)
  adjustment=Gtk.Adjustment(value=value,lower=lo,upper=hi,step_increment=step,page_increment=step)
  scale=Gtk.Scale(orientation=Gtk.Orientation.HORIZONTAL,adjustment=adjustment,draw_value=False,width_request=120,valign=Gtk.Align.CENTER)
  scale.set_round_digits(precision(step));scale.update_property([Gtk.AccessibleProperty.LABEL],[(prefix+' '+title).strip()])
  spin=Gtk.SpinButton(adjustment=adjustment,digits=precision(step),numeric=True,valign=Gtk.Align.CENTER,update_policy=Gtk.SpinButtonUpdatePolicy.IF_VALID)
  spin.set_width_chars(6);spin.update_property([Gtk.AccessibleProperty.LABEL],[(prefix+' '+title+' value').strip()])
  row.add_suffix(scale);row.add_suffix(spin)
  if isinstance(group,Adw.ExpanderRow):group.add_row(row)
  else:group.add(row)
  adjustment.connect('value-changed',callback,index)
  return adjustment

 def set_monitors(self,monitors):
  if self.closing:return
  previous=self.target
  self.monitors=monitors;self.syncing=True
  labels=Gtk.StringList.new([m['label']+('' if m['hdr'] else ' · HDR off') for m in monitors])
  self.display_row.set_model(labels);self.reference_row.set_model(labels)
  if not monitors:self.syncing=False;self.status.set_label('No active displays');return
  index=next((i for i,m in enumerate(monitors) if tuple(m['spec'])==previous),next((i for i,m in enumerate(monitors) if m.get('primary')),0))
  self.display_row.set_selected(index)
  reference=next((i for i in range(len(monitors)) if i!=index),index)
  self.reference_row.set_selected(reference);self.syncing=False;self.set_reference(reference);self.select(index)

 def set_reference(self,index):
  if index<len(self.monitors):self.mirror_connector=self.monitors[index]['spec'][0]

 def select(self,index):
  if index>=len(self.monitors):return
  if self.target is not None and (self.pending or self.dirty):self.apply()
  monitor=self.monitors[index];target=tuple(monitor['spec'])
  if target not in self.originals:
   self.originals[target]={key:next((e for e in self.settings.get_value(key).unpack() if tuple(e[:4])==target),None) for key in [KEY,MIXER_KEY]+([CURVE_KEY] if self.has_curve else [])}
  self.target=target
  if target in self.drafts:
   v,m,c=self.drafts[target];self.values=list(v);self.mixer_values=list(m);self.curve_values=list(c) if c is not None else None
  else:
   original=self.originals[target]
   try:self.values=checked(original[KEY][4]) if original[KEY] else DEFAULTS.copy()
   except ValueError:self.values=DEFAULTS.copy();self.toast.add_toast(Adw.Toast.new('Invalid saved global profile; showing neutral controls'))
   try:self.mixer_values=checked_mixer(original[MIXER_KEY][4]) if original[MIXER_KEY] else DEFAULT_MIXER.copy()
   except ValueError:self.mixer_values=DEFAULT_MIXER.copy();self.toast.add_toast(Adw.Toast.new('Invalid saved mixer profile; showing neutral controls'))
   try:self.curve_values=checked_curve(original[CURVE_KEY][4]) if original.get(CURVE_KEY) else None
   except ValueError:self.curve_values=None;self.toast.add_toast(Adw.Toast.new('Invalid brightness curve; custom curve disabled'))
  self.curve_editor.set_values(self.curve_values)
  self.syncing=True
  for adjustment,value in zip(self.controls,self.values):adjustment.set_value(value)
  for adjustment,value in zip(self.mixer_controls,self.mixer_values):adjustment.set_value(value)
  self.syncing=False
  self.global_group.set_sensitive(monitor['hdr']);self.mixer_group.set_sensitive(monitor['hdr']);self.curve_editor.set_sensitive(monitor['hdr'])
  self.status.set_label('Live · '+monitor['label'] if monitor['hdr'] else 'Enable HDR on this display to use SDR appearance grading')

 def changed(self,adjustment,index):
  if self.syncing or self.target is None:return
  self.values[index]=adjustment.get_value();self.queue_apply()

 def mixer_changed(self,adjustment,index):
  if self.syncing or self.target is None:return
  self.mixer_values[index]=adjustment.get_value();self.queue_apply()

 def curve_changed(self,values):
  if self.syncing or self.target is None:return
  self.curve_values=values;self.queue_apply()

 def queue_apply(self):
  self.dirty=True;self.kept.discard(self.target);self.status.set_label('Applying…')
  if self.pending:GLib.source_remove(self.pending)
  self.pending=GLib.timeout_add(50,self.apply)

 def write(self,key,target,entry):
  entries=replace_profile(self.settings.get_value(key).unpack(),target,entry)
  if not self.settings.set_value(key,GLib.Variant('a(ssssad)',entries)):raise RuntimeError('The profile is locked by system policy')

 def apply(self):
  if self.pending:GLib.source_remove(self.pending);self.pending=0
  self.last_apply_ok=False
  if self.target is None:return False
  try:
   values=checked(self.values);mixer=checked_mixer(self.mixer_values);curve=checked_curve(self.curve_values)
   self.write(KEY,self.target,(*self.target,values));self.write(MIXER_KEY,self.target,(*self.target,mixer))
   if self.has_curve:self.write(CURVE_KEY,self.target,(*self.target,curve) if curve is not None else None)
   self.settings.apply()
   self.last_apply_ok=True;self.dirty=False;self.drafts[self.target]=(values,mixer,curve);self.status.set_label('Live · '+self.target[2])
  except (ValueError,RuntimeError,GLib.Error) as error:self.settings.revert();self.status.set_label(str(error))
  return False

 def restore(self):
  if self.target is None:return
  if self.pending:GLib.source_remove(self.pending);self.pending=0
  for key,entry in self.originals[self.target].items():self.write(key,self.target,entry)
  self.settings.apply();self.dirty=False;self.drafts.pop(self.target,None);self.kept.discard(self.target)
  target=self.target;self.target=None;self.select(next(i for i,m in enumerate(self.monitors) if tuple(m['spec'])==target))

 def save(self):
  if self.target is None:return
  if self.saving:return
  self.apply()
  if not self.last_apply_ok:return
  snapshot={t:(v.copy(),m.copy(),c.copy() if c is not None else None) for t,(v,m,c) in self.drafts.items()}
  data={'version':1,'profiles':[{'monitor':list(t),'values':v,'mixer':m,'brightness_curve':c} for t,(v,m,c) in snapshot.items()]}
  if self.saving:return
  self.saving=True;self.status.set_label('Saving profiles…')
  def write_file():
   STATE.mkdir(parents=True,exist_ok=True)
   with tempfile.NamedTemporaryFile(mode='w',dir=STATE,delete=False) as f:
    json.dump(data,f,indent=2);f.write('\n');temporary=Path(f.name)
   temporary.replace(STATE/'profiles.json')
  def done(future):
   try:future.result();GLib.idle_add(saved,None)
   except Exception as error:GLib.idle_add(saved,str(error))
  def saved(error):
   self.saving=False
   if self.closing:return False
   if error:self.status.set_label('Could not save profiles: '+error)
   else:
    for target,values in snapshot.items():
     if self.drafts.get(target)==values:self.kept.add(target)
    self.status.set_label('Profiles saved · system-managed settings may override them on rebuild')
    self.toast.add_toast(Adw.Toast.new('Profiles saved'))
   if self.close_after_save:self.close()
   return False
  self.pool.submit(write_file).add_done_callback(done)

 def show_sheet(self):
  self.show_reference(None)

 def open_image(self):
  dialog=Gtk.FileDialog(title='Open SDR Comparison Image')
  filters=Gio.ListStore.new(Gtk.FileFilter)
  file_filter=Gtk.FileFilter();file_filter.set_name('SDR images');file_filter.add_mime_type('image/png');file_filter.add_mime_type('image/jpeg');filters.append(file_filter);dialog.set_filters(filters)
  def chosen(d,result):
   try:self.show_reference(Path(d.open_finish(result).get_path()))
   except GLib.Error:pass
  dialog.open(self.window,None,chosen)

 def show_reference(self,path):
  self.status.set_label('Loading SDR reference…');self.reference_generation+=1;generation=self.reference_generation
  def work():
   from references import reference_texture,test_sheet
   selected=path
   if selected is None:
    STATE.mkdir(parents=True,exist_ok=True);selected=STATE/'test-sheet.png';test_sheet(selected)
   return reference_texture(selected)
  def done(future):
   try:GLib.idle_add(display,future.result(),None)
   except Exception as error:GLib.idle_add(display,None,str(error))
  def display(texture,error):
   if self.closing or generation!=self.reference_generation:return False
   if error:self.status.set_label('Could not load reference: '+error);return False
   for window in self.reference_windows:window.destroy()
   self.reference_windows=[]
   monitors=Gdk.Display.get_default().get_monitors()
   for i in range(monitors.get_n_items()):
    monitor=monitors.get_item(i)
    window=Adw.ApplicationWindow(application=self,title='SDR Reference · '+(monitor.get_model() or monitor.get_connector()),default_width=1000,default_height=700)
    picture=Gtk.Picture(paintable=texture,can_shrink=True,content_fit=Gtk.ContentFit.CONTAIN)
    view=Adw.ToolbarView();header=Adw.HeaderBar();view.add_top_bar(header);view.set_content(picture);window.set_content(view)
    key=Gtk.EventControllerKey();key.connect('key-pressed',lambda _c,k,*_:self.toggle_key(k));window.add_controller(key)
    window.present();window.fullscreen_on_monitor(monitor);self.reference_windows.append(window)
   self.window.present();self.status.set_label('Same SDR image on all displays · Insert toggles the controls')
   return False
  self.pool.submit(work).add_done_callback(done)

 def toggle_key(self,key):
  if key!=Gdk.KEY_Insert:return False
  self.toggle_panel();return True

 def toggle_panel(self):
  if self.window.get_visible():self.window.set_visible(False)
  else:self.window.present()

 def install_shortcut(self):
  source=Gio.SettingsSchemaSource.get_default();media=source.lookup('org.gnome.settings-daemon.plugins.media-keys',True);custom=source.lookup('org.gnome.settings-daemon.plugins.media-keys.custom-keybinding',True)
  executable=shutil.which('gapplication')
  if not media or not custom or not executable:return
  self.media_keys=Gio.Settings.new_full(media,None,None);self.shortcut_path='/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/color-mixer/'
  paths=self.media_keys.get_strv('custom-keybindings')
  for path in paths:
   setting=Gio.Settings.new_full(custom,None,path)
   if path!=self.shortcut_path and setting.get_string('binding')=='Insert':
    self.toast.add_toast(Adw.Toast.new('Insert is already assigned; existing shortcut preserved'));return
  self.shortcut=Gio.Settings.new_full(custom,None,self.shortcut_path)
  self.shortcut_original={key:self.shortcut.get_user_value(key) for key in ['name','command','binding']};self.shortcut_existed=self.shortcut_path in paths
  if APP_ID+' toggle-panel' in self.shortcut.get_string('command'):
   self.shortcut_existed=False;self.shortcut_original={k:None for k in self.shortcut_original}
  self.shortcut.set_string('name','Color Mixer controls');self.shortcut.set_string('command',shlex.join([executable,'action',APP_ID,'toggle-panel']));self.shortcut.set_string('binding','Insert')
  self.media_keys.set_strv('custom-keybindings',[p for p in paths if p!=self.shortcut_path]+[self.shortcut_path])

 def start_mirror(self):
  if self.target is None:return
  if self.mirror:self.mirror.start();return
  if getattr(self,'mirror_preparing',False):return
  self.mirror_preparing=True;self.status.set_label('Preparing window sharing…')
  def create():
   from mirror import Mirror
   return Mirror(self)
  def ready(future):
   try:GLib.idle_add(start,future.result(),None)
   except Exception as error:GLib.idle_add(start,None,str(error))
  def start(mirror,error):
   self.mirror_preparing=False
   if self.closing:
    if mirror:mirror.close()
   elif error:self.status.set_label(str(error))
   else:self.mirror=mirror;mirror.start()
   return False
  self.pool.submit(create).add_done_callback(ready)

 def close(self,*_):
  if self.closing:return False
  if self.saving:
   self.close_after_save=True;self.status.set_label('Finishing profile save…');return True
  self.closing=True
  if self.pending:GLib.source_remove(self.pending);self.pending=0
  if hasattr(self,'settings'):
   for target,original in self.originals.items():
    if target in self.drafts and target not in self.kept:
     for key,entry in original.items():
      current=next((e for e in self.settings.get_value(key).unpack() if tuple(e[:4])==target),None)
      values=self.drafts[target][[KEY,MIXER_KEY,CURVE_KEY].index(key)]
      expected=(*target,values) if values is not None else None
      if current==expected:
       try:self.write(key,target,entry)
       except (GLib.Error,RuntimeError):pass
   self.settings.apply()
  self.quit();return False

 def do_shutdown(self):
  for window in self.reference_windows:window.destroy()
  if self.mirror:self.mirror.close()
  if self.shortcut:
   if not self.shortcut_existed:self.media_keys.set_strv('custom-keybindings',[p for p in self.media_keys.get_strv('custom-keybindings') if p!=self.shortcut_path])
   for key,value in self.shortcut_original.items():
    if value is None:self.shortcut.reset(key)
    else:self.shortcut.set_value(key,value)
  self.pool.shutdown(wait=False,cancel_futures=True)
  Adw.Application.do_shutdown(self)

if __name__=='__main__':Live().run([sys.argv[0]])
