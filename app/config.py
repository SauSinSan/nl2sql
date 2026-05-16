# app/config.py
from pydantic_settings import BaseSettings
from pydantic import Field

class Settings(BaseSettings):
    mssql_url: str = Field(
        default="mssql+pyodbc://localhost/ppt?trusted_connection=yes&driver=ODBC+Driver+17+for+SQL+Server",
        alias="MSSQL_URL",
    )
    dialect: str = Field(default="mssql", alias="DB_DIALECT")

    ollama_base_url: str = Field(default="http://localhost:11434", alias="OLLAMA_BASE_URL")
    ollama_model: str = Field(default="sqlcoder", alias="OLLAMA_MODEL")
    embed_model: str = Field(default="all-MiniLM-L6-v2", alias="EMBED_MODEL")
    faiss_top_k: int = Field(default=5, alias="FAISS_TOP_K")

    class Config:
        env_file = ".env"
        extra = "ignore"

settings = Settings()
