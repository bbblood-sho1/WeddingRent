import os
import hashlib
import hmac

from decimal import Decimal, InvalidOperation

from cryptography.fernet import Fernet, InvalidToken


# ==========================================
# ШИФРОВАНИЕ ЭЛЕКТРОННОЙ ПОЧТЫ
# ==========================================

def get_fernet():
    key = os.getenv("EMAIL_ENCRYPTION_KEY")

    if not key:
        raise RuntimeError(
            "Не задан EMAIL_ENCRYPTION_KEY в файле .env"
        )

    try:
        return Fernet(key.encode("utf-8"))
    except (ValueError, TypeError):
        raise RuntimeError(
            "EMAIL_ENCRYPTION_KEY имеет неверный формат."
        )


def encrypt_email(email):
    if not email:
        return None

    normalized_email = email.strip().lower()

    encrypted = get_fernet().encrypt(
        normalized_email.encode("utf-8")
    )

    return encrypted.decode("utf-8")


def decrypt_email(encrypted_email):
    if not encrypted_email:
        return None

    try:
        decrypted = get_fernet().decrypt(
            encrypted_email.encode("utf-8")
        )

        return decrypted.decode("utf-8")

    except (InvalidToken, ValueError):
        raise RuntimeError(
            "Не удалось расшифровать электронную почту. "
            "Проверьте ключ шифрования."
        )


def email_lookup_hash(email):
    if not email:
        return None

    lookup_key = os.getenv("EMAIL_LOOKUP_KEY")

    if not lookup_key:
        raise RuntimeError(
            "Не задан EMAIL_LOOKUP_KEY в файле .env"
        )

    normalized_email = email.strip().lower()

    return hmac.new(
        lookup_key.encode("utf-8"),
        normalized_email.encode("utf-8"),
        hashlib.sha256
    ).hexdigest()


# ==========================================
# КОНТРОЛЬ ЦЕЛОСТНОСТИ ЗАЛОГОВ
# ==========================================

def normalize_deposit_amount(amount):
    """Приведение суммы залога к единому формату."""

    try:
        value = Decimal(str(amount))

        if not value.is_finite() or value < 0:
            raise ValueError

        return format(
            value.quantize(Decimal("0.01")),
            "f"
        )

    except (InvalidOperation, ValueError):
        raise ValueError(
            "Некорректная сумма залога."
        )


def calculate_deposit_mac(amount, nonce):
    """Формирование HMAC-SHA256 для суммы залога."""

    key = os.getenv("DEPOSIT_INTEGRITY_KEY")

    if not key or len(key) < 32:
        raise RuntimeError(
            "Не задан или слишком короткий DEPOSIT_INTEGRITY_KEY."
        )

    normalized_amount = normalize_deposit_amount(amount)

    message = (
        f"WeddingRent:deposit:v1:{nonce}:{normalized_amount}"
    )

    return hmac.new(
        key.encode("utf-8"),
        message.encode("utf-8"),
        hashlib.sha256
    ).hexdigest()


def verify_deposit_integrity(amount, nonce, stored_mac):
    """Проверка целостности суммы залога."""

    if not nonce or not stored_mac:
        return False

    expected_mac = calculate_deposit_mac(
        amount,
        nonce
    )

    return hmac.compare_digest(
        expected_mac,
        stored_mac
    )