"""密码学原语：密码哈希与校验。

只用标准库的成熟算法（PBKDF2-HMAC-SHA256 + 随机盐），禁止自建算法。
存储格式自描述：算法$迭代次数$盐(hex)$摘要(hex)，便于未来平滑升级参数。
"""

import hashlib
import hmac
import secrets

from .config import get_settings

_HASH_ALGORITHM = "pbkdf2_sha256"


def hash_password(password: str) -> str:
    """生成带随机盐的密码哈希。"""
    iterations = get_settings().password_hash_iterations
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return f"{_HASH_ALGORITHM}${iterations}${salt.hex()}${digest.hex()}"


def verify_password(password: str, encoded: str) -> bool:
    """校验密码，使用恒定时间比较避免时序侧信道。"""
    try:
        algorithm, iterations_text, salt_hex, digest_hex = encoded.split("$")
        if algorithm != _HASH_ALGORITHM:
            return False
        digest = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), int(iterations_text)
        )
        return hmac.compare_digest(digest.hex(), digest_hex)
    except (ValueError, TypeError):
        return False
