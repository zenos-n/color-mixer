"""Deterministic SDR reference sheet."""
import cairo

def test_sheet(path):
    surface = cairo.ImageSurface(cairo.FORMAT_RGB24, 1600, 1000)
    cr = cairo.Context(surface)
    cr.set_source_rgb(.08,.08,.08); cr.paint()
    def text(label, x, y, size=24):
        cr.set_source_rgb(.9,.9,.9); cr.set_font_size(size); cr.move_to(x,y); cr.show_text(label)
    def block(x,y,w,h,c):
        cr.set_source_rgb(*c);cr.rectangle(x,y,w,h);cr.fill()
    text('COLOR / CONTRAST REFERENCE', 40, 45, 30)
    text('75% color bars', 40, 92)
    colors=[(.75,.75,.75),(.75,.75,0),(0,.75,.75),(0,.75,0),(.75,0,.75),(.75,0,0),(0,0,.75)]
    for i,c in enumerate(colors): block(40+i*217,110,217,150,c)
    text('Neutral ramp', 40, 305)
    for i in range(32): block(40+i*47.5,325,48,80,(i/31,)*3)
    text('Near black: 0 / 2 / 4 / 8 / 12 / 16 / 24 / 32',40,450)
    for i,v in enumerate([0,2,4,8,12,16,24,32]):block(40+i*190,470,190,70,(v/255,)*3)
    text('Red, green, blue: tonal detail and channel clipping',40,590)
    for row in range(3):
        for i in range(32):
            c=[0,0,0];c[row]=i/31;block(40+i*47.5,610+row*65,48,55,c)
    text('GNOME palette / skin and neutral samples',40,855)
    samples=['3584e4','9141ac','33d17a','f6d32d','ff7800','e01b24','f2c6a8','aa7552','777777','ffffff']
    for i,c in enumerate(samples):block(40+i*152,880,152,80,tuple(int(c[j:j+2],16)/255 for j in [0,2,4]))
    surface.write_to_png(str(path))
