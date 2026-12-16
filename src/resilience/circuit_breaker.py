# 三态断路器（按依赖隔离）
import time
from enum import Enum

class CircuitState(str, Enum):
    CLOSED = "CLOSED"
    OPEN = "OPEN"
    HALF_OPEN = 'HALF_OPEN'


class CircuitBreaker():
    def __init__(self, failure_threshold:int = 3, recovery_timeout: int = 30):
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout
        self.state = CircuitState.CLOSED
        self.last_failure_time = 0.0
        self.failure_count = 0


    def allow_request(self) -> bool:
        if self.state == CircuitState.CLOSED:
            return True

        if self.state == CircuitState.OPEN:
            if time.time() - self.last_failure_time >= self.recovery_timeout:
                self.state = CircuitState.HALF_OPEN
                print(f"[CircuitBreaker] 进入 HALF_OPEN，放行探测请求")
                return True
            return False

        # HALF OPEN
        return True

    def record_success(self):
        """请求成功：重置断路器"""
        if self.state == CircuitState.HALF_OPEN:
            print(f"[CircuitBreaker] 探测成功，恢复 CLOSED")
        
        self.state = CircuitState.CLOSED
        self.failure_count = 0

    def record_failure(self):
        """请求失败：累加失败计数，可能跳闸"""
        self.failure_count += 1
        self.last_failure_time = time.time()

        if self.state == CircuitState.HALF_OPEN:
            print(f"[CircuitBreaker] 探测失败，重新 OPEN")
            self.state = CircuitState.OPEN
        elif self.failure_count >= self.failure_threshold:
            print(f"[CircuitBreaker] 失败 {self.failure_count} 次，跳闸 OPEN")
            self.state = CircuitState.OPEN 
