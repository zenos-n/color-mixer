#!/usr/bin/env python3
"""Two-display, preview-only SDR/HDR appearance comparison."""
import concurrent.futures
import ctypes
import json
import math
import os
from pathlib import Path
import sys
import time
import subprocess
import shutil
if '--debug-colors' in sys.argv:
    os.environ['GDK_DEBUG']='color-mgmt'
import cairo
import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
gi.require_version('GdkPixbuf', '2.0')
from gi.repository import Adw, Gdk, GdkPixbuf, Gio, GLib, Graphene, Gsk, Gtk

ROOT = Path(__file__).resolve().parent
STATE = Path(os.environ.get('XDG_STATE_HOME', GLib.get_user_state_dir())) / 'color-compare'
STATE.mkdir(parents=True, exist_ok=True)
SPECS = [
    ('Exposure', 'Stops', -2, 2, .05, 0),
    ('Contrast', 'Midpoint contrast', .5, 2, .01, 1),
    ('Gamma', 'Higher values brighten midtones', .5, 2, .01, 1),
    ('Saturation', 'HDR values above 1 can extend beyond the sRGB gamut', 0, 2, .01, 1),
    ('Shadows', 'Lift or lower dark values', -.2, .2, .005, 0),
    ('Red gain', 'Linear red channel', .5, 1.5, .01, 1),
    ('Green gain', 'Linear green channel', .5, 1.5, .01, 1),
    ('Blue gain', 'Linear blue channel', .5, 1.5, .01, 1),
    ('HDR white', 'Nits · preview limited to 1000 nits', 80, 400, 1, 203),
    ('Hue', 'Red: negative shifts toward magenta; positive toward yellow', -45, 45, .01, 0),
]
DEFAULTS = [s[5] for s in SPECS]
def precision(step):
    return 3 if step<.01 else 2
FFMPEG=shutil.which('ffmpeg') or 'ffmpeg'
FFPROBE=shutil.which('ffprobe') or 'ffprobe'

from patterns import test_sheet

