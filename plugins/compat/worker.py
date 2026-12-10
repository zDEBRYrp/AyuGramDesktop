"""Line-oriented JSON worker for AyuGram's plugin host."""

import contextlib
import json
import sys
from pathlib import Path

from metadata import inspect_source
from runtime import PluginRuntime


def dispatch(runtime, request):
    operation = request["op"]
    if operation == "inspect":
        return inspect_source(Path(request["path"])).as_dict()
    if operation == "load":
        return runtime.load(Path(request["path"]), request.get("settings")).as_dict()
    if operation == "unload":
        runtime.unload(request["id"])
        return None
    if operation == "settings":
        return runtime.settings(request["id"])
    if operation == "set_setting":
        return runtime.set_setting(request["id"], request["key"], request["value"])
    if operation == "send_message":
        return runtime.send_message(request["account"], request["message"])
    if operation == "shutdown":
        errors = runtime.close()
        if errors:
            raise RuntimeError("; ".join(f"{name}: {error}" for name, error in errors))
        return None
    raise ValueError(f"Unknown operation: {operation}")


def main():
    runtime = PluginRuntime()
    output = sys.stdout
    try:
        for line in sys.stdin:
            request_id = None
            request = None
            try:
                request = json.loads(line)
                if not isinstance(request, dict):
                    raise TypeError("Request must be an object")
                request_id = request.get("request_id")
                # Plugins may print; keep protocol output separate from their output.
                with contextlib.redirect_stdout(sys.stderr):
                    result = dispatch(runtime, request)
                response = {"request_id": request_id, "ok": True, "result": result}
                encoded = json.dumps(response, ensure_ascii=True)
            except Exception as error:
                encoded = json.dumps({"request_id": request_id, "ok": False,
                                      "error": f"{type(error).__name__}: {error}"}, ensure_ascii=True)
            output.write(encoded + "\n")
            output.flush()
            if isinstance(request, dict) and request.get("op") == "shutdown":
                break
    finally:
        with contextlib.redirect_stdout(sys.stderr):
            runtime.close()


if __name__ == "__main__":
    main()
