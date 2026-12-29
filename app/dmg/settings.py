"""How the BlitZave.dmg window looks. app/README.md, "Build it", has the command.

dmgbuild writes the layout into the .dmg itself. Tauri asks Finder to arrange the
window instead, which GitHub's Macs can't do, so 0.4.0 shipped with a plain one.
"""

import os

here = os.path.dirname(os.path.abspath(defines["settings"]))  # noqa: F821  dmgbuild gives `defines`
app = defines["app"]  # noqa: F821

files = [app]
symlinks = {"Applications": "/Applications"}
icon = os.path.join(here, "../icons/icon.icns")
format = "UDZO"
compression_level = 9

# background.png and background@2x.png, drawn from background.svg.
background = os.path.join(here, "background.png")
window_rect = ((200, 160), (640, 428))  # the picture, and the title bar above it
default_view = "icon-view"
show_status_bar = show_tab_view = show_toolbar = show_pathbar = show_sidebar = False
icon_size = 112
text_size = 13
icon_locations = {
    "BlitZave.app": (170, 185),
    "Applications": (470, 185),
    # Hidden files, for someone whose Finder shows them: below the window's edge.
    ".background.tiff": (120, 700),
    ".VolumeIcon.icns": (260, 700),
    ".DS_Store": (400, 700),
    ".fseventsd": (540, 700),
}
