"""第十二轮第二组：companion 侧居民决策内部路由（独立 APIRouter）。

本模块**不修改** ``services/companion/app/main.py``。总负责人按
``README.md`` 的说明 ``app.include_router(router)`` 接入即可。
"""

from .router import router  # noqa: F401

__all__ = ["router"]
