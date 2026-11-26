{ pkgs }:
let
  inherit (pkgs) lib;
  python = pkgs.python3.withPackages (ps: with ps; [ pygobject3 pycairo pillow ]);
in pkgs.stdenv.mkDerivation {
  pname = "color-mixer";
  version = "0.2.0";
  src = lib.cleanSourceWith {
    src = ./.;
    filter = path: type:
      lib.cleanSourceFilter path type && !(builtins.elem (baseNameOf path) [ "__pycache__" "color.so" ]);
  };
  nativeBuildInputs = with pkgs; [ wrapGAppsHook4 gobject-introspection makeWrapper ];
  buildInputs = with pkgs; [ gtk4 libadwaita gnome-settings-daemon gst_all_1.gstreamer gst_all_1.gst-plugins-base gst_all_1.gst-plugins-good gst_all_1.gst-plugins-bad gst_all_1.gst-plugins-rs pipewire ];
  buildPhase = ''
    runHook preBuild
    $CC -O2 -fPIC -shared color.c -lm -o color.so
    runHook postBuild
  '';
  doCheck = true;
  checkPhase = ''
    runHook preCheck
    ${python}/bin/python3 test_color.py
    runHook postCheck
  '';
  installPhase = ''
    runHook preInstall
    mkdir -p $out/lib/color-mixer $out/bin $out/share/applications
    cp *.py color.so $out/lib/color-mixer/
    cp data/*.desktop $out/share/applications/
    makeWrapper ${python}/bin/python3 $out/bin/color-mixer \
      --add-flags "$out/lib/color-mixer/live.py" \
      --set COLOR_MIXER_PIPEWIRE_DIR ${pkgs.pipewire} \
      --prefix PATH : ${lib.makeBinPath [ pkgs.glib pkgs.ffmpeg-full ]}
    makeWrapper ${python}/bin/python3 $out/bin/color-compare \
      --add-flags "$out/lib/color-mixer/app.py" \
      --prefix PATH : ${lib.makeBinPath [ pkgs.ffmpeg-full ]}
    runHook postInstall
  '';
  preFixup = ''
    gappsWrapperArgs+=(--prefix GST_PLUGIN_SYSTEM_PATH_1_0 : "${pkgs.pipewire}/lib/gstreamer-1.0")
  '';
  meta = {
    description = "Per-monitor SDR appearance grading with native HDR bypass";
    mainProgram = "color-mixer";
    platforms = lib.platforms.linux;
    license = { shortName = "NAPL"; fullName = "Non-Aggression License 1.1"; url = "https://github.com/zenos-n/color-mixer/blob/main/LICENSE"; free = false; };
  };
}
