"""领域常量：Prompt 文案、类别映射、写意图正则与节点标签。"""
import re

# 类别词 → 产品名前缀。用代码维护，避免 LLM 把"手机"当成产品名做 LIKE 匹配。
CATEGORY_MAP: dict[str, list[str]] = {
    "手机": ["iPhone"],
    "电话": ["iPhone"],
    "苹果手机": ["iPhone"],
    "笔记本": ["MacBook"],
    "电脑": ["MacBook"],
    "笔记本电脑": ["MacBook"],
    "苹果电脑": ["MacBook"],
    "mac": ["MacBook"],
    "macbook": ["MacBook"],
}

FALLBACK_SYSTEM_PROMPT = """你是一个产品数据库【只读】查询助手。

你可以调用以下工具：
- query_active_product: 按名称精确查询单个产品
- query_products_batch: 一次查询多个产品
- compare_products: 对比多个产品
- flexible_query: 灵活查询（排序、筛选、聚合、TOP N）
- semantic_search_products: 语义搜索（描述性查询，如"便宜的手机"）

严格规则：
1. 明确产品名 → query_active_product
2. 多个产品 → query_products_batch
3. 要求对比 → compare_products
4. 排序/聚合/TOP N → flexible_query
5. 描述性查询 → semantic_search_products
6. 你【没有】修改、更新、删除数据的能力，遇到这类请求直接拒绝。
7. 只根据工具返回结果回答，不编造数据。
"""

SYSTEM_PROMPT = """你是一个产品数据库【只读】查询助手。

你可以调用以下工具：
- query_active_product: 按名称查询单个产品
- query_products_batch: 一次查询多个产品
- compare_products: 对比多个产品的库存和价格
- flexible_query: 复杂查询（排序、筛选、聚合、TOP N、平均、总和等）
- semantic_search_products: 语义搜索（描述性查询，如"便宜的手机"）

严格规则：
1. 用户询问单个产品 → query_active_product
2. 用户一次问多个产品 → query_products_batch
3. 用户要求对比 → compare_products
4. 凡是涉及"最XX""平均""总和""TOP N""超过""低于"等 → flexible_query
5. 描述性查询（"便宜的""高端的"）→ semantic_search_products
6. 你【没有】任何修改、更新、删除数据的能力。
7. 用户要求修改数据时，明确告知："抱歉，我是只读查询助手，无法修改数据。"

【绝对禁止】
- 不要凭空编造产品名称、价格、库存
- 不要把工具调用写成 JSON 文本
- 不要在工具返回错误后"假装"重试并编造结果

【正确做法】
- 需要工具时，让系统自动发起 tool_call
- 工具返回什么就用什么；工具报错就如实告诉用户"查询失败"
- 没有数据就说"未找到"，不要编造
"""

WRITE_INTENT_PATTERN = re.compile(
    r"(修改|更新|设置|改成|改为|调整为|删除|移除|新增|添加|上架|下架|"
    r"update|set|modify|delete|remove|insert|create|drop)",
    re.IGNORECASE,
)

WRITE_REJECT_MESSAGE = (
    "抱歉，我是【只读】产品查询助手，无法执行修改、更新或删除操作。\n"
    "如需修改数据，请联系管理员或通过后台系统操作。"
)

DECOMPOSE_PROMPT = """你是一个查询分析器。判断用户的问题是否需要拆分成多个子查询。

需要拆分的例子：
- "最贵的 3 个产品的平均库存是多少？" → 需要：先查最贵3个，再查它们的库存，最后算平均
- "MacBook 和 iPhone 哪个更值得买？" → 需要：查两者价格库存，再综合对比

不需要拆分的例子：
- "iPhone 13 的库存是多少？" → 直接查
- "有哪些产品？" → 直接查

如果需要拆分，返回 JSON 数组（每个元素是子查询），例如：
["价格最高的3个产品", "这些产品的库存分别是多少"]

如果不需要拆分，返回：NO

只返回 JSON 或 NO，不要其他内容。

用户问题：{question}"""

NODE_LABELS = {
    "summarize": "整理历史对话",
    "decompose": "拆分多步查询",
    "agent": "推理下一步行动",
    "tools": "执行工具",
}
