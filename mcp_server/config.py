from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class MCPServerConfig(BaseSettings):
    mcp_host: str = Field(default="127.0.0.1")
    mcp_port: int = Field(default=9001)
    backend_url: str = Field(default="http://localhost:8080")
    database_url: str = Field(default="sqlite://:memory:")
    log_format: str = "plain"
    log_level: str = "info"
    model_config = SettingsConfigDict(env_file="mcp.env", extra="ignore")
    http_timeout: int = Field(default=10)


mcp_server_settings = MCPServerConfig()
