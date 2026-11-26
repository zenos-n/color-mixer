# Color Mixer

Native GTK 4/libadwaita controls for per-monitor SDR appearance on an HDR desktop.
Requires the optional SDR grading and six-color mixer backend in ZenPkgs' patched
Mutter. Other compositors show an explanation instead of changing display settings.

Install `github:zenos-n/zenpkgs/main#com.neg-zero.ColorMixer` or select
`users.<name>.packages.byCategories.apps.graphics.color-mixer = true` in ZenOS.
Run `color-mixer` (`--brightness-curve` opens the curve page); `color-compare` opens the separate image-only preview tool.

Choose **Adjust Display** to edit one display's exposure, contrast, gamma,
saturation, shadows, RGB gain, SDR white, and hue. The six-color mixer provides
independent hue, saturation and brightness for red, yellow, green, cyan, blue and
magenta. Numeric fields support precise entry, including 0.01-degree hue steps.
Profiles use connector, vendor, product and serial, not a hardcoded monitor model.

The **Brightness Curve** page maps GNOME's slider to each monitor's SDR
reference white. Enable **Use Custom Curve**, then enter five nondecreasing
values at 0%, 25%, 50%, 75% and 100%. The graph previews the linear interpolation
between those points; no brightness daemon is required while the app is closed.
The backend accepts 1–1000 reference nits. These are software reference values,
not measured panel brightness; existing exposure grading still applies after
this reference. Enabling a curve overrides the Global page's SDR White value.

An enabled curve keeps native HDR at its nominal mapping while the brightness
slider changes only eligible SDR. With the curve disabled, GNOME's normal shared
reference brightness behavior remains and can dim HDR too. SDR gamma/contrast
and six-color grading remain independent of the slider mapping. The grade applies
to eligible parameterized sRGB SDR surfaces. ICC/wide-gamut SDR and SDR UI already
composited into an HDR surface are outside this backend's SDR-only scope.
These are appearance controls, not measured calibration.

The running compositor must include the brightness-curve backend. After an
upgrade it needs a fresh GNOME session; until then the curve page explains why
its controls are disabled. Existing grading controls keep working.

Edits apply live. **Restore** restores the selected display's opening values.
**Keep Changes** keeps the edited profiles in GSettings and writes a versioned
export to `$XDG_STATE_HOME/color-mixer/profiles.json`. Closing restores unsaved
edits, preserving unrelated profiles and later changes made by another program.
System-managed dconf settings can override saved values on rebuild; put chosen
profiles in your personal configuration if they should survive such overrides.

The image menu shows the same SDR test sheet or PNG/JPEG on every monitor.
Embedded ICC profiles are converted to sRGB; untagged files are assumed sRGB.
**Mirror Window** uses the desktop sharing portal to mirror one chosen window to
the selected destination at up to 30 FPS. It is an SDR reference, not HDR capture.
**Insert** toggles the controls while the app is open; existing conflicting
shortcuts are preserved. Images, portal requests and file writes run without
blocking the control panel. Closing the app closes its mirrors/references.

## Development

`default.nix` builds the native color helper, wraps the Python/GI dependencies,
and runs `test_color.py`. `test_profiles.py` tests profile isolation and validation.
`test_ui.py` needs GTK, a private GSettings schema fixture containing the two
`a(ssssad)` keys, `COLOR_MIXER_TEST_SCHEMAS`, a private HOME/XDG environment and
an X11/Wayland test display. It tests asynchronous startup, independent monitor
edits, save/restore and concurrent-change preservation. No physical calibration
or maximum monitor luminance is inferred from these tests.

License: Non-Aggression License 1.1; see LICENSE.
