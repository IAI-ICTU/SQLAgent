from src.core.configs import llm_config

MODEL_NAME: str = llm_config.sql_model
TEMPERATURE: float = llm_config.sql_temperature
SQL_ROW_LIMIT: int = llm_config.sql_row_limit
