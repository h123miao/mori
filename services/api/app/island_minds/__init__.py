"""第十二轮第二组：森屿岛居民决策、双向关系与个人反思。

仅作为内部 Python 门面使用，不注册到公网路由、不新建登录、不持有密钥。
对外入口统一在 ``app.island_minds.facade``：

- ``async decide(payload)``：替**一位**居民决定下一步，可走 local / live。
- ``reflect(payload)``：不联网、可重放的本地反思，产出双向关系、记忆与第一人称日记片段。
"""

from .facade import decide, reflect  # noqa: F401

__all__ = ["decide", "reflect"]
