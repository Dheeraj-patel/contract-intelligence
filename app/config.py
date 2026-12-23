from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # AI
    gemini_api_key: str
    gemini_model: str = "gemini-3.6-flash"
    fallback_models: list[str] = ["gemini-3.8-flash", "gemini-3.5-flash-lite"]
    embed_model: str = "gemini-embedding-001"
    embed_dim: int = 768

    # Database
    database_url: str

    # RAG
    chunk_size: int = 512
    chunk_overlap: int = 50
    top_k: int = 4
    min_score: float = 0.3

    # Files
    upload_dir: str = "data/uploads"


settings = Settings()