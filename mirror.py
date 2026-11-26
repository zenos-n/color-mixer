"""Window-only portal capture, rendered as SDR on the reference display."""
import os
import uuid
import json
import threading
from common import STATE
import gi
gi.require_version('Gst','1.0')
from gi.repository import Gst, Gio, GLib, Gtk, Gdk, Adw
from pathlib import Path

class Mirror:
    def __init__(self, app):
        self.app=app
        self.bus=Gio.bus_get_sync(Gio.BusType.SESSION,None)
        self.session=None;self.pipeline=None;self.window=None;self.fd=None
        self.requests=[];self.closed=False;self.started=False
        self.portal='org.freedesktop.portal.Desktop'
        self.interface='org.freedesktop.portal.ScreenCast'
        runtime=os.environ.get('COLOR_MIXER_PIPEWIRE_DIR')
        if runtime:
            runtime=Path(runtime)
            os.environ['SPA_PLUGIN_DIR']=str(runtime/'lib/spa-0.2')
            os.environ['PIPEWIRE_MODULE_DIR']=str(runtime/'lib/pipewire-0.3')
            os.environ['PIPEWIRE_CONFIG_DIR']=str(runtime/'share/pipewire')
        Gst.init(None)
        if not Gst.ElementFactory.find('pipewiresrc') and runtime:
            Gst.Plugin.load_file(str(runtime/'lib/gstreamer-1.0/libgstpipewire.so'))
        if not Gst.ElementFactory.find('pipewiresrc'):
            raise RuntimeError('The PipeWire GStreamer capture plugin is unavailable')

    def request(self, method, args, signature, callback):
        token='colorcompare'+uuid.uuid4().hex
        options=args[-1]
        options['handle_token']=GLib.Variant('s',token)
        path='/org/freedesktop/portal/desktop/request/'+self.bus.get_unique_name()[1:].replace('.','_')+'/'+token
        def response(_bus,_sender,_path,_iface,_signal,params):
            self.bus.signal_unsubscribe(subscription)
            self.requests.remove((path,subscription))
            code,data=params.unpack()
            if code:
                self.app.status.set_label('Window selection cancelled' if code==1 else 'Could not share the SDR source window')
                self.stop()
                return
            if not self.closed:callback(data)
        subscription=self.bus.signal_subscribe(self.portal,'org.freedesktop.portal.Request','Response',path,None,Gio.DBusSignalFlags.NONE,response)
        self.requests.append((path,subscription))
        def done(bus,result):
            try:bus.call_finish(result)
            except GLib.Error as error:
                if (path,subscription) in self.requests:
                    self.bus.signal_unsubscribe(subscription);self.requests.remove((path,subscription))
                self.app.status.set_label(str(error));self.started=False
        self.bus.call(self.portal,'/org/freedesktop/portal/desktop',self.interface,method,GLib.Variant(signature,args),None,Gio.DBusCallFlags.NONE,-1,None,done)

    def start(self,*_):
        if self.started:
            if self.window:self.window.present()
            return
        self.started=True
        self.app.status.set_label('Choose the SDR source window in the sharing dialog…')
        self.request('CreateSession',({'session_handle_token':GLib.Variant('s','colorsession'+uuid.uuid4().hex)},),'(a{sv})',self.created)

    def created(self,data):
        self.session=data['session_handle']
        self.request('SelectSources',(self.session,{'types':GLib.Variant('u',2),'multiple':GLib.Variant('b',False),'cursor_mode':GLib.Variant('u',1)}),'(oa{sv})',lambda _:self.request('Start',(self.session,'',{}),'(osa{sv})',self.selected))

    def selected(self,data):
        streams=data.get('streams',[])
        if len(streams)!=1:
            self.app.status.set_label('No window was selected');return
        node,props=streams[0]
        def remote_ready(bus,result):
            try:
                value,fds=bus.call_with_unix_fd_list_finish(result)
                self.fd=fds.get(value.unpack()[0])
                self.play(node)
            except (GLib.Error,RuntimeError) as error:self.app.status.set_label(str(error))
        self.bus.call_with_unix_fd_list(self.portal,'/org/freedesktop/portal/desktop',self.interface,'OpenPipeWireRemote',GLib.Variant('(oa{sv})',(self.session,{})),GLib.VariantType.new('(h)'),Gio.DBusCallFlags.NONE,-1,None,None,remote_ready)

    def play(self,node):
        self.node=node
        print('Mirror: building pipeline',flush=True)
        if self.closed:return
        self.pipeline=Gst.parse_launch(f'pipewiresrc fd={self.fd} path={node} do-timestamp=true ! video/x-raw,max-framerate=30/1 ! queue max-size-buffers=2 max-size-bytes=0 max-size-time=0 leaky=downstream ! videoconvert ! video/x-raw,format=RGBA,colorimetry=sRGB ! gtk4paintablesink name=display sync=false')
        print('Mirror: pipeline built',flush=True)
        sink=self.pipeline.get_by_name('display')
        picture=Gtk.Picture(paintable=sink.get_property('paintable'),can_shrink=True,content_fit=Gtk.ContentFit.CONTAIN)
        self.window=Adw.ApplicationWindow(application=self.app,title='SDR Window Mirror',default_width=1100,default_height=700)
        overlay=Gtk.Overlay()
        overlay.set_child(picture)
        self.loading=Gtk.Label(label='Connecting SDR window mirror…',halign=Gtk.Align.CENTER,valign=Gtk.Align.CENTER)
        self.loading.add_css_class('title-2')
        overlay.add_overlay(self.loading)
        self.window.set_content(overlay)
        key=Gtk.EventControllerKey()
        key.connect('key-pressed',lambda _c,k,*_:self.app.toggle_panel() or True if k==Gdk.KEY_Insert else False)
        self.window.add_controller(key)
        self.window.connect('close-request',lambda *_:self.stop())
        monitors=Gdk.Display.get_default().get_monitors()
        destination=self.app.mirror_connector
        monitor=next((monitors.get_item(i) for i in range(monitors.get_n_items()) if monitors.get_item(i).get_connector()==destination),None)
        print('Mirror: presenting reference',flush=True)
        self.window.present()
        if monitor:self.window.fullscreen_on_monitor(monitor)
        bus=self.pipeline.get_bus();bus.add_signal_watch();bus.connect('message',self.message)
        self.frames=0
        sink.get_static_pad('sink').add_probe(Gst.PadProbeType.BUFFER,self.frame)
        print('Mirror: starting playback',flush=True)
        pipeline=self.pipeline
        threading.Thread(target=lambda:pipeline.set_state(Gst.State.PLAYING),daemon=True).start()
        print('Mirror: playback requested',flush=True)
        self.app.status.set_label('Connecting SDR window mirror… · controls remain live')

    def frame(self,pad,info):
        self.frames+=1
        if self.frames==1:
            caps=pad.get_current_caps().to_string()
            GLib.idle_add(self.first_frame, caps)
        return Gst.PadProbeReturn.OK

    def first_frame(self, caps):
        if self.closed:return False
        self.app.status.set_label('SDR window mirror active · Insert toggles these controls')
        self.loading.set_visible(False)
        self.caps=caps
        return False

    def message(self,bus,message):
        if message.type==Gst.MessageType.ERROR:
            error,debug=message.parse_error();print('Mirror error:',error,debug,flush=True)
            self.app.status.set_label('Mirror error: '+str(error))
            self.loading.set_label('Could not start mirror: '+str(error))
        elif message.type==Gst.MessageType.EOS:
            self.app.status.set_label('Window sharing ended')

    def stop(self):
        if self.pipeline:
            bus=self.pipeline.get_bus();bus.remove_signal_watch()
            pipeline=self.pipeline;self.pipeline=None
            threading.Thread(target=lambda:pipeline.set_state(Gst.State.NULL),daemon=True).start()
        if self.session:
            self.bus.call(self.portal,self.session,'org.freedesktop.portal.Session','Close',None,None,Gio.DBusCallFlags.NONE,1000,None,None)
            self.session=None
        if self.fd is not None:os.close(self.fd);self.fd=None
        self.window=None;self.started=False
        return False

    def close(self):
        self.closed=True
        for path,subscription in self.requests:
            self.bus.signal_unsubscribe(subscription)
            self.bus.call(self.portal,path,'org.freedesktop.portal.Request','Close',None,None,Gio.DBusCallFlags.NONE,1000,None,None)
        self.requests=[]
        self.stop()
