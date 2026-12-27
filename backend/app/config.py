
import logging
from urllib.parse import urlsplit

from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)


class Settings(BaseSettings):
    APP_NAME: str = "Twiggy Genie"
    APP_ENV: str = "development"
    DEBUG: bool = True
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"

    DATABASE_URL: str

    GEMINI_API_KEY: str = ""

    @property
    def cors_origins(self) -> list[str]:
        origins = [
            origin.strip()
            for origin in self.CORS_ORIGINS.split(",")
            if origin.strip()
        ]
        if not origins:
            raise ValueError("CORS_ORIGINS must contain at least one exact origin.")

        normalized_origins = []
        loopback_origins = []
        for origin in origins:
            parsed = urlsplit(origin)
            if (
                "*" in origin
                or parsed.scheme not in {"http", "https"}
                or not parsed.hostname
                or parsed.username is not None
                or parsed.password is not None
                or parsed.path not in {"", "/"}
                or parsed.query
                or parsed.fragment
            ):
                raise ValueError(
                    "CORS_ORIGINS must contain exact HTTP(S) origins without paths or credentials."
                )

            try:
                parsed.port
            except ValueError as exc:
                raise ValueError(
                    "CORS_ORIGINS contains an invalid port."
                ) from exc

            normalized_origin = f"{parsed.scheme.casefold()}://{parsed.netloc.casefold()}"
            normalized_origins.append(normalized_origin)
            is_loopback = parsed.hostname.casefold() in {
                "localhost",
                "127.0.0.1",
                "::1",
            }
            if self.APP_ENV.casefold() == "production" and not is_loopback:
                if parsed.scheme != "https":
                    raise ValueError(
                        "Production CORS origins must use HTTPS."
                    )
            if is_loopback:
                loopback_origins.append(origin)

        if (
            self.APP_ENV.casefold() == "production"
            and len(loopback_origins) == len(origins)
        ):
            logger.warning(
                "Production CORS_ORIGINS contains only loopback origins; "
                "the deployed frontend will not be allowed."
            )

        return normalized_origins

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )


settings = Settings()
