"""启动本地推理服务"""

from __future__ import annotations

import importlib
from typing import Any


def main():
    uvicorn = importlib.import_module("uvicorn")
    app_mod = importlib.import_module("src.local_api.app")
    build_default_deps = getattr(app_mod, "build_default_deps")
    create_app = getattr(app_mod, "create_app")

    holder: dict[str, Any] = {"server": None}

    def request_shutdown() -> None:
        server = holder.get("server")
        if server is not None:
            server.should_exit = True

    deps = build_default_deps(shutdown_handler=request_shutdown)
    app = create_app(deps)

    config = uvicorn.Config(app, host="127.0.0.1", port=17860, log_level="info")
    server = uvicorn.Server(config)
    holder["server"] = server
    server.run()


if __name__ == "__main__":
    main()
