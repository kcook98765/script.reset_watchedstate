# Artwork provenance

The Reset Watchedstate icon was drawn for this project from original vector
geometry. `reset-watchedstate.svg` is the editable source for
`resources/icon.png`. The artwork is distributed under GPL-2.0-only, the same
license as the add-on. It does not use a stock icon, a font, a third-party
logo, or an asset from the upstream version.

To render it at 512×512, use FFmpeg with librsvg support:

```sh
ffmpeg -i artwork/reset-watchedstate.svg -frames:v 1 -map_metadata -1 \
  -pix_fmt rgba resources/icon.png
```

The settings screenshots are unaltered captures of this add-on on a
disposable Kodi Omega profile using Estuary. They contain no user library
content. The incidental Kodi interface and marks are shown for illustration
only and are not claimed as the add-on's artwork or evidence of endorsement.
