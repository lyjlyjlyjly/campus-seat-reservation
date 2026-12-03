"""M1 业务拒绝。"""


class ReservationError(ValueError):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
