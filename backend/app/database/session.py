from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings


settings = get_settings()
db_url = settings.sqlalchemy_url()
connect_args = (
    {"check_same_thread": False}
    if db_url.get_backend_name() == "sqlite"
    else {"connect_timeout": 10}
)
engine = create_engine(
    db_url, connect_args=connect_args, pool_pre_ping=True, hide_parameters=True
)
SessionLocal = sessionmaker(autoflush=False, bind=engine)