class ColorEngine:
    def __init__(self):
        self.lib=ctypes.CDLL(str(ROOT/'color.so'))
        self.lib.grade.argtypes=[ctypes.c_void_p,ctypes.c_int,ctypes.c_int,ctypes.c_int,ctypes.c_int,ctypes.c_void_p,ctypes.POINTER(ctypes.c_float),ctypes.c_int]
        self.lib.grade_hdr.argtypes=[ctypes.c_void_p,ctypes.c_int,ctypes.c_int,ctypes.c_void_p,ctypes.POINTER(ctypes.c_float),ctypes.c_int]
        self.cache={}
    def render(self, path, values, hdr):
        started=time.monotonic()
        if path not in self.cache:
            source_hdr=False
            if path.suffix.lower()=='.avif':
                result=subprocess.run([FFPROBE,'-v','error','-show_entries','stream=width,height,color_transfer,pix_fmt','-of','json',str(path)],check=True,capture_output=True,text=True,timeout=15)
                stream=json.loads(result.stdout)['streams'][0]
                source_hdr=stream.get('color_transfer')=='smpte2084'
            if source_hdr:
                width,height=stream['width'],stream['height'];factor=min(1,1920/width,1080/height)
                w=max(2,int(width*factor)//2*2);h=max(2,int(height*factor)//2*2)
                result=subprocess.run([FFMPEG,'-hide_banner','-loglevel','error','-threads','2','-i',str(path),'-vf',f'zscale=w={w}:h={h}:t=linear:p=bt709:m=gbr:npl=203,format=gbrpf32le','-frames:v','1','-filter_threads','2','-f','rawvideo','pipe:1'],capture_output=True,check=True,timeout=30)
                if len(result.stdout)!=w*h*12:raise ValueError('Incomplete HDR decode')
                self.cache[path]=(result.stdout,w,h,0,0,True)
            else:
                pix=GdkPixbuf.Pixbuf.new_from_file_at_scale(str(path),1920,1080,True)
                self.cache[path]=(pix.get_pixels(),pix.get_width(),pix.get_height(),pix.get_rowstride(),pix.get_n_channels(),False)
        data,w,h,stride,channels,source_hdr=self.cache[path]
        output=ctypes.create_string_buffer(w*h*16)
        params=(ctypes.c_float*len(SPECS))(*values)
        if source_hdr:self.lib.grade_hdr(data,w,h,output,params,int(hdr))
        else:self.lib.grade(data,w,h,stride,channels,output,params,int(hdr))
        return output.raw,w,h,(time.monotonic()-started)*1000,source_hdr

class ComparisonWindow(Adw.ApplicationWindow):
    def __init__(self, app, monitor, reference):
        super().__init__(application=app, title='Color Compare — '+('Reference' if reference else 'Preview'),default_width=1200,default_height=800)
        self.reference=reference
        self.overlay=Adw.ToastOverlay(); self.set_content(self.overlay)
        toolbar=Adw.ToolbarView();self.overlay.set_child(toolbar)
        header=Adw.HeaderBar();toolbar.add_top_bar(header)
        self.window_title=Adw.WindowTitle(title=(monitor.get_model() or monitor.get_connector())+' · '+('Reference' if reference else 'Preview'),subtitle='Unmodified SDR reference' if reference else 'Preview only · desktop settings stay unchanged')
        header.set_title_widget(self.window_title)
        fullscreen=Gtk.Button(icon_name='view-restore-symbolic',tooltip_text='Toggle fullscreen')
        fullscreen.connect('clicked',lambda *_:self.unfullscreen() if self.is_fullscreen() else self.fullscreen_on_monitor(monitor))
        header.pack_start(fullscreen)
        swap=Gtk.Button(label='Swap Displays',tooltip_text='Move the reference and preview to the opposite displays')
        swap.connect('clicked',lambda *_:app.swap_displays());header.pack_start(swap)
        self.bypass=Gtk.ToggleButton(label='Bypass',tooltip_text='Show the unadjusted image without losing your sliders')
        self.bypass.connect('toggled',lambda b:app.set_bypass(b.get_active()));header.pack_start(self.bypass)
        close=Gtk.Button(label='Close Both');close.connect('clicked',lambda *_:app.quit());header.pack_end(close)
        body=Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL);toolbar.set_content(body)
        panel=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=12,margin_start=12,margin_end=12,margin_top=12,margin_bottom=12,width_request=300)
        scroll=Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER,min_content_width=310)
        scroll.set_child(panel);body.append(scroll)
        group=Adw.PreferencesGroup(title='Image')
        self.source=Adw.ComboRow(title='Show',model=Gtk.StringList.new(app.names))
        self.source.connect('notify::selected',lambda r,*_:app.choose(r.get_selected()))
        group.add(self.source);panel.append(group)
        open_button=Gtk.Button(label='Open Image…');open_button.connect('clicked',lambda *_:app.open_image(self));panel.append(open_button)
        output=Adw.PreferencesGroup(title='Preview Output')
        self.output=Adw.ComboRow(title='Preview encoding',model=Gtk.StringList.new(['HDR · PQ / BT.2020','SDR · sRGB']))
        self.output.connect('notify::selected',lambda r,*_:app.set_output(r.get_selected()))
        output.add(self.output);panel.append(output)
        self.adjustments=[]
        tuning=Adw.PreferencesGroup(title='Preview Adjustments',description='Changes affect the preview only. The reference image stays unchanged.')
        next_index=[0]
        def next_control():
            i=next_index[0]
            title,description,lo,hi,step,default=SPECS[i]
            box=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,margin_top=8,margin_bottom=8,margin_start=12,margin_end=12)
            line=Gtk.Box();label=Gtk.Label(label=title,xalign=0,hexpand=True);line.append(label)
            adjustment=Gtk.Adjustment(value=app.values[i],lower=lo,upper=hi,step_increment=step,page_increment=step if title=='Hue' else step*10)
            digits=precision(step)
            value=Gtk.SpinButton(adjustment=adjustment,digits=digits,numeric=True,update_policy=Gtk.SpinButtonUpdatePolicy.IF_VALID)
            value.set_width_chars(6);value.set_tooltip_text('Type an exact value; press Enter to apply')
            value.update_property([Gtk.AccessibleProperty.LABEL],[title+' value'])
            line.append(value);box.append(line)
            scale=Gtk.Scale(orientation=Gtk.Orientation.HORIZONTAL,adjustment=adjustment,draw_value=False,hexpand=True)
            scale.set_round_digits(digits)
            scale.set_tooltip_text(description);scale.update_property([Gtk.AccessibleProperty.LABEL],[title])
            adjustment.connect('value-changed',lambda a,i=i,v=value:app.change(i,a.get_value()))
            box.append(scale);tuning.add(box);self.adjustments.append((adjustment,value))
            next_index[0]+=1
            return next_index[0]<len(SPECS)
        GLib.timeout_add(16,next_control)
        panel.append(tuning)
        buttons=Gtk.Box(spacing=6,homogeneous=True)
        reset=Gtk.Button(label='Reset');reset.connect('clicked',lambda *_:app.reset())
        save=Gtk.Button(label='Save Profile');save.add_css_class('suggested-action');save.connect('clicked',lambda *_:app.save())
        buttons.append(reset);buttons.append(save);panel.append(buttons)
        content=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=8,margin_top=12,margin_bottom=12,margin_end=12,hexpand=True)
        self.picture=Gtk.Picture(hexpand=True,vexpand=True,can_shrink=True,content_fit=Gtk.ContentFit.CONTAIN)
        self.picture.update_property([Gtk.AccessibleProperty.LABEL],['Color comparison image'])
        frame=Gtk.Frame(hexpand=True,vexpand=True);frame.set_child(self.picture);content.append(frame)
        self.status=Gtk.Label(label='Loading image…',xalign=0,wrap=True);self.status.add_css_class('caption');content.append(self.status)
        body.append(content)
        key=Gtk.EventControllerKey();key.connect('key-pressed',self.key_pressed);self.add_controller(key)
        self.connect('close-request',lambda *_:app.quit())
        self.present()
        if '--windowed' not in sys.argv:self.fullscreen_on_monitor(monitor)
    def key_pressed(self,_controller,keyval,*_):
        if keyval==Gdk.KEY_Escape:self.unfullscreen();return True
        return False

