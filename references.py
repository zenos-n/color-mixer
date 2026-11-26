"""Load explicitly SDR reference images outside GTK's UI thread."""
from io import BytesIO
from PIL import Image,ImageCms,ImageOps
from common import Gdk,GLib
from patterns import test_sheet

def reference_texture(path):
 with Image.open(path) as image:
  profile=image.info.get('icc_profile')
  image=ImageOps.exif_transpose(image)
  if profile:
   image=ImageCms.profileToProfile(image,ImageCms.ImageCmsProfile(BytesIO(profile)),ImageCms.createProfile('sRGB'),outputMode='RGB')
  else:image=image.convert('RGB')
  image.thumbnail((1920,1080))
  width,height=image.size
  builder=Gdk.MemoryTextureBuilder();builder.set_width(width);builder.set_height(height)
  builder.set_format(Gdk.MemoryFormat.R8G8B8);builder.set_stride(width*3)
  builder.set_bytes(GLib.Bytes.new(image.tobytes()));builder.set_color_state(Gdk.ColorState.get_srgb())
  return builder.build()
