"""Use the running compositor's schema, avoiding a newer unactivated schema."""
import os,re
from pathlib import Path
from common import Gio,KEY,MIXER_KEY

def settings_schema():
 override=os.environ.get('COLOR_MIXER_TEST_SCHEMAS')
 if override:
  source=Gio.SettingsSchemaSource.new_from_directory(override,Gio.SettingsSchemaSource.get_default(),False)
  return source.lookup('org.gnome.mutter',False)
 for proc in Path('/proc').glob('[0-9]*'):
  try:
   if 'gnome-shell' not in (proc/'comm').read_text():continue
   match=re.search(r'(/nix/store/[^ /]+-mutter-[^ /]+)/lib/libmutter-[0-9]+\.so',(proc/'maps').read_text())
   if match:
    directory=next(Path(match[1]).glob('share/gsettings-schemas/*/glib-2.0/schemas'))
    return Gio.SettingsSchemaSource.new_from_directory(str(directory),Gio.SettingsSchemaSource.get_default(),False).lookup('org.gnome.mutter',False)
  except (OSError,StopIteration):continue
 schema=Gio.SettingsSchemaSource.get_default().lookup('org.gnome.mutter',True)
 if schema:return schema
 raise RuntimeError('GNOME Mutter settings are unavailable')

def parse_monitors(state):
 monitors=state[1];logical=state[2]
 active={tuple(spec) for item in logical for spec in item[5]}
 primary=next((tuple(item[5][0]) for item in logical if item[4] and item[5]),None)
 result=[]
 for spec,modes,props in monitors:
  spec=tuple(spec)
  if spec not in active:continue
  result.append({'spec':spec,'label':f'{spec[2]} · {spec[0]}','hdr':props.get('color-mode')==1,'primary':spec==primary})
 return result
