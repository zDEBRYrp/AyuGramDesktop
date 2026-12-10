# exteraGram plugin compatibility

## Goal

Run exteraGram plugins in AyuGram Desktop while preserving the existing
desktop client and user profile. The implementation is developed separately
from the stable release branch.

## Compatibility target

exteraGram plugins use Python 3.11 and a Python SDK whose high-level APIs
include `BasePlugin`, lifecycle callbacks, event hooks, settings, menus, and
client utilities. Plugins may also use Android Java classes, Xposed-style
method hooks, DEX payloads, and native Android libraries. Those interfaces
refer to an Android Telegram implementation and are not directly provided by
the C++ desktop application. Python embedding alone cannot provide full
compatibility.

The host must report unsupported dependencies and failed initialization
explicitly. It must not mark a plugin as working merely because its metadata
can be read or its Python module imports.

## Work areas

1. Inventory the current exteraGram SDK and representative real plugins,
   including Python, Elyx, DEX, Java hooks, and native Android libraries.
2. Design a runtime with plugin discovery, lifecycle, error reporting,
   activation controls, settings, and safe recovery after startup crashes.
3. Implement a versioned host bridge for desktop message, update, request,
   menu, UI, and settings operations; preserve callback semantics.
4. Implement Android and Java compatibility where the host can supply the
   corresponding behavior; distinguish unsupported classes and methods.
5. Connect runtime and plugin management to the AyuGram desktop interface.
6. Exercise real plugins end to end on a test profile, track each capability
   and failure, and verify that the existing desktop features still work.

## References

- exteraGram SDK introduction: https://plugins.exteragram.app/docs
- Plugin lifecycle and hooks: https://plugins.exteragram.app/docs/plugin-class
- Plugin examples: https://plugins.exteragram.app/docs/first-plugin
- exteraless compatibility and package formats: https://github.com/exteraless/exteraless
- exteria compatibility observations: https://github.com/sqmrak/exteria/blob/main/docs/plugins.md

The exteria project license requires permission to use its code in a separate
project; its implementation must not be copied without the required rights.
