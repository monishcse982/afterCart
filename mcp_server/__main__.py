import logging

import uvicorn
from asgi_correlation_id import CorrelationIdMiddleware

from mcp_server.backend import BackendClient, BackendError
from mcp_server.config import mcp_server_settings
from mcp_server.log_config import setup_logging
from mcp_server.server import create_server

logger = logging.getLogger(__name__)


def main() -> None:
    setup_logging()
    backend_client = BackendClient(
        base_url=mcp_server_settings.backend_url,
        timeout=mcp_server_settings.http_timeout,
    )
    try:
        backend_client.check_app_server()
    except BackendError as exc:
        logger.error("MCP startup failed: %s", exc)
        raise SystemExit(1) from exc

    logger.info("Backend is ready at %s", backend_client.base_url)
    server = create_server(backend_client, mcp_server_settings.database_url)
    app = server.streamable_http_app(host=mcp_server_settings.mcp_host)
    app.add_middleware(
        CorrelationIdMiddleware,
        header_name="X-Correlation-ID",
    )
    uvicorn.run(
        app,
        host=mcp_server_settings.mcp_host,
        port=mcp_server_settings.mcp_port,
        log_level=mcp_server_settings.log_level.lower(),
        log_config=None,
    )


if __name__ == "__main__":
    main()
