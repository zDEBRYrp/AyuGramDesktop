# lib_ui migration for Telegram Desktop 7.5.2

`lib_ui-7.5.2.patch` carries the UI migration against the pinned lib_ui
submodule. CMake applies it before adding lib_ui, and accepts an already
patched checkout. An incompatible checkout stops configuration with an error.

The DPR event stream is appended after the existing event streams and width
flags. `RpWidgetBase::resizeToWidth()` writes `externalWidthWasSet` from inline
consumer code. Inserting a stream before those flags changed their offset
from 0x90 to 0xa0 on Windows x64. With consumers built against the previous
layout, setting the flag wrote bit 31 into the `alive` stream pointer, causing
an access violation when the widget was destroyed.

Rebuild lib_ui after applying this patch. For a fresh build, initialize the
submodules normally and configure the main project; the patch is applied
automatically. Do not mix UI libraries and objects from different layouts.