class App(Adw.Application):
    def __init__(self):
        super().__init__(application_id='com.neg-zero.ColorMixer.Compare',flags=Gio.ApplicationFlags.NON_UNIQUE)
        self.windows=[];self.values=DEFAULTS.copy();self.output=0;self.selected=0;self.syncing=False
        self.bypassed=False;self.swapped=False
        sources=[('Test Sheet',STATE/'test-sheet.png')]
        self.names=[name for name,p in sources];self.paths=[p for name,p in sources]
        self.pool=concurrent.futures.ThreadPoolExecutor(max_workers=1)
        self.engine=None;self.busy=False;self.generation=0;self.reference_path=None;self.render_times=[];self.gaps=[]
        self.restore_session='--restore-session' in sys.argv
    def do_activate(self):
        Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_DARK)
        monitors=Gdk.Display.get_default().get_monitors()
        displays=[monitors.get_item(i) for i in range(monitors.get_n_items())]
        if not displays:return
        aw=displays[0]
        dell=displays[-1]
        self.monitors=[aw,dell]
        self.windows=[ComparisonWindow(self,aw,False),ComparisonWindow(self,dell,True)]
        if self.restore_session:
            try:
                data=json.loads((STATE/'session.json').read_text())
                values=data['values']
                if len(values)==9:values=values+[0]
                if len(values)!=len(SPECS) or not all(isinstance(v,(int,float)) and math.isfinite(v) and s[2]<=v<=s[3] for v,s in zip(values,SPECS)):
                    raise ValueError('Invalid saved slider values')
                for i,v in enumerate(values):self.change(i,v)
                self.set_output(int(data['output']) if data['output'] in (0,1) else 0)
                self.choose(min(max(int(data['selected']),0),len(self.paths)-1))
            except (OSError,ValueError,KeyError,TypeError) as error:
                self.windows[0].overlay.add_toast(Adw.Toast.new('Could not restore preview: '+str(error)))
        self.last_tick=time.monotonic()
        def tick():
            now=time.monotonic();self.gaps.append((now-self.last_tick)*1000);self.last_tick=now;return True
        GLib.timeout_add(16,tick)
        self.queue_render()
        if '--self-test' in sys.argv:GLib.timeout_add(100,self.self_test)
    def choose(self,index):
        if self.syncing:return
        self.selected=index;self.syncing=True
        for w in self.windows:w.source.set_selected(index)
        self.syncing=False;self.queue_render()
    def set_output(self,index):
        if self.syncing:return
        self.output=index;self.syncing=True
        for w in self.windows:w.output.set_selected(index)
        self.syncing=False;self.queue_render()
    def set_bypass(self,value):
        if self.syncing:return
        self.bypassed=value;self.syncing=True
        for w in self.windows:w.bypass.set_active(value)
        self.syncing=False;self.queue_render()
    def swap_displays(self):
        self.swapped=not self.swapped
        monitors=self.monitors[::-1] if self.swapped else self.monitors
        for w,m in zip(self.windows,monitors):
            w.fullscreen_on_monitor(m)
            name=m.get_model() or m.get_connector()
            w.window_title.set_title(name+' · '+('Reference' if w.reference else 'Live Preview'))
    def change(self,index,value):
        if self.syncing:return
        value=round(value,precision(SPECS[index][4]))
        self.values[index]=value;self.syncing=True
        for w in self.windows:
            if index<len(w.adjustments):
                a,_entry=w.adjustments[index];a.set_value(value)
        self.syncing=False;self.queue_render()
    def reset(self):
        for i,value in enumerate(DEFAULTS):self.change(i,value)
    def queue_render(self):
        self.generation+=1
        for w in self.windows:w.status.set_text('Updating preview…' if self.engine else 'Loading image…')
        if not self.busy:GLib.idle_add(self.start_render)
    def start_render(self):
        if self.busy:return False
        self.busy=True;generation=self.generation;path=self.paths[self.selected];values=(DEFAULTS if self.bypassed else self.values).copy();hdr=self.output==0
        reference=self.reference_path!=path
        def work():
            if self.engine is None:
                test_sheet(self.paths[0]);self.engine=ColorEngine()
            adjusted=self.engine.render(path,values,hdr)
            neutral=self.engine.render(path,DEFAULTS,adjusted[4]) if reference else None
            session={'values':self.values.copy(),'output':0 if hdr else 1,'selected':self.paths.index(path)}
            temporary=STATE/'session.tmp';temporary.write_text(json.dumps(session));temporary.replace(STATE/'session.json')
            return adjusted,neutral,path,hdr
        future=self.pool.submit(work)
        future.add_done_callback(lambda f:GLib.idle_add(self.finish_render,f,generation))
        return False
    def texture(self,result,hdr):
        data,w,h,ms=result[:4];self.render_times.append(ms)
        builder=Gdk.MemoryTextureBuilder();builder.set_width(w);builder.set_height(h);builder.set_stride(w*16)
        builder.set_format(Gdk.MemoryFormat.R32G32B32A32_FLOAT);builder.set_bytes(GLib.Bytes.new(data))
        cicp=Gdk.CicpParams.new();cicp.set_color_primaries(9 if hdr else 1);cicp.set_transfer_function(16 if hdr else 13);cicp.set_matrix_coefficients(0);cicp.set_range(Gdk.CicpRange.FULL)
        builder.set_color_state(cicp.build_color_state());return builder.build()
    def finish_render(self,future,generation):
        self.busy=False
        try:
            adjusted,neutral,path,hdr=future.result()
            if generation==self.generation:
                self.windows[0].picture.set_paintable(self.texture(adjusted,hdr))
                if neutral:self.windows[1].picture.set_paintable(self.texture(neutral,neutral[4]));self.reference_path=path
                self.windows[0].status.set_text(f'{"HDR · PQ" if hdr else "SDR · sRGB"} · {self.names[self.selected]} · {adjusted[3]:.0f} ms · '+('adjustments bypassed' if self.bypassed else 'preview only'))
                self.windows[1].status.set_text(('HDR · PQ' if adjusted[4] else 'SDR · sRGB')+' · unchanged reference · '+self.names[self.selected])
                self.windows[1].window_title.set_subtitle('Unmodified HDR reference' if adjusted[4] else 'Unmodified SDR reference')
        except Exception as error:
            for w in self.windows:w.status.set_text('Could not render image: '+str(error))
        if generation!=self.generation:self.start_render()
        return False
    def save(self):
        payload={'version':1,'monitor':self.monitors[0].get_connector(),'encoding':'PQ / BT.2020' if self.output==0 else 'sRGB','source':str(self.paths[self.selected]),'values':{s[0]:v for s,v in zip(SPECS,self.values)},'scope':'preview only; not installed as a system correction'}
        def work():
            path=STATE/'chosen-profile.json';temp=path.with_suffix('.tmp');temp.write_text(json.dumps(payload,indent=2)+'\n');temp.replace(path);return path
        def complete(future):
            try:
                path=future.result()
                for w in self.windows:w.overlay.add_toast(Adw.Toast.new('Saved profile · '+str(path)))
            except Exception as error:
                for w in self.windows:w.overlay.add_toast(Adw.Toast.new('Could not save: '+str(error)))
            return False
        self.pool.submit(work).add_done_callback(lambda f:GLib.idle_add(complete,f))
    def open_image(self,parent):
        dialog=Gtk.FileDialog(title='Open Comparison Image')
        def opened(d,result):
            try:
                file=d.open_finish(result);path=Path(file.get_path());self.paths.append(path);self.names.append(path.name)
                self.syncing=True
                for w in self.windows:w.source.set_model(Gtk.StringList.new(self.names))
                self.syncing=False;self.choose(len(self.paths)-1)
            except GLib.Error:pass
        dialog.open(parent,None,opened)
    def self_test(self):
        if any(len(w.adjustments)<len(SPECS) for w in self.windows):return True
        if self.busy or not self.windows[0].picture.get_paintable():return True
        if len(self.paths)>1 and not hasattr(self,'tested_hdr'):
            self.tested_hdr=True;self.choose(1);return True
        if not hasattr(self,'tested_change'):
            self.tested_change=True
            entry=self.windows[0].adjustments[3][1]
            entry.set_text('1.23');entry.update()
            assert self.values[3]==1.23 and self.windows[1].adjustments[3][0].get_value()==1.23
            for i in range(30):self.change(3,.5+i/30)
            return True
        assert self.windows[0].picture.get_paintable() and self.windows[1].picture.get_paintable()
        if len(self.paths)>1:assert self.engine.cache[self.paths[1]][5], 'HDR source was reduced to SDR'
        assert max(self.gaps,default=0)<400, self.gaps
        self.save()
        widget=self.windows[0];paint=Gtk.WidgetPaintable.new(widget);snapshot=Gtk.Snapshot();paint.snapshot(snapshot,widget.get_width(),widget.get_height());node=snapshot.to_node()
        renderer=widget.get_native().get_renderer();texture=renderer.render_texture(node,None);texture.save_to_png(str(STATE/'ui-preview.png'))
        (STATE/'self-test.json').write_text(json.dumps({'pass':True,'max_ui_gap_ms':max(self.gaps),'render_times_ms':self.render_times,'size':[widget.get_width(),widget.get_height()]},indent=2))
        self.quit();return False

if __name__=='__main__':
    app=App();app.run([sys.argv[0]])
