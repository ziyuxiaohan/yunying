class BusinessError(Exception):
    def __init__(self, message: str, status: int = 422, code: str = "VALIDATION", fields: dict | None = None):
        self.message, self.status, self.code, self.fields = message, status, code, fields


def require(condition: bool, message: str, status: int = 422, code: str = "VALIDATION") -> None:
    if not condition:
        raise BusinessError(message, status, code)
