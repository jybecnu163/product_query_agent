"""本地演示：不启动 HTTP，直接调用 Agent。"""
import asyncio

from .core.security import UserContext
from .infra.metrics import metrics
from .services.agent import ask_async


async def run_local_demo() -> None:
    admin = UserContext(user_id="admin_001", role="admin")

    print("=" * 60)
    print("场景 1：管理员查询（并发 3 次）")
    print("=" * 60)
    tasks = [
        ask_async("iPhone 的库存和价格是多少？", admin, thread_id=f"admin-{i}")
        for i in range(1, 4)
    ]
    for i, result in enumerate(await asyncio.gather(*tasks), 1):
        print(f"[并发 {i}] {str(result)[:100]}")

    print("\n" + "-" * 60)
    print("多轮对话（同一 thread_id）")
    print(await ask_async("它的有效期到什么时候？", admin, thread_id="admin-1"))

    limited = UserContext(
        user_id="user_002", role="user", allowed_prefixes=["MacBook"]
    )
    print("\n" + "-" * 60)
    print("受限用户查询 MacBook：")
    print(await ask_async("MacBook Pro 的价格？", limited, thread_id="user-1"))
    print("\n受限用户查询 iPhone（应被拒绝）：")
    print(await ask_async("iPhone 的库存是多少？", limited, thread_id="user-1"))

    print("\n" + "-" * 60)
    print("写操作拦截测试：")
    print(await ask_async("把 iPhone 7 的库存改成 17", admin, thread_id="admin-1"))

    print("\n" + "=" * 60)
    print("指标快照")
    print("=" * 60)
    for key, value in metrics.snapshot().items():
        print(f"  {key:.<25} {value}")
