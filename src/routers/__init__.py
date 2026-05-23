def __getattr__(name: str):
    if name == "router":
        from src.routers.api import router

        return router
    raise AttributeError(name)

__all__ = ["router"]
