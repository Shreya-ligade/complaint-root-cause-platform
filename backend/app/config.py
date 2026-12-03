import os
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./data/app.db")
SECRET_KEY = os.getenv("SECRET_KEY", "dev-only-secret-change-me")
ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "admin@example.com")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "ChangeMe123!")
CORS_ORIGINS = os.getenv("CORS_ORIGINS", "http://localhost:5500,http://127.0.0.1:5500").split(",")
TOKEN_MINUTES = 480
