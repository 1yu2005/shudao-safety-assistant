"""
统一响应格式 & 业务异常。

所有接口返回格式：
{
    "code": 0,        # 业务码，0 表示成功
    "message": "...", # 提示信息
    "data": ...       # 响应数据
}
"""


class BizException(Exception):
    """业务异常，抛出后在全局异常处理器中转为统一响应格式。"""

    def __init__(self, code: int, message: str, http_status: int = 400):
        self.code = code
        self.message = message
        self.http_status = http_status
        super().__init__(message)


def success_response(data=None, message: str = "success") -> dict:
    """构建统一成功响应。"""
    return {"code": 0, "message": message, "data": data}


__all__ = ["BizException", "success_response"]
