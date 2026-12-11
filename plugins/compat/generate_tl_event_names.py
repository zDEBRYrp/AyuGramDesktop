"""Generate C++ exteraGram hook names from Telegram's api.tl constructors."""

import argparse
import re
from pathlib import Path


def generate(source: Path, header: Path, implementation: Path):
    entries = {"Update": [], "Updates": []}
    constructor = re.compile(r"^([A-Za-z][A-Za-z0-9_]*)#([0-9a-fA-F]+)\s+.*=\s*(Update|Updates);$")
    for line in source.read_text(encoding="utf-8").splitlines():
        match = constructor.match(line.strip())
        if match:
            name, _type_id, result_type = match.groups()
            entries[result_type].append(name)
    if not entries["Update"] or not entries["Updates"]:
        raise ValueError("api.tl did not contain both Update constructor groups")

    header.write_text(
        "#pragma once\n\n"
        "#include <QtCore/QString>\n\n"
        '#include "mtproto/core_types.h"\n\n'
        "namespace Ayu::Plugins {\n\n"
        "[[nodiscard]] QString TlEventName(mtpTypeId type);\n\n"
        "} // namespace Ayu::Plugins\n",
        encoding="utf-8",
    )
    cases = []
    for name in entries["Update"] + entries["Updates"]:
        cases.append(
            f'\tcase mtpc_{name}: return QStringLiteral("TL_{name}");')
    implementation.write_text(
        '#include "ayu/plugins/plugin_event_names.h"\n\n'
        '#include "scheme.h"\n\n'
        'namespace Ayu::Plugins {\n\n'
        'QString TlEventName(mtpTypeId type) {\n'
        '\tswitch (type) {\n'
        + "\n".join(cases)
        + '\n\tdefault: return {};\n\t}\n}\n\n'
        '} // namespace Ayu::Plugins\n',
        encoding="utf-8",
    )
    return entries


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("api_tl", type=Path)
    parser.add_argument("header", type=Path)
    parser.add_argument("implementation", type=Path)
    args = parser.parse_args()
    entries = generate(args.api_tl, args.header, args.implementation)
    print(f"Generated {len(entries['Update'])} Update and "
        f"{len(entries['Updates'])} Updates constructor names")


if __name__ == "__main__":
    main()
