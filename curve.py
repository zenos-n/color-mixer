"""Monotone per-display reference-white knots for GNOME's brightness slider."""
import math
from common import Adw,Gtk
CURVE_KEY='sdr-hdr-brightness-curves'
DEFAULT_CURVE=[10.,40.,80.,140.,203.]

def checked_curve(values):
 if values is None:return None
 if len(values)!=5 or not all(isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v) and 1<=v<=1000 for v in values) or any(a>b for a,b in zip(values,values[1:])):
  raise ValueError('Curve must have five increasing reference-white values between 1 and 1000 nits')
 return [float(v) for v in values]

def at_percent(points,percent):
 position=max(0,min(100,percent))/25;i=min(3,int(position))
 return points[i]+(points[i+1]-points[i])*(position-i)

class CurveEditor(Adw.PreferencesGroup):
 def __init__(self,changed,available):
  super().__init__(title='Brightness Slider Curve',description='Map GNOME’s brightness slider to SDR reference white on this display. Native HDR keeps its highlight range. Exposure grading still applies after this reference; these are software values, not measured panel nits.')
  self.changed=changed;self.syncing=False;self.available=available
  self.enable=Adw.SwitchRow(title='Use Custom Curve',subtitle='Only the selected display changes; empty profiles keep standard brightness behavior')
  self.add(self.enable);self.enable.connect('notify::active',lambda *_:self.emit_change())
  self.graph=Gtk.DrawingArea(content_height=165,margin_start=12,margin_end=12)
  self.graph.set_draw_func(self.draw);self.graph.update_property([Gtk.AccessibleProperty.LABEL],['SDR reference white against brightness slider percentage'])
  graph_row=Adw.ActionRow();graph_row.set_child(self.graph);self.add(graph_row)
  self.spins=[]
  for percent,value in zip([0,25,50,75,100],DEFAULT_CURVE):
   adjustment=Gtk.Adjustment(value=value,lower=1,upper=1000,step_increment=.01,page_increment=1)
   row=Adw.SpinRow(title=f'{percent}% Slider',subtitle='SDR reference white · nits',adjustment=adjustment,digits=2)
   self.add(row);self.spins.append(row);row.connect('notify::value',lambda *_:self.emit_change())
  if not available:
   self.add(Adw.ActionRow(title='GNOME Session Reload Required',subtitle='The installed compositor update must be loaded before this curve can apply'))
  self.enable.set_sensitive(available);self.set_values(None)

 def set_values(self,values):
  self.syncing=True;self.enable.set_active(values is not None)
  for spin,value in zip(self.spins,values or DEFAULT_CURVE):spin.set_value(value)
  self.syncing=False;self.refresh()

 def refresh(self):
  for spin in self.spins:spin.set_sensitive(self.available and self.enable.get_active())
  self.graph.queue_draw()

 def emit_change(self):
  self.refresh()
  if not self.syncing:self.changed([spin.get_value() for spin in self.spins] if self.enable.get_active() else None)

 def draw(self,_area,cr,width,height):
  color=self.get_color();cr.set_source_rgba(color.red,color.green,color.blue,.35)
  left,top,right,bottom=45,12,width-12,height-24
  cr.set_line_width(1);cr.move_to(left,top);cr.line_to(left,bottom);cr.line_to(right,bottom);cr.stroke()
  cr.set_font_size(11);cr.move_to(left,bottom+16);cr.show_text('0%');cr.move_to(right-30,bottom+16);cr.show_text('100%')
  points=[spin.get_value() for spin in self.spins];maximum=max(points)
  cr.move_to(0,top+6);cr.show_text(f'{maximum:g}')
  cr.set_source_rgba(color.red,color.green,color.blue,1);cr.set_line_width(2)
  coords=[(left+(right-left)*i/4,bottom-(bottom-top)*value/maximum) for i,value in enumerate(points)]
  for i,(x,y) in enumerate(coords):
   if i:cr.line_to(x,y)
   else:cr.move_to(x,y)
  cr.stroke()
  for x,y in coords:cr.arc(x,y,3,0,2*math.pi);cr.fill()
